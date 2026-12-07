"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    """Read a local .env file if present (never committed). Real env vars win."""
    path = ROOT / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            os.environ.setdefault(key.strip(), value.strip())


_load_dotenv()

APP_DB = Path(os.environ.get("LOTLENS_APP_DB", ROOT / "data" / "lotlens_app.db"))
# Demo edits go to a writable copy so the committed database never changes.
RUNTIME_DB = Path(os.environ.get("LOTLENS_RUNTIME_DB", Path(tempfile.gettempdir()) / "lotlens_runtime.db"))
DOCS_DIR = ROOT / "docs"
EVALUATION_JSON = DOCS_DIR / "evaluation_results.json"
FRONTEND_DIST = ROOT / "frontend" / "dist"
LLM_CACHE_SEED = ROOT / "data" / "llm_cache_seed.json"
PROMPTS_DIR = ROOT / "backend" / "prompts"
HERO_PHOTOS_DIR = ROOT / "data" / "hero_photos"

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
# Pick the current stable Flash model on https://ai.google.dev/gemini-api/docs/models and set it here.
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "").strip() or "gemini-3.5-flash"
GEMINI_CHAT_MODEL = os.environ.get("GEMINI_CHAT_MODEL", "").strip() or GEMINI_MODEL
LLM_TIMEOUT_S = float(os.environ.get("LLM_TIMEOUT_S", "12"))
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "").strip() or "lotlens-local"
HOLDING_COST_PER_DAY = float(os.environ.get("HOLDING_COST_PER_DAY", "40"))
APP_VERSION = "1.0.0"
