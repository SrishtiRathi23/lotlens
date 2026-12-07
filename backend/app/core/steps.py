"""The five buyer-journey steps (PRD 7.3).

Each step compares the car with the median of its peer group, using only the days the car
was live. Values are shown as totals; the peer value is what similar cars would have
produced with the same exposure (for example peer leads = peer lead rate x this car's
listing views), so the two numbers are directly comparable.
"""
from __future__ import annotations

from datetime import date

from scipy.stats import binomtest, poisson

from .constants import (
    FAIL_RATIO, FAILING, INSUFFICIENT, MIN_LEADS, MIN_LIVE_DAYS, MIN_PEER_SRP, MIN_SRP,
    MIN_VDP, NOT_REACHED, OK, P_VALUE, SLOW_FACTOR, STEP_QUESTIONS, WEAK, WEAK_RATIO,
)


def _step(n: int, status: str, **extra) -> dict:
    return {"n": n, "question": STEP_QUESTIONS[n], "status": status, **extra}


def ratio_status(ratio: float, p_value: float) -> str:
    """Failing needs both a large gap and statistical support; a gap without support is weak."""
    if ratio < FAIL_RATIO and p_value < P_VALUE:
        return FAILING
    if ratio < WEAK_RATIO:
        return WEAK
    return OK


def step_live(timeline: dict, peer_funnel: dict | None, as_of: date) -> dict:
    """Step 1, Live?: days from purchase to a live listing vs the peer median."""
    peer_ttl = (peer_funnel or {}).get("ttl")
    acquired = timeline["acquired_on"]
    listed = timeline.get("listed_on")
    is_live = listed is not None and listed <= as_of
    if peer_ttl is None:
        return _step(1, INSUFFICIENT, reason="No peer timing data")
    peer_ttl = float(peer_ttl)
    if not is_live:
        age = (as_of - acquired).days
        status = FAILING if age > SLOW_FACTOR * peer_ttl else OK
        return _step(1, status, value=age, peer=round(peer_ttl), unit="days, not live yet",
                     ratio=round(peer_ttl / max(age, 1), 3), live=False, data_sufficiency=1.0)
    ttl = (listed - acquired).days
    status = WEAK if ttl > SLOW_FACTOR * peer_ttl else OK
    return _step(1, status, value=ttl, peer=round(peer_ttl), unit="days to go live",
                 ratio=round(peer_ttl / max(ttl, 1), 3), live=True, data_sufficiency=1.0)


def step_seen(funnel: dict | None, live_days: int, peer_funnel: dict | None) -> dict:
    """Step 2, Seen?: search views per live day vs peers (one-sided Poisson test)."""
    if not funnel or not peer_funnel or peer_funnel.get("srp_per_day") is None:
        return _step(2, INSUFFICIENT, reason="No funnel or peer data", data_sufficiency=0.0)
    sufficiency = min(1.0, live_days / MIN_LIVE_DAYS)
    if live_days < MIN_LIVE_DAYS or (peer_funnel.get("srp_total") or 0) < MIN_PEER_SRP:
        return _step(2, INSUFFICIENT, value=funnel["srp"], unit="search views",
                     reason=f"Needs {MIN_LIVE_DAYS} live days", data_sufficiency=round(sufficiency, 2))
    expected = peer_funnel["srp_per_day"] * live_days
    value = funnel["srp"]
    ratio = value / expected if expected > 0 else 1.0
    p = float(poisson.cdf(value, expected)) if expected > 0 else 1.0
    return _step(2, ratio_status(ratio, p), value=value, peer=round(expected), unit="search views",
                 ratio=round(ratio, 3), p_value=round(p, 3), data_sufficiency=1.0)


def _binomial_step(n: int, x: int, trials: int, rate: float | None, minimum: int, unit: str,
                   trials_unit: str) -> dict:
    if rate is None:
        return _step(n, INSUFFICIENT, reason="No peer data", data_sufficiency=0.0)
    sufficiency = min(1.0, trials / minimum) if minimum else 1.0
    if trials < minimum:
        return _step(n, INSUFFICIENT, value=x, unit=unit,
                     reason=f"Needs {minimum} {trials_unit}", data_sufficiency=round(sufficiency, 2))
    expected = rate * trials
    ratio = x / expected if expected > 0 else 1.0
    p = float(binomtest(int(x), int(trials), min(max(rate, 1e-9), 1.0), alternative="less").pvalue)
    return _step(n, ratio_status(ratio, p), value=int(x), peer=round(expected), unit=unit,
                 ratio=round(ratio, 3), p_value=round(p, 3), data_sufficiency=1.0)


def step_clicked(funnel: dict | None, peer_funnel: dict | None) -> dict:
    """Step 3, Clicked?: listing views / search views vs peers (binomial test)."""
    if not funnel or not peer_funnel:
        return _step(3, INSUFFICIENT, reason="No funnel or peer data", data_sufficiency=0.0)
    return _binomial_step(3, funnel["vdp"], funnel["srp"], peer_funnel.get("ctr"), MIN_SRP,
                          "listing views", "search views")


def step_reached_out(funnel: dict | None, peer_funnel: dict | None) -> dict:
    """Step 4, Reached out?: leads / listing views vs peers (binomial test)."""
    if not funnel or not peer_funnel:
        return _step(4, INSUFFICIENT, reason="No funnel or peer data", data_sufficiency=0.0)
    return _binomial_step(4, funnel["leads"], funnel["vdp"], peer_funnel.get("lead_rate"), MIN_VDP,
                          "leads", "listing views")


def step_closed(funnel: dict | None, peer_funnel: dict | None) -> dict:
    """Step 5, Closed?: test drives (every sale starts with one) / leads vs peers."""
    if not funnel or not peer_funnel:
        return _step(5, INSUFFICIENT, reason="No funnel or peer data", data_sufficiency=0.0)
    return _binomial_step(5, funnel["test_drives"], funnel["leads"], peer_funnel.get("td_rate"),
                          MIN_LEADS, "test drives", "leads")


def journey(timeline: dict, funnel: dict | None, live_days: int, peer_funnel: dict | None,
            as_of: date) -> list[dict]:
    """All five steps, then mark steps blocked by an earlier failing step as not reached."""
    steps = [step_live(timeline, peer_funnel, as_of)]
    if steps[0].get("live") is False:
        # Nobody can see a car that is not online yet: later steps are blocked.
        steps += [_step(n, NOT_REACHED, reason="Not live yet") for n in (2, 3, 4, 5)]
        return steps
    steps += [
        step_seen(funnel, live_days, peer_funnel),
        step_clicked(funnel, peer_funnel),
        step_reached_out(funnel, peer_funnel),
        step_closed(funnel, peer_funnel),
    ]
    blocked = False
    for s in steps[1:]:
        if blocked and s["status"] == INSUFFICIENT:
            s["status"] = NOT_REACHED
            s["reason"] = "An earlier step is failing"
        if s["status"] == FAILING:
            blocked = True
    return steps
