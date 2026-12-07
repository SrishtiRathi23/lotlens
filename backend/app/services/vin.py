"""NHTSA vPIC VIN decoding with a local cache (PRD 6 and 8).

vPIC is free and official. Every result is cached in a vin_cache table, so a VIN is never
decoded twice and the app never needs the network at runtime.
"""
from __future__ import annotations

import json
import sqlite3
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

VPIC_BATCH_URL = "https://vpic.nhtsa.dot.gov/api/vehicles/DecodeVINValuesBatch/"

# Only the fields LotLens uses are kept, to keep the cache small.
KEEP_FIELDS = [
    "VIN", "Make", "Model", "ModelYear", "Trim", "BodyClass", "DriveType", "EngineCylinders", "DisplacementL",
    "EngineHP", "FuelTypePrimary", "ElectrificationLevel", "Turbo", "TransmissionStyle", "SeatRows", "Seats",
    "Doors", "AdaptiveCruiseControl", "BlindSpotMon", "CIB", "DynamicBrakeSupport",
    "PedestrianAutomaticEmergencyBraking", "ForwardCollisionWarning", "LaneKeepSystem", "LaneCenteringAssistance",
    "LaneDepartureWarning", "RearCrossTrafficAlert", "RearVisibilitySystem", "ParkAssist", "KeylessIgnition",
    "SemiautomaticHeadlampBeamSwitching", "AdaptiveDrivingBeam", "ErrorCode",
]

# The subset shown on the diagnosis card (the app DB keeps only these; features are precomputed).
DISPLAY_FIELDS = ["Make", "Model", "ModelYear", "Trim", "BodyClass", "DriveType", "EngineCylinders", "DisplacementL",
                  "FuelTypePrimary", "TransmissionStyle", "Turbo", "Seats", "SeatRows"]


def ensure_table(con: sqlite3.Connection) -> None:
    con.execute("CREATE TABLE IF NOT EXISTS vin_cache (vin TEXT PRIMARY KEY, decoded_json TEXT, fetched_at TEXT)")
    con.commit()


def cached(con: sqlite3.Connection, vins: list[str]) -> dict[str, dict]:
    ensure_table(con)
    out = {}
    for i in range(0, len(vins), 500):
        chunk = vins[i:i + 500]
        q = f"SELECT vin, decoded_json FROM vin_cache WHERE vin IN ({','.join('?' * len(chunk))})"
        out.update({v: json.loads(j) for v, j in con.execute(q, chunk)})
    return out


def _fetch_batch(vins: list[str], timeout: float = 30.0) -> list[dict]:
    body = urllib.parse.urlencode({"format": "json", "data": ";".join(vins)}).encode()
    req = urllib.request.Request(VPIC_BATCH_URL, data=body, headers={"User-Agent": "LotLens-prototype/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))["Results"]


def decode_many(con: sqlite3.Connection, vins: list[str], batch_size: int = 50, pause: float = 0.5,
                log=print) -> dict[str, dict]:
    """Decode VINs in batches of 50 (vPIC's limit), using and filling the cache."""
    vins = sorted({v.strip().upper() for v in vins if isinstance(v, str) and len(v.strip()) == 17})
    have = cached(con, vins)
    todo = [v for v in vins if v not in have]
    if todo:
        log(f"vPIC: decoding {len(todo)} VINs ({len(have)} already cached)")
    for i in range(0, len(todo), batch_size):
        batch = todo[i:i + batch_size]
        for attempt in range(3):
            try:
                results = _fetch_batch(batch)
                break
            except Exception as exc:  # network hiccup or throttling: back off and retry
                if attempt == 2:
                    log(f"vPIC: giving up on a batch of {len(batch)} VINs: {exc}")
                    results = []
                time.sleep(2 * (attempt + 1))
        now = datetime.now(timezone.utc).isoformat()
        rows = []
        for r in results:
            slim = {k: r.get(k, "") for k in KEEP_FIELDS}
            vin = (r.get("VIN") or "").upper()
            if vin:
                have[vin] = slim
                rows.append((vin, json.dumps(slim), now))
        con.executemany("INSERT OR REPLACE INTO vin_cache VALUES (?, ?, ?)", rows)
        con.commit()
        time.sleep(pause)
    return {v: have[v] for v in vins if v in have}
