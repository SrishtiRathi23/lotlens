"""Step 2 of the pipeline (PRD 6, M2): simulate each car's history with known causes.

    python ml/simulate.py

For every Demo Motors car (seed 42, "today" = 2026-12-04) this script:
1. draws a purchase date and the random faults (slow repair, slow photos, weak main photo,
   slow lead response) with the PRD probabilities;
2. builds the listing: real photo counts and descriptions where the source has them,
   otherwise simulated ones (labelled), plus simulated photo angles;
3. measures the listing faults from that listing (overpriced, oversupply, few photos, thin
   description, features not listed) with the same rules the API uses;
4. simulates repair -> photos -> live listing -> daily search views, listing views, leads,
   test drives -> sale, until the car sells, is wholesaled at 150 days, or "today";
5. computes each car's funnel peer group (similar Demo Motors cars) for the journey check.
Writes sim_events, sim_funnel_daily, sim_faults (ground truth: evaluation only), photos,
funnel_peers. Every column produced here is simulated.
"""
from __future__ import annotations

import json
import time
import zlib
from datetime import date, timedelta

import numpy as np
import pandas as pd

import common as C
import describe
from app.core import counterfactual as cf
from app.core import simkernel as K
from app.core.constants import CHECKLIST_ANGLES
from app.core.features import features_in_text, word_count

OTHER_CAPTIONS = [
    "Passenger side", "Front view", "Rear view", "Headlight detail", "Steering wheel", "Center console",
    "Infotainment screen", "Door panel", "Trunk detail", "Badge detail", "Roof detail", "Tyre tread",
    "Second row detail", "Climate controls", "Gear selector", "Grille detail", "Tail light detail",
    "Interior overview", "Engine bay", "Mirror detail", "Driver display", "Seat controls", "Door sill",
    "Rear lights at dusk", "Cup holders", "Glovebox", "Rear doors open", "Front doors open", "Tailgate open",
]
RANDOM_FAULTS = ("slow_recon", "slow_photos", "weak_main_photo", "slow_lead_response")


def log(msg: str) -> None:
    print(f"[simulate] {msg}", flush=True)


def car_seed(seed: int, stock_id: str, salt: int = 0) -> list[int]:
    return [seed, zlib.crc32(str(stock_id).encode()), salt]


def simulate_photos(rng: np.random.Generator, count: int, weak_main: bool) -> list[dict]:
    """Simulated angle labels and quality flags for a listing with `count` photos."""
    if count <= 0:
        return []
    main = {"angle": CHECKLIST_ANGLES[0], "blur": "low", "lighting": "good"}
    if weak_main:
        kind = rng.choice(["angle", "blur", "dark"])
        if kind == "angle":
            main["angle"] = str(rng.choice([CHECKLIST_ANGLES[1], CHECKLIST_ANGLES[2], CHECKLIST_ANGLES[7]]))
        elif kind == "blur":
            main["blur"] = "high"
        else:
            main["lighting"] = "dim"
    q = 0.97 if count >= 20 else 0.9 if count >= 12 else 0.75
    rest = [a for a in CHECKLIST_ANGLES if a != main["angle"] and rng.random() < q][: count - 1]
    photos = [main] + [{"angle": a, "blur": "low", "lighting": "good"} for a in rest]
    i = 0
    while len(photos) < count:
        cap = OTHER_CAPTIONS[i % len(OTHER_CAPTIONS)] + ("" if i < len(OTHER_CAPTIONS) else f" {i // len(OTHER_CAPTIONS) + 1}")
        photos.append({"angle": "other", "caption": cap, "blur": "low", "lighting": "good"})
        i += 1
    for k, p in enumerate(photos):
        p.setdefault("caption", p["angle"].capitalize())
        if k > 0:  # occasional blurry or dark shots after the main photo
            if rng.random() < 0.03:
                p["blur"] = "high"
            if rng.random() < 0.03:
                p["lighting"] = "dim"
        p["position"] = k + 1
        p["is_active"] = 1
    return photos


def hero_photos(spec: dict) -> list[dict]:
    photos = []
    for active, items in ((1, spec.get("active", [])), (0, spec.get("inactive", []))):
        for item in items:
            photos.append({"angle": item["angle"], "caption": item.get("caption", item["angle"].capitalize()),
                           "blur": item.get("blur", "low"), "lighting": item.get("lighting", "good"),
                           "is_active": active, "position": len(photos) + 1})
    return photos


def spread(total: int, days: int, rng: np.random.Generator) -> np.ndarray:
    """Split a pinned total across days (deterministic multinomial)."""
    if days <= 0:
        return np.zeros(0, dtype=int)
    return rng.multinomial(int(total), np.ones(days) / days)


def acquisition_date(rng: np.random.Generator, cohort: str, params: dict, today: date) -> date:
    if cohort == "current":
        return today - timedelta(days=int(rng.integers(1, params["cohorts"]["current"]["acquired_window_days"] + 1)))
    start = date.fromisoformat(params["cohorts"]["history"]["acquired_start"])
    end = date.fromisoformat(params["cohorts"]["history"]["acquired_end"])
    return start + timedelta(days=int(rng.integers(0, (end - start).days + 1)))


def main() -> None:
    t0 = time.time()
    params = C.sim_params()
    today = C.today()
    con = C.connect()
    cars = C.read_df(con, "SELECT * FROM vehicles")
    calib = C.get_meta(con, "calibration")
    heroes = {str(h["stock_id"]): h for h in C.hero_overrides()["heroes"]}
    missing_share = np.asarray(calib["missing_share"] or [0.2])
    thresholds = params["thresholds"]
    wholesale = params["wholesale_age_days"]

    events, daily_rows, fault_rows, photo_rows, listing_updates = [], [], [], [], []
    for car in cars.to_dict("records"):
        sid = str(car["stock_id"])
        rng = np.random.default_rng(car_seed(params["seed"], sid))
        hero = heroes.get(sid)
        scenario = (hero or {}).get("scenario", {})
        pinned = (hero or {}).get("pinned")
        features = json.loads(car["features_json"])

        # 1. purchase date and random faults
        acquired = acquisition_date(rng, car["cohort"], params, today)
        draws = {f: bool(rng.random() < params["faults"][f]["p"]) for f in RANDOM_FAULTS}
        if hero:
            acquired = today - timedelta(days=int((pinned or scenario)["age_days"]))
            draws = {f: f in scenario.get("faults", []) for f in RANDOM_FAULTS}

        # 2. listing: photos and description (real when the source has them)
        sim_photo_count = 0
        if hero and hero.get("listing", {}).get("photos"):
            photos = hero_photos(hero["listing"]["photos"])
        else:
            count = car["photo_count"]
            if count is None or (isinstance(count, float) and np.isnan(count)):
                sim_photo_count = 1   # no real count: draw one (PRD: p = 0.20 of a low count)
                lo, hi = params["photos"]["low_count"] if rng.random() < params["faults"]["few_photos"]["p"] \
                    else params["photos"]["typical_count"]
                count = int(rng.integers(lo, hi + 1))
            photos = simulate_photos(rng, int(count), draws["weak_main_photo"])

        description = car["description"]
        sim_description = 0
        if not isinstance(description, str) or not description.strip():
            sim_description = 1
            pool = json.loads(car["words_pool_json"] or "[]")
            target = int(rng.choice(pool)) if pool else int(calib["median_words"])
            share = float(rng.choice(missing_share))
            omit = set(rng.choice(features, size=int(round(share * len(features))), replace=False)) if features else set()
            if scenario.get("description") == "thin":     # a short listing that names none of its features
                target, omit = 32, set(features)
            elif scenario.get("description") == "omit_features":
                target = int(car["words_median"] or calib["median_words"])
                omit = set(features[: max(3, len(features) - 2)])
            elif hero:
                target, omit = int(car["words_median"] or calib["median_words"]), set()
            description = describe.write_description(car, features, target, omit, rng,
                                                     params["description"]["min_words"],
                                                     params["description"]["max_words"])

        # 3. measured listing faults (same rules as the API's live re-diagnosis)
        listing = {"photos": photos, "description": description, "price": car["price"]}
        market = {"photo_median": car["photo_median"], "price_median": car["price_median"]}
        faults = cf.listing_faults(listing, features, market, thresholds)
        faults |= {f for f in ("slow_recon", "slow_photos", "slow_lead_response") if draws[f]}
        if car["high_supply"]:
            faults.add("market_oversupply")
        timing_spec = pinned or scenario
        if timing_spec.get("repair_days", 0) > params["timing"]["repair_days"][1]:
            faults.add("slow_recon")       # a pinned long repair is a slow-repair fault
        if timing_spec.get("photo_days", 0) > params["timing"]["photo_days"][1]:
            faults.add("slow_photos")

        # 4. timeline and daily funnel
        vehicle = {k: car[k] for k in ("year", "make", "body", "price", "mileage", "demand_index", "supply_rel")}
        end_on = min(today, acquired + timedelta(days=wholesale))
        timeline = None
        if pinned:
            recon_end = acquired + timedelta(days=pinned["repair_days"])
            listed = recon_end + timedelta(days=pinned["photo_days"])
            timeline = {"acquired_on": acquired, "recon_start": acquired, "recon_end": recon_end,
                        "photographed_on": listed, "listed_on": listed}
        elif "repair_days" in scenario or "photo_days" in scenario:
            base = K.draw_timeline(np.random.default_rng(car_seed(params["seed"], sid, 1)), faults, acquired, params)
            repair = scenario.get("repair_days", (base["recon_end"] - acquired).days)
            photo_d = scenario.get("photo_days", (base["photographed_on"] - base["recon_end"]).days)
            recon_end = acquired + timedelta(days=repair)
            timeline = {"acquired_on": acquired, "recon_start": acquired, "recon_end": recon_end,
                        "photographed_on": recon_end + timedelta(days=photo_d),
                        "listed_on": recon_end + timedelta(days=photo_d)}
        sim = K.simulate_car(vehicle, faults, acquired, end_on, params, car_seed(params["seed"], sid, 2),
                             allow_sale=not hero, timeline=timeline)
        tl, daily = sim["timeline"], sim["daily"]
        if pinned:   # #4521: pin the deck's funnel totals, spread over its live days
            n = (today - tl["listed_on"]).days
            r2 = np.random.default_rng(car_seed(params["seed"], sid, 3))
            daily = {"srp_views": spread(pinned["funnel"]["srp"], n, r2), "vdp_views": spread(pinned["funnel"]["vdp"], n, r2),
                     "leads": spread(pinned["funnel"]["leads"], n, r2), "test_drives": spread(pinned["funnel"]["test_drives"], n, r2)}

        sold = tl["sold_on"]
        exit_kind = "sold" if sold else ("wholesale" if end_on < today else "on_lot")
        events.append({"stock_id": sid, "acquired_on": acquired.isoformat(),
                       "recon_start": tl["recon_start"].isoformat(),
                       "recon_end": tl["recon_end"].isoformat() if tl["recon_end"] else None,
                       "photographed_on": tl["photographed_on"].isoformat() if tl["photographed_on"] else None,
                       "listed_on": tl["listed_on"].isoformat() if tl["listed_on"] else None,
                       "sold_on": sold.isoformat() if sold else None,
                       "end_on": (sold or end_on).isoformat(), "exit": exit_kind})
        if tl["listed_on"] is not None:
            n = len(daily["srp_views"])
            for i in range(n):
                daily_rows.append((sid, (tl["listed_on"] + timedelta(days=i)).isoformat(), int(daily["srp_views"][i]),
                                   int(daily["vdp_views"][i]), int(daily["leads"][i]), int(daily["test_drives"][i])))
        for f in params["faults"]:
            fault_rows.append((sid, f, int(f in faults)))
        for p in photos:
            photo_rows.append((f"{sid}-{p['position']:02d}", sid, p["position"], p["angle"], p.get("caption", ""),
                               p["blur"], p["lighting"], int(p["is_active"]), None, 1))
        listing_updates.append({"stock_id": sid, "description": description, "sim_description": sim_description,
                                "photo_count": sum(1 for p in photos if p["is_active"]), "sim_photo_count": sim_photo_count,
                                "noise_srp": sim["noise"]["srp"], "noise_ctr": sim["noise"]["ctr"],
                                "noise_lead": sim["noise"]["lead"]})

    log(f"simulated {len(events):,} cars, {len(daily_rows):,} live days")
    ev = pd.DataFrame(events)
    C.write_df(con, "sim_events", ev)
    C.write_df(con, "sim_funnel_daily", pd.DataFrame(daily_rows, columns=["stock_id", "date", "srp_views", "vdp_views", "leads", "test_drives"]))
    C.write_df(con, "sim_faults", pd.DataFrame(fault_rows, columns=["stock_id", "fault", "is_active"]))
    C.write_df(con, "photos", pd.DataFrame(photo_rows, columns=["photo_id", "stock_id", "position", "angle_label", "caption",
                                                                "blur", "lighting", "is_active", "path", "sim_flag"]))
    upd = pd.DataFrame(listing_updates)
    cars = cars.drop(columns=["description", "photo_count"]).merge(upd, on="stock_id")
    C.write_df(con, "vehicles", cars)
    con.execute("CREATE INDEX IF NOT EXISTS ix_daily ON sim_funnel_daily(stock_id, date)")

    funnel_peers = compute_funnel_peers(con, cars, ev, heroes)
    C.write_df(con, "funnel_peers", funnel_peers)
    report(con, params)
    con.commit()
    log(f"done in {time.time() - t0:.0f}s")


def car_aggregates(con, cars: pd.DataFrame, ev: pd.DataFrame) -> pd.DataFrame:
    tot = C.read_df(con, """SELECT stock_id, COUNT(*) AS live_days, SUM(srp_views) AS srp, SUM(vdp_views) AS vdp,
                                   SUM(leads) AS leads, SUM(test_drives) AS td FROM sim_funnel_daily GROUP BY stock_id""")
    agg = cars[["stock_id", "make", "model", "year", "mileage", "body", "price"]].merge(ev, on="stock_id").merge(tot, on="stock_id", how="left")
    agg[["live_days", "srp", "vdp", "leads", "td"]] = agg[["live_days", "srp", "vdp", "leads", "td"]].fillna(0)
    d = lambda col: pd.to_datetime(agg[col])
    agg["ttl"] = (d("listed_on") - d("acquired_on")).dt.days
    agg["repair_days"] = (d("recon_end") - d("recon_start")).dt.days
    agg["photo_days"] = (d("photographed_on") - d("recon_end")).dt.days
    return agg


def compute_funnel_peers(con, cars: pd.DataFrame, ev: pd.DataFrame, heroes: dict) -> pd.DataFrame:
    """Peer medians for the journey check, from similar Demo Motors cars (excluding the car itself).

    Each rate uses only peers with enough data for that step (the same minimums as PRD 7.3).
    """
    agg = car_aggregates(con, cars, ev)
    pool, by_model, by_body = C.index_pool(agg.assign(listing_id=agg["stock_id"]))
    a = {k: pool[k].to_numpy(dtype=float) for k in ("live_days", "srp", "vdp", "leads", "td", "ttl", "repair_days", "photo_days")}
    rows = []
    for t in pool.to_dict("records"):
        level, idx = C.peer_indices(t, pool, by_model, by_body, exclude_id=t["stock_id"])
        sid = t["stock_id"]
        if sid in heroes and heroes[sid].get("pinned"):
            rows.append({"stock_id": sid, **heroes[sid]["pinned"]["peer_funnel"]})
            continue
        if level is None:
            rows.append({"stock_id": sid, "level": None, "n": int(len(idx))})
            continue
        ld, srp, vdp, leads, td = (a[k][idx] for k in ("live_days", "srp", "vdp", "leads", "td"))
        med = lambda x: float(np.median(x)) if len(x) else None
        rows.append({
            "stock_id": sid, "level": int(level), "n": int(len(idx)),
            "srp_per_day": med(srp[ld >= 7] / ld[ld >= 7]),
            "ctr": med(vdp[srp >= 200] / srp[srp >= 200]),
            "lead_rate": med(leads[vdp >= 80] / vdp[vdp >= 80]),
            "td_rate": med(td[leads >= 5] / leads[leads >= 5]),
            "srp_total": float(srp.sum()),
            "ttl": med(a["ttl"][idx][~np.isnan(a["ttl"][idx])]),
            "repair_days": med(a["repair_days"][idx][~np.isnan(a["repair_days"][idx])]),
            "photo_days": med(a["photo_days"][idx][~np.isnan(a["photo_days"][idx])]),
        })
    return pd.DataFrame(rows)


def report(con, params) -> None:
    """Quick calibration print: the PRD asks for a fault-free median of 25-35 days and 30-40% unsold."""
    df = C.read_df(con, """SELECT e.*, v.cohort, (SELECT SUM(is_active) FROM sim_faults f WHERE f.stock_id = e.stock_id) AS n_faults
                           FROM sim_events e JOIN vehicles v USING (stock_id)""")
    from lifelines import KaplanMeierFitter

    df["dts"] = (pd.to_datetime(df["end_on"]) - pd.to_datetime(df["acquired_on"])).dt.days
    clean = df[df["n_faults"] == 0]
    cur = df[df["cohort"] == "current"]
    km = KaplanMeierFitter().fit(clean["dts"], clean["exit"] == "sold") if len(clean) else None
    stats = {
        "fault_free_median_dts_km": float(km.median_survival_time_) if km is not None else None,
        "fault_free_n": int((df["n_faults"] == 0).sum()),
        "all_sold_median_dts": float(df.loc[df["exit"] == "sold", "dts"].median()),
        "current_unsold_share": float((cur["exit"] == "on_lot").mean()),
        "history_wholesale_share": float((df.loc[df["cohort"] == "history", "exit"] == "wholesale").mean()),
        "fault_rates": C.read_df(con, "SELECT fault, AVG(is_active) AS rate FROM sim_faults GROUP BY fault").set_index("fault")["rate"].round(3).to_dict(),
    }
    C.set_meta(con, "simulation", stats)
    log(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
