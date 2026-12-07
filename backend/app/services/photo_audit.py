"""T4 photo audit with a vision model (Stretch S3): hero cars only, cached by image hash.

Without a Gemini key the endpoint answers 503 with fallback=true; the card keeps showing the
audit stored for each hero photo at build time.
"""
from __future__ import annotations

import hashlib
import io
import sqlite3

from fastapi import HTTPException
from pydantic import BaseModel

from .. import config
from ..core.constants import CHECKLIST_ANGLES
from . import llm

MAX_BYTES = 5 * 1024 * 1024
MAX_SIDE = 1024
VERSION = "photo_audit_v1"


class PhotoAuditResult(BaseModel):
    angle: str
    blur: str
    lighting: str
    is_stock_or_render: bool
    clutter: str
    note: str


class Unavailable(HTTPException):
    def __init__(self) -> None:
        super().__init__(503, detail="Photo audit needs the vision model, which is not configured. "
                                     "Stored audits are still shown.")
        self.fallback = True


def image_kind(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    return None


def _resize(data: bytes, kind: str) -> bytes:
    """Shrink to at most 1024 px on the long side before sending (PRD 8)."""
    try:
        from PIL import Image
    except ImportError:
        return data
    img = Image.open(io.BytesIO(data))
    if max(img.size) <= MAX_SIDE:
        return data
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    out = io.BytesIO()
    img.save(out, format="PNG" if kind == "image/png" else "JPEG", quality=88)
    return out.getvalue()


def _clean(result: dict) -> dict:
    result["angle"] = result.get("angle") if result.get("angle") in CHECKLIST_ANGLES else "other"
    result["blur"] = result.get("blur") if result.get("blur") in ("low", "medium", "high") else "medium"
    result["lighting"] = result.get("lighting") if result.get("lighting") in ("good", "dim", "harsh") else "good"
    result["clutter"] = result.get("clutter") if result.get("clutter") in ("low", "high") else "low"
    result["note"] = " ".join(str(result.get("note", "")).split()[:12])
    return result


def _generate(image: bytes, kind: str) -> dict:
    from google import genai
    from google.genai import types

    client = genai.Client(api_key=config.GEMINI_API_KEY,
                          http_options=types.HttpOptions(timeout=int(config.LLM_TIMEOUT_S * 1000)))
    response = client.models.generate_content(
        model=config.GEMINI_MODEL,
        contents=[types.Part.from_bytes(data=image, mime_type=kind), "Audit this listing photo."],
        config=types.GenerateContentConfig(system_instruction=llm.prompt(VERSION),
                                           response_mime_type="application/json",
                                           response_schema=PhotoAuditResult, temperature=0.0),
    )
    return PhotoAuditResult.model_validate_json(response.text).model_dump()


def audit(con: sqlite3.Connection, data: bytes, kind: str) -> tuple[dict | None, str]:
    key = llm.cache_key("photo_audit", config.GEMINI_MODEL, VERSION, {"image_sha256": hashlib.sha256(data).hexdigest()})
    hit = llm.cache_get(con, key)
    if hit is not None:
        return hit, "cache"
    if not llm.available():
        return None, "no_key"
    image = _resize(data, kind)
    for attempt in range(2):
        try:
            result = _clean(_generate(image, kind))
            llm.cache_put(con, key, "photo_audit", config.GEMINI_MODEL, VERSION, result)
            return result, "gemini"
        except Exception as exc:  # timeout, quota, schema: give up after one retry
            llm.log.warning("photo audit attempt %d failed: %s", attempt + 1, type(exc).__name__)
    return None, "error"
