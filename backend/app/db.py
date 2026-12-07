"""SQLite access. The app reads data/lotlens_app.db through a writable runtime copy."""
from __future__ import annotations

import json
import shutil
import sqlite3
import zlib
import threading
from contextlib import contextmanager
from pathlib import Path

from . import config

_lock = threading.Lock()

# Tables the demo writes to; everything else is read-only data from the offline build.
RUNTIME_SCHEMA = """
CREATE TABLE IF NOT EXISTS listing_state (
    stock_id TEXT PRIMARY KEY, description TEXT, price INTEGER, listed_on TEXT,
    photos_active_json TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS listing_edits (
    edit_id INTEGER PRIMARY KEY AUTOINCREMENT, stock_id TEXT, field TEXT, old_value TEXT, new_value TEXT,
    created_at TEXT);
CREATE TABLE IF NOT EXISTS fixes (
    fix_id TEXT PRIMARY KEY, stock_id TEXT, type TEXT, title TEXT, team TEXT, draft_text TEXT,
    original_text TEXT, source TEXT, details_json TEXT, status TEXT DEFAULT 'proposed', decided_at TEXT,
    created_at TEXT);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, created_at TEXT, stock_id TEXT, event TEXT, detail_json TEXT);
CREATE TABLE IF NOT EXISTS diagnoses (
    stock_id TEXT PRIMARY KEY, computed_at TEXT, diagnosis_json TEXT, inputs_hash TEXT);
CREATE TABLE IF NOT EXISTS llm_cache (
    key_hash TEXT PRIMARY KEY, task TEXT, model TEXT, prompt_version TEXT, response_json TEXT, created_at TEXT);
"""


def prepare_runtime_db(source: Path | None = None, target: Path | None = None, fresh: bool = True) -> Path:
    """Copy the committed app database to a writable location (PRD 11: copy to /tmp at start-up)."""
    # read the paths at call time so tests (and env overrides) can point them elsewhere
    source = source or config.APP_DB
    target = target or config.RUNTIME_DB
    if not source.exists():
        raise FileNotFoundError(f"{source} not found. Build it with: make app-db")
    target.parent.mkdir(parents=True, exist_ok=True)
    if fresh or not target.exists():
        for suffix in ("", "-wal", "-shm"):
            p = Path(str(target) + suffix)
            if p.exists():
                p.unlink()
        shutil.copyfile(source, target)
    con = sqlite3.connect(target)
    con.executescript(RUNTIME_SCHEMA)
    con.commit()
    con.close()
    return target


def pack_text(text: str | None) -> bytes | None:
    """Compress a long text for storage (descriptions in the app DB)."""
    return None if text is None else zlib.compress(text.encode("utf-8"), 9)


def unpack_text(blob: bytes | None) -> str | None:
    return None if blob is None else zlib.decompress(blob).decode("utf-8")


def connect(path: Path | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(path or config.RUNTIME_DB, check_same_thread=False, timeout=10)
    con.row_factory = sqlite3.Row
    return con


@contextmanager
def session(path: Path | None = None):
    """One connection per request; writes are serialised with a lock (SQLite, one writer)."""
    con = connect(path)
    try:
        yield con
    finally:
        con.close()


@contextmanager
def write_lock():
    with _lock:
        yield


def meta(con: sqlite3.Connection, key: str, default=None):
    row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default
