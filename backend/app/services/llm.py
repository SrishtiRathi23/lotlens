"""Gemini calls for the two LLM tasks that write words (PRD 8): T1 description rewrite, T5 chat.

The LLM never decides anything: every number, status and verdict comes from app/core.

Reliability rules:
  * cache key = SHA-256 of task + model + prompt version + canonical JSON input (table llm_cache);
    the same input never calls the API twice, and data/llm_cache_seed.json pre-fills the cache
  * timeout (LLM_TIMEOUT_S, default 12 s), one retry with backoff, then the caller's template
  * no API key -> no network call at all; callers use their deterministic template
  * only listing text and car facts are sent: never personal data
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import time
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel

from .. import config
from ..core.features import features_in_text, strip_identity

log = logging.getLogger("lotlens.llm")

PROMPT_VERSIONS = {"description": "description_v1", "chat": "chat_v1", "photo_audit": "photo_audit_v1"}


class DescriptionDraft(BaseModel):
    """T1 output schema (enforced through the response schema)."""
    draft: str
    features_used: list[str]
    removed_claims: list[str]


class ChatAnswer(BaseModel):
    """T5 output schema."""
    answer: str
    cited_fields: list[str]


def prompt(name: str) -> str:
    return (config.PROMPTS_DIR / f"{name}.txt").read_text(encoding="utf-8").strip()


def available() -> bool:
    return bool(config.GEMINI_API_KEY)


def cache_key(task: str, model: str, prompt_version: str, payload: dict) -> str:
    canonical = json.dumps({"task": task, "model": model, "prompt_version": prompt_version, "input": payload},
                           sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def cache_get(con: sqlite3.Connection, key: str) -> dict | None:
    row = con.execute("SELECT response_json FROM llm_cache WHERE key_hash = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def cache_put(con: sqlite3.Connection, key: str, task: str, model: str, prompt_version: str, response: dict) -> None:
    con.execute("INSERT OR REPLACE INTO llm_cache (key_hash, task, model, prompt_version, response_json, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (key, task, model, prompt_version, json.dumps(response, ensure_ascii=False),
                 datetime.now(timezone.utc).replace(microsecond=0).isoformat()))
    con.commit()


def load_seed(con: sqlite3.Connection) -> int:
    """Copy data/llm_cache_seed.json into the runtime cache (so the demo works with no key)."""
    if not config.LLM_CACHE_SEED.exists():
        return 0
    rows = json.loads(config.LLM_CACHE_SEED.read_text(encoding="utf-8") or "[]")
    for r in rows:
        con.execute("INSERT OR IGNORE INTO llm_cache (key_hash, task, model, prompt_version, response_json, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (r["key_hash"], r["task"], r["model"], r["prompt_version"],
                     r["response_json"] if isinstance(r["response_json"], str) else json.dumps(r["response_json"]),
                     r.get("created_at")))
    con.commit()
    return len(rows)


def _generate(system_prompt: str, user_text: str, schema: type[BaseModel], model: str) -> dict:
    """One Gemini call with JSON output enforced by a response schema."""
    from google import genai               # imported lazily: the app runs without the SDK configured
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY,
                          http_options=types.HttpOptions(timeout=int(config.LLM_TIMEOUT_S * 1000)))
    response = client.models.generate_content(
        model=model,
        contents=user_text,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.2,
        ),
    )
    return schema.model_validate_json(response.text).model_dump()


def call(con: sqlite3.Connection, task: str, payload: dict, user_text: str, schema: type[BaseModel],
         model: str | None = None, generate=None) -> tuple[dict | None, str]:
    """Return (response, source). source is "cache", "gemini", "no_key" or "error".

    `generate` lets tests replace the network call.
    """
    model = model or (config.GEMINI_CHAT_MODEL if task == "chat" else config.GEMINI_MODEL)
    version = PROMPT_VERSIONS[task]
    key = cache_key(task, model, version, payload)
    hit = cache_get(con, key)
    if hit is not None:
        return hit, "cache"
    if generate is None and not available():
        return None, "no_key"
    gen = generate or _generate
    for attempt in range(2):                         # one retry with backoff
        try:
            response = gen(prompt(version), user_text, schema, model)
            cache_put(con, key, task, model, version, response)
            return response, "gemini"
        except Exception as exc:  # network, quota, timeout or schema error: fall back
            log.warning("LLM %s attempt %d failed: %s", task, attempt + 1, type(exc).__name__)
            if attempt == 0:
                time.sleep(1.0)
    return None, "error"


# --- post-checks (code, not prompt) -------------------------------------------------------------

# Any price, dollar figure, discount or financing language is rejected (PRD 8, rule 4).
PRICE_PATTERNS = [
    r"\$\s?\d", r"\b\d[\d,.]*\s?(?:dollars|usd|bucks)\b", r"\bprice[ds]?\b", r"\bpricing\b", r"\bmsrp\b",
    r"\bdiscount", r"\bbest deal\b", r"\bgreat deal\b", r"\bfinanc", r"\bapr\b", r"\bper month\b", r"\bmonthly payment",
    r"\bdown payment\b", r"\b/mo\b", r"\bon sale\b", r"\bmarked down\b", r"\bbelow market\b", r"\bcheap",
]
PRICE_RE = re.compile("|".join(PRICE_PATTERNS), re.IGNORECASE)


def price_problems(text: str) -> list[str]:
    return sorted({m.group(0).strip() for m in PRICE_RE.finditer(text or "")})


def ungrounded_features(text: str, allowed: list[str], identity: list[str]) -> list[str]:
    """Features the text names that are not in the allowed list (after removing the car's own name)."""
    scanned = strip_identity(text or "", identity)
    return sorted(features_in_text(scanned) - set(allowed))


def check_draft(text: str, allowed: list[str], identity: list[str]) -> list[str]:
    problems = []
    extra = ungrounded_features(text, allowed, identity)
    if extra:
        problems.append("names features not in the allowed list: " + ", ".join(extra))
    money = price_problems(text)
    if money:
        problems.append("mentions price or financing: " + ", ".join(money))
    if not (text or "").strip():
        problems.append("empty draft")
    return problems


def as_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)
