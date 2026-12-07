"""Re-simulated funnel for an edited listing (live demo, PRD flow C).

When a manager edits a listing (photos, description, price or listing date), LotLens asks:
"how would this car's search views, listing views, leads and test drives have looked with
this listing?" It re-derives the listing faults from the edited listing, then scales the
car's own observed rates by the simulator's effect of the change. Stages the edit does not
touch keep their exact original counts, so a no-op edit changes nothing. The result is
simulated and labelled "Simulated" in the UI.
"""
from __future__ import annotations

from .constants import CHECKLIST_ANGLES
from .features import features_in_text, word_count
from .simkernel import fault_multipliers

# Faults that depend only on the listing itself (and so can change when it is edited).
LISTING_FAULTS = ("few_photos", "weak_main_photo", "thin_description", "features_not_listed", "overpriced")

# A zero count is replaced by half an expected event at the peer rate, so a car with 0 leads
# can still improve when its listing improves.
ZERO_PRIOR_EVENTS = 0.5


def main_photo_is_weak(photos: list[dict]) -> bool:
    active = sorted((p for p in photos if p.get("is_active")), key=lambda p: p.get("position", 0))
    if not active:
        return True
    main = active[0]
    return main.get("angle") != CHECKLIST_ANGLES[0] or main.get("blur") == "high" or main.get("lighting") == "dim"


def listing_faults(listing: dict, features: list[str], market: dict | None, thresholds: dict) -> set[str]:
    """Measured listing faults (PRD 6): the same rules the simulator used when it ran."""
    faults: set[str] = set()
    market = market or {}
    active = sum(1 for p in listing.get("photos", []) if p.get("is_active"))
    if market.get("photo_median") and active < thresholds["few_photos_ratio"] * market["photo_median"]:
        faults.add("few_photos")
    if main_photo_is_weak(listing.get("photos", [])):
        faults.add("weak_main_photo")
    description = listing.get("description") or ""
    if word_count(description) < thresholds["thin_words"]:
        faults.add("thin_description")
    missing = set(features) - features_in_text(description)
    if len(missing) >= thresholds["missing_features"]:
        faults.add("features_not_listed")
    if market.get("price_median") and listing.get("price") and \
            listing["price"] >= market["price_median"] * (1 + thresholds["overpriced_pct"] / 100):
        faults.add("overpriced")
    return faults


def _rate(x: int, n: int, peer_rate: float | None) -> float:
    if n <= 0:
        return peer_rate or 0.0
    if x > 0 or not peer_rate:
        return x / n
    return ZERO_PRIOR_EVENTS / (n + ZERO_PRIOR_EVENTS / peer_rate)


def counterfactual_funnel(funnel: dict, live_days_old: int, live_days_new: int, faults_old: set[str],
                          faults_new: set[str], peer_funnel: dict | None, params: dict) -> dict:
    """Funnel totals the car would have shown with the edited listing."""
    peer = peer_funnel or {}
    m_old = fault_multipliers(faults_old, params)
    m_new = fault_multipliers(faults_new, params)
    ratio = {s: m_new[s] / m_old[s] for s in m_old}
    out = dict(funnel)

    # Search views: per-live-day rate x the new number of live days.
    if live_days_new == live_days_old and ratio["srp"] == 1.0:
        out["srp"] = funnel["srp"]
    else:
        per_day = funnel["srp"] / live_days_old if live_days_old > 0 else (peer.get("srp_per_day") or 0.0)
        out["srp"] = int(round(per_day * ratio["srp"] * max(live_days_new, 0)))

    # Each later stage: keep the exact count if neither its input nor its multiplier changed.
    chain = [("vdp", "srp", "ctr", peer.get("ctr")), ("leads", "vdp", "lead", peer.get("lead_rate")),
             ("test_drives", "leads", "td", peer.get("td_rate"))]
    for stage, upstream, key, peer_rate in chain:
        if out[upstream] == funnel[upstream] and ratio[key] == 1.0:
            out[stage] = funnel[stage]
            continue
        rate = _rate(funnel[stage], funnel[upstream], peer_rate) * ratio[key]
        out[stage] = int(min(out[upstream], round(rate * out[upstream])))
    return out
