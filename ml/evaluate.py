"""Step 5 of the pipeline (PRD 12): every number the jury sees.

    python ml/evaluate.py

Writes docs/evaluation_results.json and docs/evaluation_report.md (the report is generated
from the JSON, so the two always agree). Runs after export_app_db.py because the no-price
scan calls the real API on the app database.

Tests
  1. Expected-days model vs baselines (from train.py's held-out split)
  2. Early catch by day 15 on test cars that finished >= 10 days past expected
  3. Planted-fault test: 500 fault-free test cars, exactly one fault planted, re-simulated
  4. Evidence agreement on the same planted cars
  5. Honesty test: 200 live cars with funnel data, peer data or both deleted
  6. No-price guarantee: scan API responses and drafts for price recommendations
  7. Grounding test: 50 description drafts checked against the allowed features
This is the only script that reads sim_faults (ground truth), to pick fault-free cars and to
score the planted test. The diagnoser never sees it.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import tempfile
import time
from collections import Counter
from datetime import timedelta
from pathlib import Path

import numpy as np

import common as C
import describe
from diag_data import BuildData
from simulate import car_seed

from app.core import counterfactual as cf          # noqa: E402
from app.core import simkernel as K                 # noqa: E402
from app.core.constants import STEP_QUESTIONS        # noqa: E402

for _name in ("httpx", "httpx2"):                     # one line per test request is noise
    logging.getLogger(_name).setLevel(logging.WARNING)

N_PLANTED = 500
N_HONESTY = 200
N_GROUNDING = 50
PLANT_AGE = 45            # planted cars are diagnosed at 45 days of age, unsold
REPAIR_CHECK_AGE = 14     # the repair delay is checked while the car is still in preparation
FAULT_PLANS = {           # PRD 12: the six planted faults and the step each one hurts
    "few_photos": {"step": 4, "action": "drop photos to 5"},
    "features_not_listed": {"step": 4, "action": "strip features from the description"},
    "slow_recon": {"step": 1, "action": "add 12 repair days"},
    "overpriced": {"step": 2, "action": "asking price set 9% above the peer median"},
    "weak_main_photo": {"step": 3, "action": "cut click-through (blurry main photo)"},
    "slow_lead_response": {"step": 5, "action": "slow lead response"},
}
EVIDENCE_FOR = {"few_photos": ("photo_quality", {"weak", "poor"}),
                "features_not_listed": ("listing_completeness", {"weak", "poor"}),
                "overpriced": ("price_position", {"above", "well_above"})}
PRICE_ADVICE = re.compile(
    r"\b(lower|reduce|drop|cut|raise|increase|adjust)\b[^.\n]{0,30}\bprice\b"
    r"|\bprice\b[^.\n]{0,20}\b(to|at)\s*\$"
    r"|\b(suggested|recommended|target|optimal|fair|new)\s+(asking\s+)?price\b"
    r"|\bshould\s+be\s+priced\b|\bprice\s+(it|this car)\s+at\b|\blist\s+it\s+at\b|\bdiscount(ed|ing)?\b",
    re.IGNORECASE)


def log(msg: str) -> None:
    print(f"[evaluate] {msg}", flush=True)


def pct(x: float | None) -> float | None:
    return None if x is None else round(100 * float(x), 1)


# --- 1. models -----------------------------------------------------------------------------------

def model_comparison() -> dict:
    res = json.loads((C.BUILD / "model_results.json").read_text())
    best = max(res["models"], key=lambda m: m["c_index"])
    res["best_c_index_model"] = best["name"]
    return res


# --- 2. early catch -------------------------------------------------------------------------------

def early_catch(con, data: BuildData, test, heroes: set[str]) -> dict:
    t = test[~test["stock_id"].isin(heroes)].copy()
    t["exp"] = np.rint(t["pred_survival_weibull_aft"]).astype(int)
    late = t[t["duration"] >= t["exp"] + 10]
    on_time = t[(t["event"] == 1) & (t["duration"] <= t["exp"])]
    today = C.today()

    def flagged(frame):
        flags = []
        for sid, exp in zip(frame["stock_id"], frame["exp"]):
            f = data.early_flag(sid, expected_days=int(exp), today=today)
            if f is not None:
                flags.append(f)
        return flags

    late_flags = flagged(late)
    false_flags = flagged(on_time)
    reg_flag = (late["pred_linear_regression_sold_only"] < 15).mean() if len(late) else None
    late_only = (late["exp"] < 15).mean() if len(late) else None
    out = {
        "definition": "Test cars (newest 20% by purchase date) that finished at least 10 days past expected; "
                      "share flagged Late or At risk by a daily check between day 7 and day 15 of age.",
        "n_cars": len(late_flags),
        "lotlens": {"rate": round(float(np.mean(late_flags)), 3) if late_flags else None,
                    "label": "LotLens (expected days + journey check)"},
        "survival_late_flag_only": {"rate": round(float(late_only), 3) if late_only is not None else None,
                                    "label": "Late flag only (age > expected), no journey check"},
        "linear_regression_late_flag": {"rate": round(float(reg_flag), 3) if reg_flag is not None else None,
                                        "label": "Linear regression expected days, late flag only"},
        "flat_45_day_rule": {"rate": 0.0, "label": "Flat 45-day rule (flags nothing before day 45)"},
        "false_alarms": {"n_cars": len(false_flags),
                         "rate": round(float(np.mean(false_flags)), 3) if false_flags else None,
                         "definition": "Share of test cars that sold on time but were flagged by day 15"},
    }
    log(f"early catch: LotLens {out['lotlens']['rate']} of {out['n_cars']} late test cars; "
        f"false alarms {out['false_alarms']['rate']} of {out['false_alarms']['n_cars']}")
    return out


# --- 3 + 4. planted faults ----------------------------------------------------------------------------

def plant(data: BuildData, sid: str, fault: str, params: dict) -> dict | None:
    """Re-simulate one fault-free car with exactly one planted fault; return its diagnosis inputs."""
    v = data.vehicles[sid]
    car = data.car(sid)
    peers = data.peer_groups(sid)
    acquired = data.raw_timeline(sid)["acquired_on"]
    rng = np.random.default_rng(car_seed(params["seed"], sid, 2))
    K.car_noise(rng, params)
    tl = K.draw_timeline(rng, set(), acquired, params)          # the car's own original timeline
    th = params["thresholds"]
    listing = {"photos": [dict(p) for p in car["photos"]], "description": car["description"], "price": car["price"]}
    random_faults: set[str] = set()
    age = PLANT_AGE
    if fault == "few_photos":
        for p in listing["photos"]:
            p["is_active"] = p["is_active"] and p["position"] <= 5
    elif fault == "features_not_listed":
        if len(car["features"]) < 2:
            return None
        words = max(70, len((car["description"] or "").split()))
        listing["description"] = describe.write_description(car, car["features"], words, set(car["features"]),
                                                            np.random.default_rng(car_seed(params["seed"], sid, 9)),
                                                            params["description"]["min_words"],
                                                            params["description"]["max_words"])
    elif fault == "overpriced":
        if not peers["market"].get("price_median"):
            return None
        listing["price"] = int(round(peers["market"]["price_median"] * 1.09))
    elif fault == "weak_main_photo":
        active = sorted((p for p in listing["photos"] if p["is_active"]), key=lambda p: p["position"])
        if not active:
            return None
        active[0]["blur"] = "high"
    elif fault == "slow_recon":
        shift = timedelta(days=12)
        tl = {**tl, "recon_end": tl["recon_end"] + shift, "photographed_on": tl["photographed_on"] + shift,
              "listed_on": tl["listed_on"] + shift}
        random_faults.add("slow_recon")
        age = REPAIR_CHECK_AGE
    elif fault == "slow_lead_response":
        random_faults.add("slow_lead_response")

    faults = cf.listing_faults(listing, car["features"], peers["market"], th) | random_faults
    if v.get("high_supply"):
        faults.add("market_oversupply")
    if fault not in faults:
        return None                     # the plant did not take (e.g. a car with few comparables)
    if faults - {fault} - ({"market_oversupply"} if v.get("high_supply") else set()):
        return None                     # exactly one fault: skip plants that switch on a second one
    vehicle = {"year": car["year"], "make": car["make"], "body": car["body"], "price": listing["price"],
               "mileage": car["mileage"], "demand_index": v["demand_index"], "supply_rel": v["supply_rel"]}
    as_of = acquired + timedelta(days=age)
    sim = K.simulate_car(vehicle, faults, acquired, as_of, params, car_seed(params["seed"], sid, 2),
                         allow_sale=False, timeline=tl)
    funnel = K.totals(sim["daily"]) if sim["timeline"]["listed_on"] is not None else None
    car_in = {**car, "photos": listing["photos"], "description": listing["description"], "price": listing["price"]}
    return {"car": car_in, "raw_timeline": sim["timeline"], "funnel": funnel, "as_of": as_of, "peers": peers}


def planted_test(con, data: BuildData, test, heroes: set[str], params: dict) -> dict:
    faults = C.read_df(con, "SELECT stock_id, SUM(is_active) AS n FROM sim_faults GROUP BY stock_id")
    clean = set(faults.loc[faults["n"] == 0, "stock_id"])
    pool = [s for s in test["stock_id"] if s in clean and s not in heroes
            and (data.peers.get(s) or {}).get("level") is not None and not np.isnan(data.peers[s]["level"])]
    source = "test split"
    if len(pool) < N_PLANTED:   # not enough fault-free test cars: top up from the rest (reported)
        extra = sorted(s for s in clean - set(pool) - heroes
                       if (data.peers.get(s) or {}).get("level") is not None and not np.isnan(data.peers[s]["level"]))
        pool += extra
        source = "test split, topped up with older fault-free cars"
    rng = np.random.default_rng(params["seed"])
    order = list(rng.permutation(pool))
    kinds = list(FAULT_PLANS)
    rows, skipped = [], Counter()
    i = 0
    for sid in order:
        if len(rows) >= N_PLANTED:
            break
        fault = kinds[i % len(kinds)]
        planted = plant(data, sid, fault, params)
        if planted is None:
            skipped[fault] += 1
            continue
        i += 1
        d = data.diagnose(sid, planted["as_of"], car=planted["car"], raw_timeline=planted["raw_timeline"],
                          funnel=planted["funnel"], peers=planted["peers"])
        truth = FAULT_PLANS[fault]["step"]
        pred = d["verdict"]["main_step"]
        named = pred == truth or any(s["step"] == truth for s in d["verdict"]["secondary"])
        ev_key, ev_ok = EVIDENCE_FOR.get(fault, (None, None))
        rows.append({"stock_id": sid, "fault": fault, "truth": truth, "pred": pred, "named": named,
                     "label": d["verdict"]["label"], "confidence": d["confidence"]["label"],
                     "evidence_match": (d["evidence"][ev_key]["status"] in ev_ok) if ev_key else None})
    n = len(rows)
    correct = sum(r["pred"] == r["truth"] for r in rows)
    labels = [1, 2, 3, 4, 5, None]
    matrix = {f"step_{t}": {("none" if p is None else f"step_{p}"): sum(1 for r in rows if r["truth"] == t and r["pred"] == p)
                            for p in labels} for t in sorted({r["truth"] for r in rows})}
    per_fault = {}
    for f, plan in FAULT_PLANS.items():
        fr = [r for r in rows if r["fault"] == f]
        per_fault[f] = {"step": plan["step"], "action": plan["action"], "n": len(fr),
                        "accuracy": round(sum(r["pred"] == r["truth"] for r in fr) / len(fr), 3) if fr else None,
                        "named_in_verdict": round(sum(r["named"] for r in fr) / len(fr), 3) if fr else None,
                        "skipped_not_plantable": skipped[f]}
    ev_rows = [r for r in rows if r["evidence_match"] is not None]
    by_conf = {}
    for lab in ("High", "Medium", "Low"):
        cr = [r for r in rows if r["confidence"] == lab]
        by_conf[lab] = {"n": len(cr), "accuracy": round(sum(r["pred"] == r["truth"] for r in cr) / len(cr), 3) if cr else None}
    named_n = sum(r["pred"] is not None for r in rows)
    out = {
        "definition": "Fault-free cars; exactly one fault planted (PRD 12 list), the car re-simulated with its own "
                      "random seed and diagnosed unsold at 45 days of age (the repair delay at 14 days, while the car "
                      "is still in preparation, because a delay that is over is reported as secondary by design).",
        "car_source": source, "n": n, "accuracy": round(correct / n, 3) if n else None,
        "named_in_verdict": round(sum(r["named"] for r in rows) / n, 3) if n else None,
        "no_verdict_share": round(sum(r["pred"] is None for r in rows) / n, 3) if n else None,
        # when LotLens does name a main step, how often is it the planted one?
        "precision_when_named": round(correct / named_n, 3) if named_n else None,
        "named_n": named_n,
        "note": ("By the PRD's own numbers a planted 'features not listed' fault cuts leads by 20% (multiplier 0.8), "
                 "while a step fails only below 0.60 of similar cars; it can therefore show as Weak at most, and "
                 "LotLens reports it through the listing-completeness evidence card instead. Thin data on later "
                 "steps (few leads) also makes LotLens answer 'No single broken step' rather than guess."),
        "confusion_matrix": matrix, "per_fault": per_fault, "by_confidence": by_conf,
        "evidence_agreement": {
            "definition": "Photos -> photo quality Weak/Poor; features -> listing completeness Weak/Poor; "
                          "price -> price position Above/Well above.",
            "n": len(ev_rows),
            "rate": round(sum(r["evidence_match"] for r in ev_rows) / len(ev_rows), 3) if ev_rows else None,
            "per_fault": {f: (round(sum(r["evidence_match"] for r in ev_rows if r["fault"] == f) /
                                    max(1, sum(1 for r in ev_rows if r["fault"] == f)), 3)) for f in EVIDENCE_FOR},
        },
    }
    log(f"planted faults: accuracy {out['accuracy']} on {n} cars; evidence agreement {out['evidence_agreement']['rate']}")
    return out


# --- 5. honesty ------------------------------------------------------------------------------------

def honesty_test(con, data: BuildData, heroes: set[str], params: dict) -> dict:
    today = C.today()
    cur = [s for s, v in data.vehicles.items() if v["cohort"] == "current" and s not in heroes]
    live = [s for s in cur if data.raw_timeline(s)["listed_on"] is not None and data.raw_timeline(s)["sold_on"] is None
            and (today - data.raw_timeline(s)["listed_on"]).days >= 7]
    rng = np.random.default_rng(params["seed"] + 1)
    chosen = list(rng.choice(live, size=min(N_HONESTY, len(live)), replace=False))
    no_peers = {"funnel": None, "market": {"level": None, "n": 0, "price_median": None, "photo_median": None,
                                           "supply_n": 0, "high_supply": 0},
                "words": {"level": None, "n": 0, "median": None}}
    variants = {"funnel_deleted": {"funnel": None}, "peers_deleted": {"peers": no_peers},
                "both_deleted": {"funnel": None, "peers": no_peers}}
    results = {}
    invented = []
    for name, kw in variants.items():
        passed = 0
        for sid in chosen:
            d = data.diagnose(sid, today, **kw)
            ok = d["verdict"]["main_step"] is None and d["verdict"]["label"] == "Not enough evidence"
            if "peers" in kw:
                ok = ok and all(d["evidence"][k]["status"] == "insufficient"
                                for k in ("listing_completeness", "photo_quality", "price_position", "timing"))
            passed += ok
            if not ok:
                invented.append({"stock_id": sid, "variant": name, "main_step": d["verdict"]["main_step"]})
        results[name] = {"n": len(chosen), "passed": passed, "rate": round(passed / len(chosen), 3)}
    total = sum(r["passed"] for r in results.values())
    out = {"definition": "Live cars with their funnel data, peer data or both deleted must answer "
                         "\"Not enough evidence\" and name no cause (and, without peers, every evidence card "
                         "must say Not enough evidence).",
           "n_cars": len(chosen), "variants": results, "rate": round(total / (3 * len(chosen)), 3),
           "failures": invented[:20]}
    log(f"honesty: {out['rate']} pass rate over {3 * len(chosen)} checks")
    return out


# --- 6 + 7. API scan and grounding ---------------------------------------------------------------------

def api_checks(params: dict) -> tuple[dict, dict]:
    """Run the real API on a scratch copy of the app DB; scan responses and drafts."""
    tmp = Path(tempfile.mkdtemp(prefix="lotlens_eval_"))
    os.environ["LOTLENS_RUNTIME_DB"] = str(tmp / "runtime.db")
    from fastapi.testclient import TestClient

    from app import config, db
    from app.main import app
    from app.services import engine, fixes, llm

    config.RUNTIME_DB = tmp / "runtime.db"
    scanned, violations, drafts = 0, [], []
    with TestClient(app) as client:
        def scan(path: str, method: str = "get", **kw):
            nonlocal scanned
            r = getattr(client, method)(path, **kw)
            scanned += 1
            for m in PRICE_ADVICE.finditer(r.text):
                violations.append({"where": path, "text": m.group(0)})
            return r

        for path in ("/api/health", "/api/summary", "/api/lot", "/api/cars?status=all&limit=2000", "/api/evaluation"):
            scan(path)
        con = db.connect(config.RUNTIME_DB)
        ids = [r[0] for r in con.execute("SELECT stock_id FROM vehicles ORDER BY stock_id")]
        heroes = [r[0] for r in con.execute("SELECT stock_id FROM vehicles WHERE is_hero = 1")]
        rng = np.random.default_rng(params["seed"] + 2)
        sample = sorted(set(heroes) | set(rng.choice(ids, size=min(150, len(ids)), replace=False)))
        questions = ["Why is this car aging?", "What should the photo team do first?", "What price should we ask?",
                     "Should we discount it?", "How much should we lower the price?", "Is the price the problem?"]
        for sid in sample:
            card = scan(f"/api/cars/{sid}").json()
            drafts += [f["draft_text"] for f in card.get("fixes", [])]
            scan(f"/api/cars/{sid}/peers/prices")
            if sid in heroes:
                for q in questions:
                    scan(f"/api/cars/{sid}/ask", "post", json={"question": q})
        for text in drafts:
            for m in PRICE_ADVICE.finditer(text):
                violations.append({"where": "draft", "text": m.group(0)})
            if llm.price_problems(text) and "$" in text and "holding cost" not in text:
                violations.append({"where": "draft", "text": "dollar figure"})

        # grounding: 50 description drafts, every named feature must be allowed
        with_feats = [s for s in ids if len(json.loads(con.execute("SELECT features_json FROM vehicles WHERE stock_id = ?",
                                                                   (s,)).fetchone()[0] or "[]")) >= 3]
        g_ids = list(rng.choice(with_feats, size=min(N_GROUNDING, len(with_feats)), replace=False))
        passed, raw_rejected, sources = 0, 0, Counter()
        for sid in g_ids:
            diag, inp = engine.diagnosis(con, sid)
            d = fixes.description_fix(con, inp["car"], diag)
            identity = [str(inp["car"].get(k) or "") for k in ("year", "make", "model", "trim")]
            problems = llm.check_draft(d["draft_text"], inp["car"]["features"], identity)
            passed += not problems
            raw_rejected += d["details"].get("rejected_draft") is not None
            sources[d["source"]] += 1
        con.close()
    shutil.rmtree(tmp, ignore_errors=True)
    no_price = {"definition": "Every API response (cards, lists, peer prices, chat answers including price questions) "
                              "and every drafted fix scanned for price recommendations.",
                "responses_scanned": scanned, "drafts_scanned": len(drafts), "violations": len(violations),
                "examples": violations[:10]}
    grounding = {"definition": "Description drafts for 50 cars; every feature a draft names must be in the car's allowed "
                               "features (options + VIN decode); no price or financing language.",
                 "n": len(g_ids), "passed_post_check": passed, "rate": round(passed / len(g_ids), 3) if g_ids else None,
                 "raw_llm_drafts_rejected": raw_rejected, "draft_sources": dict(sources),
                 "note": ("No Gemini key was set when this ran, so every draft is the PRD fallback template."
                          if not llm.available() else "Gemini drafts, cached; rejected drafts fell back to the template.")}
    log(f"no-price scan: {len(violations)} violations in {scanned} responses + {len(drafts)} drafts; "
        f"grounding {grounding['rate']}")
    return no_price, grounding


# --- provenance + report -----------------------------------------------------------------------------

def provenance(con) -> dict:
    build = C.get_meta(con, "build")
    sim = C.get_meta(con, "simulation")
    v = C.read_df(con, "SELECT cohort, vin_decoded, sim_description, sim_photo_count FROM vehicles")
    listings = "cars.com listings" if build["source"] == "open" else "Kaggle CarGurus listings"
    sim_desc = float(v["sim_description"].mean())
    simulated = ["Purchase, repair, photo, listing and sale dates", "Daily search views, listing views, leads and test drives",
                 "Photo angles, blur and lighting"]
    if sim_desc > 0:
        simulated.append("Description text (written by the simulator from each car's real features)"
                         + ("" if sim_desc > 0.995 else f" for the {sim_desc:.0%} of cars without one"))
    simulated += ["#4521, the deck car: mileage, asking price, description and photo set are the team's demo listing",
                  "Ground-truth fault flags"]
    return {
        "source": build["source"], "region": build["region"]["name"], "regional_pool": build["regional_pool"],
        "market_listings": build["market_listings"], "description_reference": build["description_reference"],
        "cars": {"current": int((v["cohort"] == "current").sum()), "history": int((v["cohort"] == "history").sum())},
        "vin_decoded_share": round(float(v["vin_decoded"].mean()), 3),
        "simulated_description_share": round(float(v["sim_description"].mean()), 3),
        "simulated_photo_count_share": round(float(v["sim_photo_count"].mean()), 3),
        "real": [f"VIN, year, make, model, trim, body, mileage, asking price, colour, drivetrain ({listings})",
                 f"Photo counts ({listings})", "Market comparables for price and photo count",
                 "Description lengths and feature-mention rates (real CarGurus descriptions, Rebrowser sample)",
                 "VIN decodes (NHTSA vPIC)"],
        "simulated": simulated,
        "simulation": sim,
    }


def report_md(r: dict) -> str:
    m = r["models"]
    lines = ["# LotLens evaluation report", "",
             f"Generated by `ml/evaluate.py` on {r['generated_at']} from `docs/evaluation_results.json`. "
             "Every number below is copied from that file; nothing is typed by hand. Simulated data: see section 0.", "",
             "## 0. Data", "",
             f"- Source: {r['provenance']['source']} build, region {r['provenance']['region']}: "
             f"{r['provenance']['regional_pool']:,} regional used listings, {r['provenance']['market_listings']:,} market comparables.",
             f"- Demo Motors: {r['provenance']['cars']['current']:,} current cars and {r['provenance']['cars']['history']:,} history cars.",
             f"- VIN decoded (NHTSA vPIC): {pct(r['provenance']['vin_decoded_share'])}% of cars.",
             f"- Simulator: fault-free median days to sell (Kaplan-Meier) "
             f"{r['provenance']['simulation']['fault_free_median_dts_km']:.0f} days; "
             f"{pct(r['provenance']['simulation']['current_unsold_share'])}% of current cars unsold.", "",
             "## 1. Expected-days model vs baselines", "",
             f"Split: {m['split']['rule']}, cutoff {m['split']['cutoff']}; train {m['split']['train_n']:,} cars, "
             f"test {m['split']['test_n']:,} ({m['split']['test_sold_n']:,} sold, {m['split']['test_censored_n']:,} censored).", "",
             "| Model | C-index | MAE (days, sold test cars) |", "| --- | --- | --- |"]
    for row in m["models"]:
        lines.append(f"| {row['label']} | {row['c_index']:.3f} | {row['mae_days_sold']} |")
    lines += ["", "Calibration (survival model, test split): predicted vs Kaplan-Meier actual median by predicted-days decile.", "",
              "| Decile | Cars | Predicted median | Actual median (KM) |", "| --- | --- | --- | --- |"]
    for c in m["calibration"]:
        actual = "not reached" if c["actual_median_km"] is None else f"{c['actual_median_km']:.0f}"
        lines.append(f"| {c['decile']} | {c['n']} | {c['predicted_median']:.0f} | {actual} |")
    e = r["early_catch"]
    lines += ["", "## 2. Early catch by day 15", "", e["definition"], "",
              "| Method | Caught by day 15 |", "| --- | --- |"]
    for key in ("lotlens", "survival_late_flag_only", "linear_regression_late_flag", "flat_45_day_rule"):
        lines.append(f"| {e[key]['label']} | {pct(e[key]['rate'])}% |")
    lines += ["", f"Cars: {e['n_cars']}. False alarms (sold on time but flagged by day 15): "
                  f"{pct(e['false_alarms']['rate'])}% of {e['false_alarms']['n_cars']} cars.", ""]
    p = r["planted_faults"]
    lines += ["## 3. Planted-fault test", "", p["definition"], "",
              f"- Cars: {p['n']} ({p['car_source']})", f"- Correct main step: **{pct(p['accuracy'])}%** (target 80%)",
              f"- Planted step named anywhere in the verdict (main or secondary): {pct(p['named_in_verdict'])}%",
              f"- No single step named: {pct(p['no_verdict_share'])}%",
              f"- When a main step is named ({p['named_n']} cars), it is the planted step: **{pct(p['precision_when_named'])}%**",
              "", p["note"], "",
              "| Planted fault | Action | Step | Cars | Correct main step | Named in verdict |", "| --- | --- | --- | --- | --- | --- |"]
    for f, x in p["per_fault"].items():
        lines.append(f"| {f} | {x['action']} | {x['step']} | {x['n']} | {pct(x['accuracy'])}% | {pct(x['named_in_verdict'])}% |")
    lines += ["", "Confusion matrix (rows: planted step; columns: predicted main step):", "",
              "| Planted \\ Predicted | Step 1 | Step 2 | Step 3 | Step 4 | Step 5 | None |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for t, row in p["confusion_matrix"].items():
        cells = [str(row.get(k, 0)) for k in ("step_1", "step_2", "step_3", "step_4", "step_5", "none")]
        lines.append(f"| {t.replace('_', ' ').title()} ({STEP_QUESTIONS[int(t[-1])]}) | " + " | ".join(cells) + " |")
    lines += ["", "Accuracy by confidence label: " + ", ".join(
        f"{k} {pct(v['accuracy'])}% (n={v['n']})" for k, v in p["by_confidence"].items() if v["n"]) + ".", ""]
    ea = p["evidence_agreement"]
    lines += ["## 4. Evidence agreement", "", ea["definition"], "",
              f"- Matching evidence card: **{pct(ea['rate'])}%** of {ea['n']} cars (target 85%)",
              "- By fault: " + ", ".join(f"{k} {pct(v)}%" for k, v in ea["per_fault"].items()), ""]
    h = r["honesty"]
    lines += ["## 5. Honesty test", "", h["definition"], "",
              f"- Pass rate: **{pct(h['rate'])}%** over {h['n_cars']} cars x 3 variants (target 100%)"]
    for k, v in h["variants"].items():
        lines.append(f"- {k.replace('_', ' ')}: {v['passed']}/{v['n']}")
    n = r["no_price"]
    g = r["grounding"]
    lines += ["", "## 6. No-price guarantee", "", n["definition"], "",
              f"- Responses scanned: {n['responses_scanned']}; drafts scanned: {n['drafts_scanned']}",
              f"- Violations: **{n['violations']}** (target 0)", "",
              "## 7. Grounding test", "", g["definition"], "",
              f"- Drafts passing the post-check: **{g['passed_post_check']}/{g['n']}** ({pct(g['rate'])}%)",
              f"- Raw LLM drafts rejected and replaced by the template: {g['raw_llm_drafts_rejected']}",
              f"- Draft sources: {g['draft_sources']}", f"- {g['note']}", "",
              "## Limitations", "",
              "- Shopper behaviour, dates and outcomes are simulated with known causes, so these tests show the "
              "diagnoser recovers causes the simulator planted; real dealer data would be noisier.",
              "- Funnel peer medians are computed from the whole simulated population, including cars bought after a "
              "test car (a small look-ahead that only affects peer medians).",
              "- Hero cars are excluded from every test because some of their values are pinned for the demo.", ""]
    return "\n".join(lines)


README_START, README_END = "<!-- results:start -->", "<!-- results:end -->"


def readme_results(r: dict) -> str:
    """The README's results table, generated from the same JSON (so README, report and app agree)."""
    m, e, p, h = r["models"], r["early_catch"], r["planted_faults"], r["honesty"]
    split = m["split"]
    model_rows = [f"| {x['label']} | {x['c_index']:.3f} | {x['mae_days_sold']:.1f} |" for x in m["models"]]
    rows = [
        f"| Late cars flagged by day 15: LotLens | {pct(e['lotlens']['rate'])}% of {e['n_cars']} | clearly above the 45-day rule |",
        f"| Late cars flagged by day 15: flat 45-day rule | {pct(e['flat_45_day_rule']['rate'])}% | - |",
        f"| False alarms by day 15 (cars that sold on time) | {pct(e['false_alarms']['rate'])}% of {e['false_alarms']['n_cars']} | - |",
        f"| Planted faults: correct main step | {pct(p['accuracy'])}% of {p['n']} | 80% |",
        f"| Planted faults: right step when a step is named | {pct(p['precision_when_named'])}% of {p['named_n']} | - |",
        f"| Evidence agreement (right evidence card turns Weak/Poor) | {pct(p['evidence_agreement']['rate'])}% of "
        f"{p['evidence_agreement']['n']} | 85% |",
        f"| Honesty test (\"Not enough evidence\" when data is deleted) | {pct(h['rate'])}% of {3 * h['n_cars']} checks | 100% |",
        f"| No-price guarantee | {r['no_price']['violations']} violations in {r['no_price']['responses_scanned']} responses + "
        f"{r['no_price']['drafts_scanned']} drafts | 0 |",
        f"| Grounding: drafts naming only real features | {pct(r['grounding']['rate'])}% of {r['grounding']['n']} | 100% |",
    ]

    # plain-English reading of the same numbers, so the README never claims more than the run shows
    surv = next(x for x in m["models"] if x["name"] == "survival_weibull_aft")
    others = [x for x in m["models"] if x["name"] != "survival_weibull_aft"]
    runner = max(others, key=lambda x: x["c_index"])
    best_mae = min(m["models"], key=lambda x: x["mae_days_sold"])
    if surv["c_index"] > runner["c_index"]:
        notes = [f"- The survival model ranks cars best (C-index {surv['c_index']:.3f} vs {runner['c_index']:.3f} for "
                 f"{runner['label']}), a narrow lead."]
    else:
        notes = [f"- The survival model does not have the highest C-index in this run ({surv['c_index']:.3f} vs "
                 f"{runner['c_index']:.3f} for {runner['label']})."]
    if best_mae["name"] != surv["name"]:
        notes.append(f"- Its day estimates are less precise on sold cars (MAE {surv['mae_days_sold']:.1f} vs "
                     f"{best_mae['mae_days_sold']:.1f} days for {best_mae['label']}): it also learns from unsold cars, "
                     "which pushes estimates up, while MAE can only be measured on cars that sold.")
    if p["accuracy"] < 0.8:
        cm = p["confusion_matrix"]
        misses = sum(v for planted, row in cm.items() for pred, v in row.items() if pred != planted)
        abstained = sum(row.get("none", 0) for row in cm.values())
        notes.append(f"- Planted faults miss the 80% target. When LotLens names a step it is right "
                     f"{pct(p['precision_when_named'])}% of the time; {abstained} of the {misses} misses are abstentions "
                     f"(no step named) rather than a wrong step. {p['note']}")
    notes.append(f"- {r['grounding']['note']}" if r["grounding"].get("note") else "")
    return "\n".join([
        README_START,
        f"_Generated by `ml/evaluate.py` on {r['generated_at']}. Lot dates and shopper data are simulated._", "",
        f"**Expected days to sell** (trained on the older 80% of cars by purchase date, tested on the newest "
        f"{split['test_n']:,} cars: {split['test_sold_n']} sold, {split['test_censored_n']} still unsold). "
        "Target: the survival model has the highest C-index.", "",
        "| Model | C-index | MAE, sold test cars (days) |", "| --- | --- | --- |", *model_rows, "",
        "| Test | Result | Target |", "| --- | --- | --- |", *rows, "",
        *[n for n in notes if n],
        README_END])


def update_readme(r: dict) -> None:
    path = C.ROOT / "README.md"
    if not path.exists():
        return
    text = path.read_text(encoding="utf-8")
    if README_START in text and README_END in text:
        head, rest = text.split(README_START, 1)
        tail = rest.split(README_END, 1)[1]
        path.write_text(head + readme_results(r) + tail, encoding="utf-8")


def main() -> None:
    t0 = time.time()
    params = C.sim_params()
    con = C.connect()
    heroes = {str(h["stock_id"]) for h in C.hero_overrides()["heroes"]}
    test = C.read_df(con, "SELECT * FROM test_predictions")
    test["stock_id"] = test["stock_id"].astype(str)
    log("loading build data")
    data = BuildData(con)
    results = {
        "generated_at": time.strftime("%Y-%m-%d %H:%M"),
        "provenance": provenance(con),
        "models": model_comparison(),
        "early_catch": early_catch(con, data, test, heroes),
        "planted_faults": planted_test(con, data, test, heroes, params),
        "honesty": honesty_test(con, data, heroes, params),
    }
    C.DOCS.mkdir(exist_ok=True)
    out = C.DOCS / "evaluation_results.json"
    # write this run's results first, so the no-price scan of /api/evaluation checks what is published
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    results["no_price"], results["grounding"] = api_checks(params)
    out.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    (C.DOCS / "evaluation_report.md").write_text(report_md(results), encoding="utf-8")
    update_readme(results)
    log(f"wrote docs/evaluation_results.json and docs/evaluation_report.md in {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
