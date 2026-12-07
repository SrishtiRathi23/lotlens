"""History simulator kernel (PRD section 6).

Public datasets do not contain repair dates, shopper views, leads, test drives or sale
outcomes, so LotLens simulates them with known ground-truth causes. This module simulates
one car; ml/simulate.py runs it for every car, the evaluation suite reuses it to plant
faults, and the API reuses it for the simulated 7-day follow-up. Everything it produces is
simulated and is labelled as such in the UI.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[3]
SIM_PARAMS_YAML = ROOT / "ml" / "config" / "sim_params.yaml"
STAGES = ("srp", "ctr", "lead", "td")


def load_params(path: Path = SIM_PARAMS_YAML) -> dict:
    with open(path, encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def fault_multipliers(faults, params: dict) -> dict:
    """Product of the PRD multipliers for every active fault, per funnel stage."""
    mult = {s: 1.0 for s in STAGES}
    for fault in faults:
        for stage, factor in params["fault_effects"].get(fault, {}).items():
            mult[stage] *= factor
    return mult


def base_rates(vehicle: dict, params: dict) -> dict:
    """Daily funnel rates for a fault-free version of this car.

    They depend only on vehicle and market facts (age, mileage, price level, body, make,
    regional demand and supply), the same facts the expected-days model is allowed to use.
    """
    f = params["funnel"]
    e = f["effects"]
    today_year = int(params["today"][:4])
    age = max(0, today_year - int(vehicle["year"]))
    demand = max(float(vehicle.get("demand_index") or 1.0), 0.05)
    supply_rel = max(float(vehicle.get("supply_rel") or 1.0), 0.05)
    log_srp = (math.log(f["srp_per_day"])
               + e["demand_elasticity"] * math.log(demand)
               + e["supply_elasticity"] * math.log(supply_rel)
               + e["age_per_year"] * (age - 5)
               + e["body"].get(vehicle.get("body") or "Other", e["body"]["Other"])
               + e["make"].get(vehicle.get("make"), 0.0))
    price = max(float(vehicle.get("price") or 25000), 1000.0)
    mileage = float(vehicle.get("mileage") or 50000)
    lead = f["lead_rate"] * math.exp(e["price_elasticity_lead"] * math.log(price / 25000)
                                     + e["mileage_per_10k_lead"] * (mileage / 10000 - 5))
    return {"srp": math.exp(log_srp), "ctr": f["ctr"], "lead": lead, "td": f["test_drive_rate"]}


def car_noise(rng: np.random.Generator, params: dict) -> dict:
    """Fixed per-car variation (log-normal), so two identical cars do not perform identically."""
    sd = params["funnel"]["car_noise_sd"]
    return {"srp": float(np.exp(rng.normal(0, sd["srp"]))),
            "ctr": float(np.exp(rng.normal(0, sd["ctr"]))),
            "lead": float(np.exp(rng.normal(0, sd["lead"]))),
            "td": 1.0}


def draw_timeline(rng: np.random.Generator, faults, acquired_on: date, params: dict) -> dict:
    """Purchase -> repair -> photos -> live listing."""
    t = params["timing"]
    lo, hi = t["slow_repair_days"] if "slow_recon" in faults else t["repair_days"]
    repair = int(rng.integers(lo, hi + 1))
    lo, hi = t["slow_photo_days"] if "slow_photos" in faults else t["photo_days"]
    photo = int(rng.integers(lo, hi + 1))
    recon_end = acquired_on + timedelta(days=repair)
    photographed = recon_end + timedelta(days=photo)
    return {"acquired_on": acquired_on, "recon_start": acquired_on, "recon_end": recon_end,
            "photographed_on": photographed, "listed_on": photographed}


def combine_rates(base: dict, noise: dict, mult: dict) -> dict:
    return {s: base[s] * noise[s] * mult[s] for s in STAGES}


def simulate_funnel(rng: np.random.Generator, rates: dict, n_days: int, sale_p: float,
                    allow_sale: bool = True) -> tuple[dict, int | None]:
    """Daily search views, listing views, leads and test drives, then a possible sale.

    A sale happens on a day with probability 1 - (1 - sale_p) ** test_drives, i.e. about
    leads x close rate as the PRD describes.
    """
    n_days = max(0, int(n_days))
    srp = rng.poisson(rates["srp"], n_days)
    vdp = rng.binomial(srp, min(rates["ctr"], 1.0))
    leads = rng.binomial(vdp, min(rates["lead"], 1.0))
    tds = rng.binomial(leads, min(rates["td"], 1.0))
    u = rng.random(n_days)
    sale_idx = None
    if allow_sale and n_days:
        hits = np.nonzero(u < 1.0 - (1.0 - sale_p) ** tds)[0]
        if hits.size:
            sale_idx = int(hits[0])
    keep = n_days if sale_idx is None else sale_idx + 1
    daily = {"srp_views": srp[:keep], "vdp_views": vdp[:keep], "leads": leads[:keep], "test_drives": tds[:keep]}
    return daily, sale_idx


def simulate_car(vehicle: dict, faults, acquired_on: date, end_on: date, params: dict, seed,
                 allow_sale: bool = True, timeline: dict | None = None) -> dict:
    """Simulate one car from purchase until it sells or until end_on (exclusive).

    Returns the event dates, the daily funnel arrays (one entry per live day, starting on the
    listing date) and the rates used. Dates after end_on are not known yet and come back as None.
    """
    rng = np.random.default_rng(seed)
    noise = car_noise(rng, params)
    drawn = draw_timeline(rng, faults, acquired_on, params)
    tl = dict(timeline or drawn)
    rates = combine_rates(base_rates(vehicle, params), noise, fault_multipliers(faults, params))
    listed = tl["listed_on"]
    n_days = max(0, (end_on - listed).days) if listed is not None else 0
    daily, sale_idx = simulate_funnel(rng, rates, n_days, params["funnel"]["sale_per_test_drive"], allow_sale)
    sold_on = listed + timedelta(days=sale_idx + 1) if sale_idx is not None else None
    for key in ("recon_end", "photographed_on", "listed_on"):
        if tl.get(key) is not None and tl[key] >= end_on:
            tl[key] = None          # in the future on end_on: not known yet
    tl["sold_on"] = sold_on
    return {"timeline": tl, "daily": daily, "rates": rates, "noise": noise}


def totals(daily: dict, upto: int | None = None) -> dict:
    """Funnel totals over the first `upto` live days (all days when None)."""
    sl = slice(0, upto)
    return {"srp": int(np.sum(daily["srp_views"][sl])), "vdp": int(np.sum(daily["vdp_views"][sl])),
            "leads": int(np.sum(daily["leads"][sl])), "test_drives": int(np.sum(daily["test_drives"][sl]))}
