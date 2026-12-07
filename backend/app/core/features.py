"""Feature vocabulary: which features a car has, and which ones its description mentions.

Used by the listing-completeness check (PRD 7.4) and by the LLM post-check (PRD 8).
The vocabulary lives in ml/config/features.yaml so the team can edit it without code.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Iterable

import yaml

ROOT = Path(__file__).resolve().parents[3]
FEATURES_YAML = ROOT / "ml" / "config" / "features.yaml"


@lru_cache(maxsize=1)
def vocabulary() -> dict:
    with open(FEATURES_YAML, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def canonical_features() -> list[str]:
    return list(vocabulary()["features"].keys())


def _phrase_pattern(phrase: str) -> re.Pattern:
    # Split the phrase into tokens so "all-wheel drive", "all wheel drive" and
    # "all-wheel-drive" all match; the look-arounds act as word boundaries, so
    # "awd" matches "AWD," but not "awdx".
    tokens = [re.escape(t) for t in re.split(r"[\s\-]+", phrase.lower()) if t]
    body = r"[\s\-]*".join(tokens)
    return re.compile(r"(?<![a-z0-9])" + body + r"(?![a-z0-9])")


@lru_cache(maxsize=1)
def _patterns() -> dict[str, list[re.Pattern]]:
    return {
        name: [_phrase_pattern(s) for s in spec.get("synonyms", [])]
        for name, spec in vocabulary()["features"].items()
    }


@lru_cache(maxsize=1)
def _alias_index() -> dict[str, str]:
    index: dict[str, str] = {}
    for name, spec in vocabulary()["features"].items():
        index[name.lower()] = name
        for alias in spec.get("option_aliases", []):
            index[alias.lower()] = name
    return index


def features_in_text(text: str | None) -> set[str]:
    """Canonical features whose synonyms appear in the text (case-insensitive)."""
    if not text:
        return set()
    low = text.lower()
    return {name for name, pats in _patterns().items() if any(p.search(low) for p in pats)}


def options_to_features(options: Iterable[str] | None) -> set[str]:
    """Map raw option strings (e.g. 'Sunroof/Moonroof') to canonical features; unknown options are ignored."""
    if not options:
        return set()
    index = _alias_index()
    return {index[o.strip().lower()] for o in options if isinstance(o, str) and o.strip().lower() in index}


def vin_to_features(decoded: dict | None, drivetrain: str | None = None, fuel: str | None = None) -> set[str]:
    """Features from an NHTSA vPIC decode plus the listing's drivetrain and fuel fields.

    The listing's own drivetrain wins over vPIC's DriveType, because vPIC reports many
    all-wheel-drive SUVs (for example Honda CR-V) as "4WD/4-Wheel Drive/4x4".
    """
    feats: set[str] = set()
    decoded = decoded or {}
    for field, feature in vocabulary()["vin_standard_fields"].items():
        if str(decoded.get(field, "")).strip().lower() == "standard":
            feats.add(feature)
    if str(decoded.get("Turbo", "")).strip().lower() == "yes":
        feats.add("Turbocharged engine")
    try:
        cyl = int(float(decoded.get("EngineCylinders") or 0))
    except ValueError:
        cyl = 0
    if cyl == 6:
        feats.add("V6 engine")
    elif cyl >= 8:
        feats.add("V8 engine")
    try:
        if int(float(decoded.get("SeatRows") or 0)) >= 3:
            feats.add("Third-row seating")
    except ValueError:
        pass

    drive = (drivetrain or "").lower()
    vpic_drive = str(decoded.get("DriveType", "")).lower()
    if "all" in drive or drive == "awd":
        feats.add("AWD")
    elif "four" in drive or "4wd" in drive or "4x4" in drive:
        feats.add("4WD")
    elif not drive and ("awd" in vpic_drive or "all-wheel" in vpic_drive):
        feats.add("AWD")
    elif not drive and ("4wd" in vpic_drive or "4x4" in vpic_drive):
        feats.add("4WD")

    fuel_text = f"{fuel or ''} {decoded.get('FuelTypePrimary', '')} {decoded.get('ElectrificationLevel', '')}".lower()
    if "plug-in" in fuel_text or "phev" in fuel_text or "hybrid" in fuel_text or "hev" in fuel_text:
        feats.add("Hybrid powertrain")
    elif "electric" in fuel_text and "gasoline" not in fuel_text:
        feats.add("Electric powertrain")
    if "diesel" in fuel_text:
        feats.add("Diesel engine")
    return feats


def strip_identity(text: str, identity: Iterable[str]) -> str:
    """Remove the car's own year/make/model/trim words before scanning a draft.

    A trim such as "xDrive30i" or "911 Turbo" would otherwise read as a feature claim.
    """
    out = text
    for part in identity:
        if part:
            out = re.sub(re.escape(str(part)), " ", out, flags=re.IGNORECASE)
    return out


def word_count(text: str | None) -> int:
    return len((text or "").split())


def parse_options(raw) -> list[str]:
    """Options arrive as a JSON list, a Python-style list string (Kaggle), or a list."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    text = str(raw).strip()
    if not text or text.lower() in {"nan", "none", "[]"}:
        return []
    try:
        val = json.loads(text)
        if isinstance(val, list):
            return [str(x) for x in val]
    except json.JSONDecodeError:
        pass
    # Kaggle stores "['Bluetooth', 'Backup Camera']"
    return [t.strip().strip("'\"") for t in text.strip("[]").split(",") if t.strip().strip("'\"")]
