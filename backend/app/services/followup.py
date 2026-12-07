"""Simulated 7-day follow-up after a fix is approved (Stretch S2, PRD 7.7).

"Before" continues the car as it is for 7 more days; "after" runs the same 7 days with the
fault the fix targets switched off. Both start from the car's own observed rates and use
the same random numbers, so the gap is the effect of the fix alone. Every number here is
simulated and the UI badges it "Simulated follow-up".
"""
from __future__ import annotations

import zlib

import numpy as np

from ..core import counterfactual as cf
from ..core import simkernel as K

DAYS = 7
FIX_FAULTS = {
    "description_rewrite": {"thin_description", "features_not_listed"},
    "photo_checklist": {"few_photos", "weak_main_photo"},
    "lead_followup": {"slow_lead_response"},
    "repair_alert": set(),
}


def _seed(stock_id: str, kind: str) -> int:
    return zlib.crc32(f"followup:{stock_id}:{kind}".encode())


def _observed_rates(funnel: dict | None, live_days: int, peer: dict) -> dict:
    """The car's own daily rates (a zero count borrows half an event at the peer rate)."""
    f = funnel or {"srp": 0, "vdp": 0, "leads": 0, "test_drives": 0}
    srp_day = f["srp"] / live_days if live_days > 0 else (peer.get("srp_per_day") or 0.0)
    return {"srp": srp_day,
            "ctr": cf._rate(f["vdp"], f["srp"], peer.get("ctr")),
            "lead": cf._rate(f["leads"], f["vdp"], peer.get("lead_rate")),
            "td": cf._rate(f["test_drives"], f["leads"], peer.get("td_rate"))}


def _run(rates: dict, seed: int, params: dict) -> dict:
    daily, _ = K.simulate_funnel(np.random.default_rng(seed), rates, DAYS,
                                 params["funnel"]["sale_per_test_drive"], allow_sale=False)
    return K.totals(daily)


def simulate(inp: dict, diag: dict, kind: str, params: dict) -> dict:
    peer = inp["peers"]["funnel"] or {}
    sid = str(diag["stock_id"])
    seed = _seed(sid, kind)
    live = diag["timeline"]["listed_on"] is not None
    base = {"days": DAYS, "label": "Simulated follow-up", "fix_type": kind}

    if not live:
        if kind != "repair_alert" or not peer.get("srp_per_day"):
            return {**base, "available": False, "note": "The car is not live yet, so there is no funnel to follow."}
        peer_rates = {"srp": peer["srp_per_day"], "ctr": peer.get("ctr") or 0.0,
                      "lead": peer.get("lead_rate") or 0.0, "td": peer.get("td_rate") or 0.0}
        zero = {"srp": 0, "vdp": 0, "leads": 0, "test_drives": 0}
        return {**base, "available": True, "before": zero, "after": _run(peer_rates, seed, params),
                "faults_switched_off": ["slow_recon"],
                "note": "Before: still in preparation for 7 more days. After: live now, at the rates of similar cars."}

    rates = _observed_rates(inp["funnel"], diag["timeline"]["live_days"], peer)
    targeted = FIX_FAULTS.get(kind, set())
    on = cf.listing_faults(inp["listing"], inp["car"]["features"], inp["peers"]["market"], params["thresholds"])
    if kind == "lead_followup":
        on.add("slow_lead_response")
    off = on - targeted
    if on == off:
        before = _run(rates, seed, params)
        note = ("The repair delay is already behind this car; the alert helps the next car go live sooner."
                if kind == "repair_alert" else "This fix targets no fault the listing still shows.")
        return {**base, "available": True, "before": before, "after": before, "faults_switched_off": [], "note": note}
    m_on, m_off = K.fault_multipliers(on, params), K.fault_multipliers(off, params)
    after_rates = {s: rates[s] * m_off[s] / m_on[s] for s in K.STAGES}
    return {**base, "available": True, "before": _run(rates, seed, params), "after": _run(after_rates, seed, params),
            "faults_switched_off": sorted(on - off),
            "note": "Same car, same 7 days, with the targeted problem fixed."}
