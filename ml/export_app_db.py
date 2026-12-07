"""Step 4 of the pipeline (PRD 11): write the compact app database data/lotlens_app.db.

    python ml/export_app_db.py

The deployed app only reads this file (copied to a writable temp location at start-up).
It holds the 1,500 current Demo Motors cars, their peer statistics, per-car funnel totals,
daily funnel rows for the 10 hero cars only, 30,000 trimmed market listings and the caches.
It never contains sim_faults (the ground truth stays in the build database for evaluation).
Target size: 8 MB or less. Also writes data/sample_inventory.csv (2 MB or less).
"""
from __future__ import annotations

import json
import sqlite3
import time

import numpy as np
import pandas as pd

import common as C
from diag_data import BuildData

from app import db as appdb            # noqa: E402  (common.py puts backend/ on sys.path)
from app.services import engine        # noqa: E402
from app.services import vin as vin_service  # noqa: E402

MARKET_SAMPLE = 30_000
SAMPLE_ROWS = 800          # rows in data/sample_inventory.csv
LOT_INDEX_SCHEMA = """
CREATE TABLE lot_index (
    stock_id TEXT PRIMARY KEY, year INTEGER, make TEXT, model TEXT, trim TEXT, body TEXT, colour TEXT,
    price INTEGER, is_hero INTEGER, status TEXT, age_days INTEGER, expected_days INTEGER, extra_days INTEGER,
    cost_of_extra_days INTEGER, main_step INTEGER, verdict_label TEXT, confidence_label TEXT,
    confidence_score REAL, secondary_steps TEXT, vin TEXT, headline TEXT, early_flag INTEGER);
CREATE INDEX ix_lot_status ON lot_index(status, cost_of_extra_days);
"""
COMPARE_KEYS = ("status", "age_days", "expected_days", "extra_days", "cost_of_extra_days")


def log(msg: str) -> None:
    print(f"[export_app_db] {msg}", flush=True)


def pinned_fields(pinned: dict | None) -> list[str]:
    """Which displayed values are pinned to the Stage 2 deck (still simulated, still badged)."""
    if not pinned:
        return []
    fields = []
    if "age_days" in pinned:
        fields.append("age_days")
    if "expected_days" in pinned:
        fields.append("expected_days")
    if "repair_days" in pinned:
        fields.append("timeline.repair_days")
    if "photo_days" in pinned:
        fields.append("timeline.photo_days")
    if "funnel" in pinned:
        fields += ["steps.2.value", "steps.3.value", "steps.4.value", "steps.5.value"]
    if "peer_funnel" in pinned:
        fields += ["steps.1.peer", "steps.2.peer", "steps.3.peer", "steps.4.peer", "steps.5.peer", "peer_group.n"]
    return fields


def main() -> None:
    t0 = time.time()
    params = C.sim_params()
    today = C.today()
    src = C.connect()
    heroes = {str(h["stock_id"]): h for h in C.hero_overrides()["heroes"]}

    out = C.APP_DB
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = out.parent / (out.name + suffix)
        if p.exists():
            p.unlink()
    dst = sqlite3.connect(out)
    # 16 KB pages keep most real descriptions on one page (4 KB pages waste space on overflow pages)
    dst.execute("PRAGMA page_size = 16384")

    cur = C.read_df(src, "SELECT * FROM vehicles WHERE cohort = 'current' ORDER BY stock_id")
    ids = cur["stock_id"].astype(str).tolist()
    id_sql = ",".join(f"'{s}'" for s in ids)
    peers = C.read_df(src, f"SELECT * FROM funnel_peers WHERE stock_id IN ({id_sql})").set_index("stock_id")

    # vehicles (car facts; simulated columns carry a sim_ prefix or a sim_ flag)
    veh = cur.rename(columns={"noise_srp": "sim_noise_srp", "noise_ctr": "sim_noise_ctr", "noise_lead": "sim_noise_lead"})
    veh["peer_level"] = veh["stock_id"].map(peers["level"])
    veh["peer_n"] = veh["stock_id"].map(peers["n"])
    veh["pinned_fields_json"] = veh["stock_id"].map(lambda s: json.dumps(pinned_fields((heroes.get(s) or {}).get("pinned"))))
    # 1 = mileage, price, description and photo set come from hero_overrides.yaml (the team's deck listing,
    # #4521), not from the source data; the app labels them as such
    veh["demo_listing"] = veh["stock_id"].map(lambda s: int(bool((heroes.get(s) or {}).get("listing"))))
    keep = ["stock_id", "is_hero", "vin", "year", "make", "model", "trim", "body", "mileage", "price", "colour",
            "drivetrain", "fuel", "transmission", "description", "options_json", "features_json", "photo_count",
            "sim_description", "sim_photo_count", "demo_listing", "region", "peer_level", "peer_n", "vin_decoded", "demand_index",
            "supply_rel", "sim_noise_srp", "sim_noise_ctr", "sim_noise_lead", "pinned_fields_json"]
    veh_out = veh[keep].copy()
    veh_out.insert(keep.index("description"), "description_z", veh_out.pop("description").map(
        lambda t: appdb.pack_text(t) if isinstance(t, str) else None))
    C.write_df(dst, "vehicles", veh_out)

    # peer statistics: funnel peers (simulated), price/photo peers and description-length peers (real)
    ps = peers.reset_index().rename(columns={"level": "funnel_level", "n": "funnel_n", "repair_days": "peer_repair_days",
                                             "photo_days": "peer_photo_days"})
    market_cols = ["stock_id", "market_level", "market_n", "price_median", "photo_median", "supply_n", "high_supply",
                   "peer_prices_json", "words_level", "words_n", "words_median"]
    ps = ps.merge(cur[market_cols], on="stock_id", how="right")
    ps["peer_prices_json"] = ps["peer_prices_json"].map(
        lambda t: json.dumps(json.loads(t), separators=(",", ":")) if isinstance(t, str) and t else t)
    C.write_df(dst, "peer_stats", ps)

    # simulated events, funnel totals, hero daily rows
    ev = C.read_df(src, f"""SELECT stock_id, acquired_on, recon_start, recon_end, photographed_on, listed_on, sold_on
                            FROM sim_events WHERE stock_id IN ({id_sql})""")
    C.write_df(dst, "sim_events", ev)
    tot = C.read_df(src, f"""SELECT stock_id, COUNT(*) AS live_days, SUM(srp_views) AS srp_views,
                                    SUM(vdp_views) AS vdp_views, SUM(leads) AS leads, SUM(test_drives) AS test_drives
                             FROM sim_funnel_daily WHERE stock_id IN ({id_sql}) GROUP BY stock_id""")
    C.write_df(dst, "sim_funnel_totals", tot)
    hero_sql = ",".join(f"'{s}'" for s in heroes)
    C.write_df(dst, "sim_funnel_daily", C.read_df(src, f"SELECT * FROM sim_funnel_daily WHERE stock_id IN ({hero_sql})"))

    photos = C.read_df(src, f"SELECT * FROM photos WHERE stock_id IN ({id_sql})")
    for sid in heroes:   # real hero photos, if the team has added them (data/hero_photos/<stock>/<nn>.jpg)
        folder = C.ROOT / "data" / "hero_photos" / sid
        if folder.exists():
            for f in folder.glob("*.jpg"):
                pid = f"{sid}-{f.stem.zfill(2)}"
                photos.loc[photos["photo_id"] == pid, "path"] = f"/hero-photos/{sid}/{f.name}"
    # A caption that only repeats the angle adds nothing (most simulated photos); hand-written
    # captions such as "Moonroof open" stay. The table is clustered on (stock_id, position), the
    # order the API reads it in, so it needs no separate index.
    same = photos["caption"].fillna("").str.lower() == photos["angle_label"].fillna("").str.lower()
    photos.loc[same, "caption"] = None
    # photo_id is not stored: the API derives it as "<stock>-<position>", the same rule the build uses
    assert (photos["photo_id"] == photos["stock_id"].astype(str) + "-" + photos["position"].map(lambda n: f"{int(n):02d}")).all()
    dst.execute("""CREATE TABLE photos (stock_id TEXT NOT NULL, position INTEGER NOT NULL,
                   angle_label TEXT, caption TEXT, blur TEXT, lighting TEXT, is_active INTEGER, path TEXT,
                   sim_flag INTEGER, PRIMARY KEY (stock_id, position)) WITHOUT ROWID""")
    cols = ["stock_id", "position", "angle_label", "caption", "blur", "lighting", "is_active", "path", "sim_flag"]
    dst.executemany(f"INSERT INTO photos ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                    [tuple(None if pd.isna(v) else (int(v) if isinstance(v, (np.integer, bool, np.bool_)) else v) for v in row)
                     for row in photos[cols].itertuples(index=False)])

    # expected days (production survival model); #4521 is pinned to the deck's 24 days
    pred = C.read_df(src, f"SELECT stock_id, expected_days, model FROM predictions WHERE stock_id IN ({id_sql})")
    for sid, h in heroes.items():
        if (h.get("pinned") or {}).get("expected_days") is not None:
            pred.loc[pred["stock_id"] == sid, ["expected_days", "model"]] = [int(h["pinned"]["expected_days"]), "pinned_to_deck"]
    C.write_df(dst, "predictions", pred)

    vins = C.read_df(src, f"""SELECT c.vin, c.decoded_json, c.fetched_at FROM vin_cache c
                              JOIN vehicles v ON v.vin = c.vin WHERE v.cohort = 'current'""")
    # keep only the decoded fields the card shows (features are already in vehicles.features_json)
    vins["decoded_json"] = vins["decoded_json"].map(lambda t: json.dumps(
        {k: v for k, v in (json.loads(t) or {}).items() if k in vin_service.DISPLAY_FIELDS and v not in (None, "")},
        separators=(",", ":")))
    C.write_df(dst, "vin_cache", vins.drop_duplicates("vin"))

    market = C.read_df(src, "SELECT * FROM market_listings")
    market = market.sample(min(MARKET_SAMPLE, len(market)), random_state=params["seed"]).sort_values("listing_id")
    # trimmed: the facts a comparable needs (peer statistics are precomputed in peer_stats)
    C.write_df(dst, "market_listings", market[["year", "make", "model", "body", "mileage", "price", "photo_count"]])

    # meta
    model_results = json.loads((C.BUILD / "model_results.json").read_text())
    surv = next(m for m in model_results["models"] if m["name"] == "survival_weibull_aft")
    meta = {
        "build": C.get_meta(src, "build"), "simulation": C.get_meta(src, "simulation"), "sim_params": params,
        "as_of": today.isoformat(),
        "model": {"name": "Weibull AFT survival model (lifelines)", "test_c_index": surv["c_index"],
                  "features": model_results["features"]},
    }
    dst.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
    dst.executemany("INSERT INTO meta VALUES (?, ?)", [(k, json.dumps(v, default=str)) for k, v in meta.items()])
    dst.executescript(appdb.RUNTIME_SCHEMA + LOT_INDEX_SCHEMA)
    for col in ("stock_id",):
        for table in ("vehicles", "peer_stats", "sim_events", "sim_funnel_totals", "predictions"):
            dst.execute(f"CREATE UNIQUE INDEX ix_{table}_{col} ON {table}({col})")
    dst.execute("CREATE INDEX ix_daily_stock ON sim_funnel_daily(stock_id, date)")
    dst.execute("CREATE UNIQUE INDEX ix_vin ON vin_cache(vin)")
    if C.ROOT.joinpath("data", "llm_cache_seed.json").exists():
        rows = json.loads(C.ROOT.joinpath("data", "llm_cache_seed.json").read_text(encoding="utf-8") or "[]")
        dst.executemany("INSERT OR IGNORE INTO llm_cache VALUES (?, ?, ?, ?, ?, ?)",
                        [(r["key_hash"], r["task"], r["model"], r["prompt_version"],
                          r["response_json"] if isinstance(r["response_json"], str) else json.dumps(r["response_json"]),
                          r.get("created_at")) for r in rows])
    dst.commit()
    dst.close()

    # lot index: one diagnosis per car through the same engine the API uses
    con = appdb.connect(out)
    for sid in ids:
        engine.diagnosis(con, sid)
    log(f"diagnosed {len(ids)} cars in {time.time() - t0:.0f}s")

    # self-check: the API engine (app DB) and the build-DB path must agree on every car
    data = BuildData(src, ids)
    expected_map = dict(con.execute("SELECT stock_id, expected_days FROM predictions").fetchall())
    mismatches = []
    for sid in ids:
        api = json.loads(con.execute("SELECT diagnosis_json FROM diagnoses WHERE stock_id = ?", (sid,)).fetchone()[0])
        ref = data.diagnose(sid, today, expected_days=expected_map[sid])
        same = all(api[k] == ref[k] for k in COMPARE_KEYS) \
            and [s["status"] for s in api["steps"]] == [s["status"] for s in ref["steps"]] \
            and api["verdict"]["text"] == ref["verdict"]["text"] \
            and api["confidence"]["score"] == ref["confidence"]["score"] \
            and all(api["evidence"][k]["status"] == ref["evidence"][k]["status"] for k in api["evidence"])
        if not same:
            mismatches.append(sid)
    if mismatches:
        raise SystemExit(f"API engine and build data disagree for {len(mismatches)} cars, e.g. {mismatches[:5]}")
    log("self-check passed: API engine matches the build data for every car")

    # early-catch flag for each current car (checks on days 7-15 of its age)
    flags = []
    for sid in ids:
        flags.append((data.early_flag(sid, expected_days=expected_map[sid], today=today), sid))
    con.executemany("UPDATE lot_index SET early_flag = ? WHERE stock_id = ?", flags)
    con.execute("DELETE FROM diagnoses")        # recomputed on demand (<200 ms each); keeps the file small
    con.commit()
    con.execute("VACUUM")
    con.close()

    size_mb = out.stat().st_size / 1e6
    log(f"wrote {out} ({size_mb:.1f} MB){' - OVER the 8 MB target' if size_mb > 8 else ''}")

    # sample inventory for the ZIP (the full DB is rebuilt by the scripts)
    sample = veh[["stock_id", "vin", "year", "make", "model", "trim", "body", "mileage", "price", "colour", "drivetrain",
                  "photo_count", "sim_photo_count", "description", "sim_description", "demo_listing", "options_json",
                  "features_json"]]
    sample = sample.merge(ev[["stock_id", "acquired_on", "listed_on", "sold_on"]].rename(
        columns={"acquired_on": "sim_acquired_on", "listed_on": "sim_listed_on", "sold_on": "sim_sold_on"}), on="stock_id")
    # <= 2 MB (PRD 11): every demo car plus a seeded sample of the rest
    rest = sample[~sample["stock_id"].isin(heroes)].sample(SAMPLE_ROWS - len(heroes), random_state=params["seed"])
    sample = pd.concat([sample[sample["stock_id"].isin(heroes)], rest]).sort_values("stock_id")
    path = C.ROOT / "data" / "sample_inventory.csv"
    sample.to_csv(path, index=False)
    log(f"wrote {path} ({path.stat().st_size / 1e6:.2f} MB) in {time.time() - t0:.0f}s total")


if __name__ == "__main__":
    main()
