"""Step 1 of the pipeline (PRD 6, M1): real listings -> Demo Motors inventory + market comparables.

    python ml/build_dataset.py                 # open 2026 data (default, no account needed)
    python ml/build_dataset.py --source kaggle # the PRD's Kaggle CSV in data/raw/used_cars_data.csv

What it does:
1. Reads used listings, keeps price $3,000-$120,000, year >= 2012, mileage <= 200,000 and
   non-null make/model/year/price/VIN, and keeps one metro region (150 miles around a ZIP).
   These become market_listings (the comparables).
2. Picks the 10 hero cars, then samples Demo Motors' 1,500 current cars (#4001-#5500) and
   6,000 history cars (training only). A real dealer's name is never kept.
3. Computes each car's comparables (peer groups) for price, photo count and description length.
4. Decodes VINs with NHTSA vPIC (cached) and builds each car's feature list.
Writes data/build/lotlens_build.db. Then run ml/simulate.py.
"""
from __future__ import annotations

import argparse
import glob
import json
import sys
import time
import urllib.request
import zipfile
from datetime import date, timedelta

import numpy as np
import pandas as pd

import common as C
from app.core import features as F
from app.services import vin as vin_service


def log(msg: str) -> None:
    print(f"[build_dataset] {msg}", flush=True)


# --- downloads ---------------------------------------------------------------------------

def download(url: str, dest) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        return
    log(f"downloading {url}")
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "LotLens-prototype/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as fh:
        while chunk := resp.read(1 << 20):
            fh.write(chunk)
    tmp.replace(dest)


def ensure_open_data(cols: dict) -> None:
    download(cols["open"]["url"], C.ROOT / cols["open"]["file"])
    rb = cols["rebrowser"]
    first = date.fromisoformat(rb["first_day"])
    for d in range(rb["days"]):
        day = (first + timedelta(days=d)).isoformat()
        try:
            download(rb["url_pattern"].format(day=day), C.ROOT / rb["dir"] / f"{day}.parquet")
        except Exception as exc:  # a missing day only shrinks the calibration sample
            log(f"rebrowser {day}: {exc}")
    geo = C.ROOT / cols["geo"]["file"]
    if not geo.exists():
        zpath = geo.parent / "zcta.zip"
        download(cols["geo"]["url"], zpath)
        with zipfile.ZipFile(zpath) as zf:
            zf.extractall(geo.parent)


# --- sources -> canonical columns ----------------------------------------------------------

def region_centre(params: dict) -> tuple[float, float]:
    z = C.zip_centroids().set_index("zip5")
    row = z.loc[str(params["region"]["zip"]).zfill(5)]
    return float(row["lat"]), float(row["lon"])


def load_pool_open(cols: dict, params: dict) -> tuple[pd.DataFrame, pd.Series]:
    spec = cols["open"]
    m = spec["columns"]
    df = pd.read_parquet(C.ROOT / spec["file"], columns=list(m.values()))
    df = df.rename(columns={v: k for k, v in m.items()})
    df = df[df["stock_type"].astype(str).str.lower() == "used"].drop(columns=["stock_type", "seller_name"])
    df["model"] = df["model"].map(C.tidy_model)
    national = df.groupby(["make", "model"]).size()
    df["zip5"] = df["zip"].astype(str).str[:5]
    df = df.merge(C.zip_centroids(), on="zip5", how="left")
    lat0, lon0 = region_centre(params)
    df = df[C.haversine_miles(lat0, lon0, df["lat"], df["lon"]) <= params["region"]["radius_miles"]].copy()
    df["description"] = None
    df["options"] = [[] for _ in range(len(df))]
    return df, national


def load_pool_kaggle(cols: dict, params: dict) -> tuple[pd.DataFrame, pd.Series]:
    spec = cols["kaggle"]
    path = C.ROOT / spec["file"]
    if not path.exists():
        sys.exit(f"Missing {path}. Download the Kaggle 'US Used Cars Dataset' (ananaymital/us-used-cars-dataset) "
                 f"and put used_cars_data.csv in data/raw/, or run with --source open.")
    m = spec["columns"]
    header = pd.read_csv(path, nrows=0).columns
    usecols = [c for c in m.values() if c in header]
    rename = {v: k for k, v in m.items() if v in header}
    lat0, lon0 = region_centre(params)
    keep, national = [], None
    for i, chunk in enumerate(pd.read_csv(path, usecols=usecols, chunksize=spec["chunk_rows"], low_memory=False)):
        chunk = chunk.rename(columns=rename)
        chunk["model"] = chunk["model"].map(C.tidy_model)
        chunk = chunk[chunk["is_new"].astype(str).str.lower().isin(["false", "0"])]
        counts = chunk.groupby(["make", "model"]).size()
        national = counts if national is None else national.add(counts, fill_value=0)
        lat = pd.to_numeric(chunk["lat"], errors="coerce")
        lon = pd.to_numeric(chunk["lon"], errors="coerce")
        keep.append(chunk[C.haversine_miles(lat0, lon0, lat, lon) <= params["region"]["radius_miles"]])
        log(f"kaggle chunk {i + 1}: kept {sum(len(k) for k in keep):,} regional rows")
    df = pd.concat(keep, ignore_index=True)
    df["options"] = df["options"].map(F.parse_options)
    df["photo_count"] = np.nan          # Kaggle has no photo counts: the simulator draws them
    return df, national


def clean(df: pd.DataFrame) -> pd.DataFrame:
    """PRD 6 filters, type fixes and normalised labels."""
    df = df.copy()
    for col in ("price", "year", "mileage", "photo_count"):
        df[col] = pd.to_numeric(df.get(col), errors="coerce")
    df["vin"] = df["vin"].astype(str).str.strip().str.upper()
    df = df[df["price"].between(3000, 120000) & (df["year"] >= 2012) & df["mileage"].between(0, 200000)]
    df = df[df["make"].notna() & df["model"].notna() & (df["vin"].str.len() == 17)]
    df = df.drop_duplicates("vin").copy()
    df["year"] = df["year"].astype(int)
    df["mileage"] = df["mileage"].astype(int)
    df["price"] = df["price"].round().astype(int)
    df["make"] = df["make"].astype(str).str.strip()
    df["model"] = df["model"].map(C.tidy_model)
    df["trim"] = df.get("trim", "").fillna("").astype(str).str.strip()
    df["body"] = df["body"].map(C.normalize_body)
    df["drivetrain"] = df["drivetrain"].map(C.normalize_drive)
    df["colour"] = df.get("colour", "").fillna("").astype(str).str.strip().str.title()
    df["fuel"] = df.get("fuel", "").fillna("").astype(str).str.strip()
    df["transmission"] = df.get("transmission", "").fillna("").astype(str).str.strip()
    df["listing_id"] = df["listing_id"].astype(str)
    return df.reset_index(drop=True)


def load_words_reference_open(cols: dict) -> pd.DataFrame:
    """Real CarGurus descriptions (Rebrowser sample): length and feature-mention calibration."""
    spec = cols["rebrowser"]
    m = spec["columns"]
    files = sorted(glob.glob(str(C.ROOT / spec["dir"] / "*.parquet")))
    rb = pd.concat([pd.read_parquet(f, columns=list(m.values())) for f in files], ignore_index=True)
    rb = rb.rename(columns={v: k for k, v in m.items()}).drop_duplicates("listing_id")
    rb = rb[rb["description"].notna()].copy()
    # CarGurus wraps an options list in "[!@@Additional Info@@!]" markers; drop the marker only.
    rb["description"] = rb["description"].str.replace(r"\[!@@.*?@@!\]", " ", regex=True)
    rb["words"] = rb["description"].map(F.word_count)
    rb["model"] = rb["model"].map(C.tidy_model)
    rb["year"] = pd.to_numeric(rb["year"], errors="coerce")
    rb["mileage"] = pd.to_numeric(rb["mileage"], errors="coerce")
    rb = rb[rb["year"].notna() & rb["mileage"].notna()].copy()
    rb["year"] = rb["year"].astype(int)
    rb["body"] = rb["body"].map(C.normalize_body)
    rb["features"] = rb["options"].map(lambda o: sorted(F.options_to_features(list(o) if o is not None else [])))
    rb["mentioned"] = [sorted(F.features_in_text(d) & set(f)) for d, f in zip(rb["description"], rb["features"])]
    return rb[["listing_id", "make", "model", "year", "body", "mileage", "words", "features", "mentioned", "photo_count"]]


# --- derived market facts -------------------------------------------------------------------

def demand_index(pool: pd.DataFrame, national: pd.Series) -> pd.Series:
    """How much more common a model is in this region than nationally (dealers stock what sells)."""
    regional = pool.groupby(["make", "model"]).size()
    nat_share = national / national.sum()
    expected = nat_share.reindex(regional.index).fillna(1 / national.sum()) * len(pool)
    index = (regional + 5) / (expected + 5)               # +5 shrinks small counts towards 1
    return index.clip(0.3, 3.0)


def market_peer_stats(targets: pd.DataFrame, market: pd.DataFrame) -> pd.DataFrame:
    """Price, photo-count and supply comparables for each car, from real market listings."""
    pool, by_model, by_body = C.index_pool(market)
    prices = pool["price"].to_numpy()
    photos = pool["photo_count"].to_numpy(dtype=float)
    years, miles = pool["year"].to_numpy(), pool["mileage"].to_numpy()
    rows = []
    for t in targets.to_dict("records"):
        level, idx = C.peer_indices(t, pool, by_model, by_body, exclude_id=t["listing_id"])
        grp = by_model.get((t["make"], t["model"]))
        supply = 0
        if grp is not None:
            g = grp[0]
            supply = int(((np.abs(years[g] - t["year"]) <= 1) & (np.abs(miles[g] - t["mileage"]) <= 20000)
                          & (pool["listing_id"].to_numpy()[g] != t["listing_id"])).sum())
        ph = photos[idx] if len(idx) else np.array([])
        ph = ph[~np.isnan(ph)]
        peer_prices = prices[idx] if len(idx) else np.array([])
        sample = np.sort(peer_prices)
        if len(sample) > 150:  # keep the strip chart light: evenly spaced quantiles
            sample = sample[np.linspace(0, len(sample) - 1, 150).round().astype(int)]
        rows.append({
            "listing_id": t["listing_id"],
            "market_level": level,
            "market_n": int(len(idx)),
            "price_median": float(np.median(peer_prices)) if level and len(idx) else None,
            "photo_median": float(np.median(ph)) if level and len(ph) >= C.MIN_PEERS else None,
            "supply_n": supply,
            "peer_prices_json": json.dumps([int(p) for p in sample]) if level else "[]",
        })
    return pd.DataFrame(rows)


def words_peer_stats(targets: pd.DataFrame, words_ref: pd.DataFrame) -> pd.DataFrame:
    """Median real description length of comparable cars (no price rule: prices are locked)."""
    ref = words_ref.copy()
    ref["price"] = 0
    pool, by_model, by_body = C.index_pool(ref)
    words = pool["words"].to_numpy()
    rows = []
    for t in targets.to_dict("records"):
        level, idx = C.peer_indices(t, pool, by_model, by_body, use_price_rule=False)
        w = words[idx] if len(idx) else np.array([])
        rows.append({
            "listing_id": t["listing_id"], "words_level": level, "words_n": int(len(idx)),
            "words_median": float(np.median(w)) if level else None,
            "words_pool_json": json.dumps([int(x) for x in np.random.default_rng(0).permutation(w)[:60]]) if level else "[]",
        })
    return pd.DataFrame(rows)


# --- hero cars and cohorts --------------------------------------------------------------------

def pick_heroes(pool: pd.DataFrame, market: pd.DataFrame, heroes: list[dict], vin_db=None,
                offline_vin: bool = False) -> dict[str, str]:
    """Choose one real listing per hero from its 'pick' rule (deterministic: sorted by VIN)."""
    chosen: dict[str, str] = {}
    supply_cut = None
    for h in heroes:
        p = h["pick"]
        cand = pool[(pool["make"].str.lower() == p["make"].lower()) & (pool["model"].str.lower() == p["model"].lower())]
        if "vin" in p:
            cand = cand[cand["vin"] == p["vin"]]
        if "year" in p:
            cand = cand[cand["year"] == p["year"]]
        cand = cand[cand["year"].between(p.get("year_min", 0), p.get("year_max", 9999))]
        if "min_photos" in p:
            cand = cand[cand["photo_count"].fillna(0) >= p["min_photos"]]
        cand = cand[~cand["listing_id"].isin(chosen.values())].sort_values("vin")
        if "min_features" in p and vin_db is not None:   # needs enough known features (VIN decode)
            head = cand.head(400)
            decoded = (vin_service.cached(vin_db, head["vin"].tolist()) if offline_vin
                       else vin_service.decode_many(vin_db, head["vin"].tolist(), log=log))
            n_feats = [len(F.vin_to_features(decoded.get(v), d, f) | F.options_to_features(o))
                       for v, d, f, o in zip(head["vin"], head["drivetrain"], head["fuel"], head["options"])]
            cand = head[np.asarray(n_feats) >= p["min_features"]]
        if cand.empty:
            sys.exit(f"No candidate for hero {h['stock_id']} ({p})")
        stats = market_peer_stats(cand.head(400), market).set_index("listing_id")
        cand = cand.head(400).join(stats, on="listing_id")
        cand = cand[cand["market_level"].notna()]
        if "min_price_pct" in p:
            cand = cand[(cand["price"] - cand["price_median"]) / cand["price_median"] * 100 >= p["min_price_pct"]]
        if "max_price_pct" in p:   # keep price in line with comparables so price is not the cause
            cand = cand[(cand["price"] - cand["price_median"]) / cand["price_median"] * 100 <= p["max_price_pct"]]
        if "max_photos_ratio" in p:
            cand = cand[cand["photo_count"] < p["max_photos_ratio"] * cand["photo_median"]]
        if p.get("high_supply"):
            if supply_cut is None:
                sample = pool.sample(min(3000, len(pool)), random_state=1)
                supply_cut = float(np.quantile(market_peer_stats(sample, market)["supply_n"], 0.85))
            cand = cand[cand["supply_n"] > supply_cut]
        if cand.empty:
            sys.exit(f"No candidate meets the rule for hero {h['stock_id']} ({p})")
        chosen[str(h["stock_id"])] = cand.iloc[0]["listing_id"]
        log(f"hero #{h['stock_id']}: {cand.iloc[0]['year']} {p['make']} {p['model']} VIN {cand.iloc[0]['vin']}")
    return chosen


def assign_cohorts(pool: pd.DataFrame, hero_ids: dict[str, str], params: dict) -> pd.DataFrame:
    rng = np.random.default_rng(params["seed"])
    n_cur, n_hist = params["cohorts"]["current"]["n"], params["cohorts"]["history"]["n"]
    hero_listing = set(hero_ids.values())
    rest = pool[~pool["listing_id"].isin(hero_listing)]
    order = rng.permutation(len(rest))
    cur = rest.iloc[order[: n_cur - len(hero_ids)]]
    hist = rest.iloc[order[n_cur - len(hero_ids): n_cur - len(hero_ids) + n_hist]]
    heroes = pool[pool["listing_id"].isin(hero_listing)]

    first = params["cohorts"]["current"]["first_stock_number"]
    taken = {int(s) for s in hero_ids}
    free = [n for n in range(first, first + n_cur) if n not in taken]
    free = list(rng.permutation(free))
    by_listing = {v: k for k, v in hero_ids.items()}
    cur = cur.assign(stock_id=[str(n) for n in free[: len(cur)]], cohort="current", is_hero=0)
    heroes = heroes.assign(stock_id=heroes["listing_id"].map(by_listing), cohort="current", is_hero=1)
    hist = hist.assign(stock_id=[f"H{i + 1:05d}" for i in range(len(hist))], cohort="history", is_hero=0)
    return pd.concat([heroes, cur, hist], ignore_index=True)


# --- main ---------------------------------------------------------------------------------------

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=["open", "kaggle"], default="open")
    ap.add_argument("--offline-vin", action="store_true", help="use cached VIN decodes only (no network)")
    args = ap.parse_args()
    t0 = time.time()
    params = C.sim_params()
    cols = C.load_yaml("columns.yaml")
    heroes = C.hero_overrides()["heroes"]

    if args.source == "open":
        ensure_open_data(cols)
        raw, national = load_pool_open(cols, params)
    else:
        raw, national = load_pool_kaggle(cols, params)
    pool = clean(raw)
    log(f"{args.source}: {len(pool):,} regional used listings after PRD filters ({params['region']['name']})")

    if args.source == "open":
        words_ref = load_words_reference_open(cols)
    else:  # Kaggle descriptions are real: the region's own listings are the word comparables
        words_ref = pool[pool["description"].notna()].assign(
            words=lambda d: d["description"].map(F.word_count),
            features=lambda d: d["options"].map(lambda o: sorted(F.options_to_features(o))))
        words_ref["mentioned"] = [sorted(F.features_in_text(d) & set(f))
                                  for d, f in zip(words_ref["description"], words_ref["features"])]
    log(f"description reference: {len(words_ref):,} real descriptions")

    vin_db = C.connect(C.RAW / "vin_cache.db")
    vin_service.ensure_table(vin_db)
    hero_ids = pick_heroes(pool, pool, heroes, vin_db, args.offline_vin)
    cars = assign_cohorts(pool, hero_ids, params)
    history_ids = set(cars.loc[cars["cohort"] == "history", "listing_id"])
    market = pool[~pool["listing_id"].isin(history_ids)].copy()   # history cars are past sales
    log(f"Demo Motors: {int((cars.cohort == 'current').sum())} current + {int((cars.cohort == 'history').sum())} history cars; "
        f"{len(market):,} market listings")

    # Hero listing overrides (#4521's demo listing: car facts and text from the deck).
    for h in heroes:
        lst = h.get("listing")
        if not lst:
            continue
        i = cars.index[cars["stock_id"] == str(h["stock_id"])][0]
        for key in ("trim", "mileage", "price", "description"):
            if key in lst:
                cars.at[i, key] = lst[key]
        if "options" in lst:
            options = cars["options"].tolist()
            options[i] = list(lst["options"])
            cars["options"] = options
        if "photos" in lst:
            cars.at[i, "photo_count"] = len(lst["photos"].get("active", []))

    log("computing comparables (price, photos, supply, description length)")
    cars = cars.merge(market_peer_stats(cars, market), on="listing_id", how="left")
    cars = cars.merge(words_peer_stats(cars, words_ref), on="listing_id", how="left")
    demand = demand_index(pool, national)
    cars["demand_index"] = [float(demand.get((mk, md), 1.0)) for mk, md in zip(cars["make"], cars["model"])]
    cut = float(np.quantile(cars["supply_n"], 1 - params["thresholds"]["oversupply_top_share"]))
    cars["high_supply"] = (cars["supply_n"] > cut).astype(int)
    cars["supply_rel"] = cars["supply_n"].clip(lower=1) / max(float(np.median(cars["supply_n"].clip(lower=1))), 1.0)

    if args.offline_vin:
        decoded = vin_service.cached(vin_db, cars["vin"].tolist())
    else:
        decoded = vin_service.decode_many(vin_db, cars["vin"].tolist(), log=log)
    log(f"VIN decodes available for {len(decoded):,} of {len(cars):,} cars")
    feats = []
    for r in cars.itertuples():
        f = F.vin_to_features(decoded.get(r.vin), r.drivetrain, r.fuel) | F.options_to_features(r.options)
        order = {n: i for i, n in enumerate(F.canonical_features())}
        feats.append(json.dumps(sorted(f, key=lambda x: order.get(x, 999))))
    cars["features_json"] = feats
    cars["vin_decoded"] = cars["vin"].map(lambda v: 1 if v in decoded else 0)
    cars["options_json"] = cars["options"].map(lambda o: json.dumps(list(o)))
    cars["region"] = params["region"]["name"]

    con = C.connect()
    keep = ["stock_id", "cohort", "is_hero", "listing_id", "vin", "year", "make", "model", "trim", "body", "mileage",
            "price", "colour", "drivetrain", "fuel", "transmission", "description", "options_json", "photo_count",
            "region", "features_json", "vin_decoded", "demand_index", "supply_n", "supply_rel", "high_supply",
            "market_level", "market_n", "price_median", "photo_median", "peer_prices_json",
            "words_level", "words_n", "words_median", "words_pool_json"]
    C.write_df(con, "vehicles", cars[keep])
    market_out = market.assign(description_words=market["description"].map(
        lambda d: F.word_count(d) if isinstance(d, str) else None), region=params["region"]["name"])
    C.write_df(con, "market_listings", market_out[["listing_id", "vin", "year", "make", "model", "trim", "body",
                                                   "mileage", "price", "photo_count", "description_words", "region"]])
    vin_service.ensure_table(con)
    con.executemany("INSERT OR REPLACE INTO vin_cache VALUES (?, ?, datetime('now'))",
                    [(v, json.dumps(d)) for v, d in decoded.items()])

    # Calibration for the simulated description writer and photo counts (real distributions).
    with_feats = words_ref[words_ref["features"].map(len) >= 3]
    missing_share = (1 - with_feats["mentioned"].map(len) / with_feats["features"].map(len)).round(3)
    C.set_meta(con, "calibration", {
        "missing_share": missing_share.sample(min(3000, len(missing_share)), random_state=0).tolist(),
        "share_missing_2plus": float(((with_feats["features"].map(len) - with_feats["mentioned"].map(len)) >= 2).mean()),
        "share_under_60_words": float((words_ref["words"] < 60).mean()),
        "median_words": float(words_ref["words"].median()),
        "photo_counts": pd.to_numeric(words_ref.get("photo_count"), errors="coerce").dropna().astype(int)
                          .sample(min(3000, int(words_ref.get("photo_count").notna().sum())), random_state=0).tolist()
                          if "photo_count" in words_ref else [],
    })
    C.set_meta(con, "build", {"source": args.source, "region": params["region"], "market_listings": len(market),
                              "regional_pool": len(pool), "description_reference": len(words_ref),
                              "heroes": hero_ids, "built_at": time.strftime("%Y-%m-%d %H:%M:%S")})
    con.commit()
    log(f"wrote {C.BUILD_DB} in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
