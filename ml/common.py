"""Shared helpers for the offline pipeline (ml/): paths, config, database, geography, peers.

The pipeline runs top to bottom: build_dataset -> simulate -> train -> export_app_db -> evaluate.
Every step reads and writes data/build/lotlens_build.db (not committed); export_app_db.py
writes the compact data/lotlens_app.db that the deployed app reads.
"""
from __future__ import annotations

import json
import math
import sqlite3
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))   # the diagnosis engine lives in backend/app/core

DATA = ROOT / "data"
RAW = DATA / "raw"
BUILD = DATA / "build"
BUILD_DB = BUILD / "lotlens_build.db"
APP_DB = DATA / "lotlens_app.db"
DOCS = ROOT / "docs"
CONFIG = ROOT / "ml" / "config"

MIN_PEERS = 15


def load_yaml(name: str) -> dict:
    with open(CONFIG / name, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def sim_params() -> dict:
    return load_yaml("sim_params.yaml")


def hero_overrides() -> dict:
    with open(DATA / "hero_overrides.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def today() -> date:
    return date.fromisoformat(sim_params()["today"])


def connect(path: Path = BUILD_DB) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.execute("PRAGMA journal_mode=WAL")
    return con


def write_df(con: sqlite3.Connection, name: str, df: pd.DataFrame) -> None:
    df.to_sql(name, con, if_exists="replace", index=False)


def read_df(con: sqlite3.Connection, sql: str, params=()) -> pd.DataFrame:
    return pd.read_sql_query(sql, con, params=params)


def set_meta(con: sqlite3.Connection, key: str, value) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT)")
    con.execute("INSERT OR REPLACE INTO meta VALUES (?, ?)", (key, json.dumps(value)))
    con.commit()


def get_meta(con: sqlite3.Connection, key: str, default=None):
    try:
        row = con.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return default
    return json.loads(row[0]) if row else default


# --- normalisation -----------------------------------------------------------------------

BODY_MAP = {
    "suv": "SUV", "suv / crossover": "SUV", "crossover": "SUV", "sport utility": "SUV",
    "sedan": "Sedan", "truck": "Pickup", "pickup": "Pickup", "pickup truck": "Pickup", "pickup_truck": "Pickup",
    "hatchback": "Hatchback", "coupe": "Coupe", "convertible": "Convertible", "minivan": "Minivan",
    "passenger van": "Van", "cargo van": "Van", "van": "Van", "wagon": "Wagon",
}


def normalize_body(value) -> str:
    return BODY_MAP.get(str(value or "").strip().lower(), "Other")


# Some sources write model names in capitals ("TUCSON", "SANTA FE"). For display and for matching
# hero rules we use normal casing: an all-capital word of 4+ letters becomes "Tucson". Short codes
# (MDX, HEV, GLC) and words with digits or hyphens (CX-5, X3, F-PACE) stay as they are.
_MODEL_WORD_FIX = {"FE": "Fe"}
_MODEL_KEEP_UPPER = {"PHEV"}


def tidy_model(value) -> str:
    words = []
    for w in str(value or "").strip().split():
        if w in _MODEL_WORD_FIX:
            w = _MODEL_WORD_FIX[w]
        elif w.isalpha() and w.isupper() and len(w) >= 4 and w not in _MODEL_KEEP_UPPER:
            w = w.capitalize()
        words.append(w)
    return " ".join(words)


def normalize_drive(value) -> str:
    v = str(value or "").lower()
    if "all" in v or v == "awd":
        return "AWD"
    if "four" in v or "4wd" in v or "4x4" in v:
        return "4WD"
    if "front" in v or v == "fwd":
        return "FWD"
    if "rear" in v or v == "rwd":
        return "RWD"
    return ""


def haversine_miles(lat1, lon1, lat2, lon2):
    p1, p2 = np.radians(lat1), np.radians(lat2)
    a = np.sin((p2 - p1) / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(np.radians(lon2 - lon1) / 2) ** 2
    return 2 * 3958.8 * np.arcsin(np.sqrt(a))


def zip_centroids() -> pd.DataFrame:
    """US Census ZCTA gazetteer (public domain): ZIP -> latitude/longitude."""
    path = RAW / "geo" / "2024_Gaz_zcta_national.txt"
    z = pd.read_csv(path, sep="\t", dtype={"GEOID": str})
    z.columns = [c.strip() for c in z.columns]
    return z.rename(columns={"GEOID": "zip5", "INTPTLAT": "lat", "INTPTLONG": "lon"})[["zip5", "lat", "lon"]]


# --- peer groups (PRD 6) -----------------------------------------------------------------

def peer_indices(target: dict, pool: pd.DataFrame, by_model: dict, by_body: dict,
                 use_price_rule: bool = True, exclude_id=None, id_col: str = "listing_id"):
    """Comparables for one car: the first rule with at least 15 matches wins.

    1. Same make + model, year +/-1, mileage +/-20,000 (the pool is already one region)
    2. Same make + model, year +/-2, mileage +/-35,000
    3. Same body type, price +/-15%, year +/-2   (price rule skipped when prices are unknown)
    Returns (level or None, index array of the winning rule or the largest group found).
    """
    key = (target["make"], target["model"])
    best = (None, np.array([], dtype=int))
    grp = by_model.get(key)
    if grp is not None:
        idx, years, miles, ids = grp
        mask_self = ids != exclude_id if exclude_id is not None else np.ones(len(ids), bool)
        for level, dy, dm in ((1, 1, 20000), (2, 2, 35000)):
            m = mask_self & (np.abs(years - target["year"]) <= dy) & (np.abs(miles - target["mileage"]) <= dm)
            if m.sum() >= MIN_PEERS:
                return level, idx[m]
            if m.sum() > len(best[1]):
                best = (None, idx[m])
    grp = by_body.get(target["body"])
    if grp is not None:
        idx, years, prices, ids = grp
        m = np.abs(years - target["year"]) <= 2
        if exclude_id is not None:
            m &= ids != exclude_id
        if use_price_rule and target.get("price"):
            m &= np.abs(prices - target["price"]) <= 0.15 * target["price"]
        if m.sum() >= MIN_PEERS:
            return 3, idx[m]
        if m.sum() > len(best[1]):
            best = (None, idx[m])
    return best


def index_pool(pool: pd.DataFrame, id_col: str = "listing_id"):
    """Pre-group a comparables pool by make+model and by body for fast peer lookups."""
    pool = pool.reset_index(drop=True)
    ids = pool[id_col].to_numpy() if id_col in pool else np.arange(len(pool))
    by_model = {}
    for key, g in pool.groupby(["make", "model"]).indices.items():
        g = np.asarray(g)
        by_model[key] = (g, pool["year"].to_numpy()[g], pool["mileage"].to_numpy()[g], ids[g])
    by_body = {}
    prices = pool["price"].to_numpy() if "price" in pool else np.zeros(len(pool))
    for key, g in pool.groupby("body").indices.items():
        g = np.asarray(g)
        by_body[key] = (g, pool["year"].to_numpy()[g], prices[g], ids[g])
    return pool, by_model, by_body


def safe_median(values) -> float | None:
    arr = np.asarray([v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))], float)
    return float(np.median(arr)) if arr.size else None
