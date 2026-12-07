"""Builds the submission ZIP (PRD 13) from this folder, with or without git.

Leaves out node_modules/, .venv/, __pycache__/, dist/, .vercel/, .env and keys, logs, the raw downloads and the
full build database; refuses to write the ZIP if any file looks like it holds an API key or the ZIP
is over 20 MB. Run: python scripts/make_zip.py
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "Hackfinity_Theme2_LotLens.zip"
LIMIT_MB = 20

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".pytest_cache", "dist", ".claude", ".idea", ".vscode",
             ".vercel"}   # .vercel/ is the local Vercel CLI link
SKIP_PATHS = {"data/raw", "data/build"}
SKIP_SUFFIXES = {".pyc", ".log", ".key", ".pem", ".tsbuildinfo", ".zip"}
SKIP_NAMES = {".DS_Store", "Thumbs.db", "lotlens_runtime.db"}
TEXT_SUFFIXES = {".py", ".ts", ".tsx", ".js", ".json", ".md", ".txt", ".yaml", ".yml", ".toml", ".cfg", ".ini",
                 ".html", ".css", ".csv", ".ipynb", ".example", ".ps1", ""}
SECRET = re.compile(r"AIza[0-9A-Za-z_\-]{35}|GEMINI_API_KEY\s*=\s*['\"]?[A-Za-z0-9_\-]{10,}|ADMIN_TOKEN\s*=\s*['\"]?[A-Za-z0-9_\-]{6,}")


def wanted(path: Path) -> bool:
    rel = path.relative_to(ROOT).as_posix()
    if any(part in SKIP_DIRS for part in path.relative_to(ROOT).parts):
        return False
    if any(rel == p or rel.startswith(p + "/") for p in SKIP_PATHS):
        return False
    if path.name in SKIP_NAMES or path.suffix.lower() in SKIP_SUFFIXES:
        return False
    # .env, .env.local, ... are secrets; .env.example (empty values) is part of the repo
    return not (path.name.startswith(".env") and path.name != ".env.example")


def main() -> int:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p))
    leaks = []
    for p in files:
        if p.suffix.lower() in TEXT_SUFFIXES and p.stat().st_size < 5_000_000:
            hit = SECRET.search(p.read_text(encoding="utf-8", errors="ignore"))
            if hit:
                leaks.append(f"{p.relative_to(ROOT)}: {hit.group(0)[:18]}...")
    if leaks:
        print("Refusing to zip: these files look like they hold a secret:\n  " + "\n  ".join(leaks))
        return 1

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, f"lotlens/{p.relative_to(ROOT).as_posix()}")
    size_mb = OUT.stat().st_size / 1_048_576
    print(f"wrote {OUT.name}: {len(files)} files, {size_mb:.1f} MB")

    warnings = []
    if not list((ROOT / "deck").glob("*.pdf")):
        warnings.append("deck/ has no PDF: add 'deck/Hackfinity_Theme 2.pdf' (PRD 13) and run this again")
    shots = list((ROOT / "docs" / "screenshots").glob("*.png"))
    if len(shots) < 6:
        warnings.append(f"docs/screenshots has {len(shots)} PNGs; the PRD asks for 6")
    for w in warnings:
        print("warning:", w)
    if size_mb > LIMIT_MB:
        print(f"ERROR: the ZIP is over the {LIMIT_MB} MB limit")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
