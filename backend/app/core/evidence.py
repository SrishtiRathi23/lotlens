"""Evidence checks for the brief's three factors plus timing (PRD 7.4).

Each check returns its value, the peer value it is compared with, a status and a one-line
reason. A check whose comparison data is missing returns status "insufficient" instead of
guessing. Price position is evidence only: no function here produces a price.
"""
from __future__ import annotations

from .constants import CHECKLIST_ANGLES, MIN_PEERS, SLOW_FACTOR
from .features import canonical_features, features_in_text, word_count

PRICE_NOTE = "Evidence only. LotLens does not suggest prices."


def _ordered(features: set[str]) -> list[str]:
    """Order features the way features.yaml lists them (most important first)."""
    order = {name: i for i, name in enumerate(canonical_features())}
    return sorted(features, key=lambda f: (order.get(f, 999), f))


def listing_completeness(description: str | None, features: list[str], peer_words: float | None) -> dict:
    """Word count vs peers and the features the car has that the listing never mentions.

    score = 100 x (0.4 x min(1, words / peer words) + 0.6 x share of features mentioned)
    OK >= 75, Weak 50-74, Poor < 50.
    """
    known = set(features)
    listed = features_in_text(description) & known
    missing = _ordered(known - listed)
    words = word_count(description)
    out = {"words": words, "peer_words": round(peer_words) if peer_words else None,
           "features_total": len(known), "features_listed": _ordered(listed), "missing_features": missing}
    if not peer_words:
        return {**out, "status": "insufficient", "score": None,
                "reason": "Not enough evidence: no comparable descriptions to compare with."}
    length_part = min(1.0, words / peer_words)
    if known:
        score = round(100 * (0.4 * length_part + 0.6 * len(listed) / len(known)))
    else:
        score = round(100 * length_part)
    status = "ok" if score >= 75 else "weak" if score >= 50 else "poor"
    reason = f"{words} words vs {round(peer_words)} for similar cars"
    if missing:
        reason += f"; {len(missing)} feature{'s' if len(missing) != 1 else ''} not mentioned"
    return {**out, "status": status, "score": score, "reason": reason + "."}


def photo_quality(photos: list[dict], peer_count: float | None) -> dict:
    """Photo count vs peers, missing angles from the 8-shot checklist, blurry or dark shots.

    OK: count >= 0.8 x peer median and <= 1 missing key angle.
    Poor: count < 0.5 x peer median or >= 3 missing angles. Weak otherwise.
    """
    active = sorted((p for p in photos if p.get("is_active")), key=lambda p: p.get("position", 0))
    count = len(active)
    covered = {p.get("angle") for p in active}
    missing = [a for a in CHECKLIST_ANGLES if a not in covered]
    blurry = sum(1 for p in active if p.get("blur") == "high")
    dark = sum(1 for p in active if p.get("lighting") == "dim")
    main = active[0] if active else None
    main_ok = bool(main) and main.get("angle") == CHECKLIST_ANGLES[0] \
        and main.get("blur") != "high" and main.get("lighting") != "dim"
    if main is None:
        main_note = "No photos online"
    elif main_ok:
        main_note = "Main photo is a clear front three-quarter shot"
    else:
        problems = []
        if main.get("angle") != CHECKLIST_ANGLES[0]:
            problems.append(f"shows the {main.get('angle')}")
        if main.get("blur") == "high":
            problems.append("is blurry")
        if main.get("lighting") == "dim":
            problems.append("is dark")
        main_note = "Main photo " + " and ".join(problems)
    out = {"count": count, "peer_count": round(peer_count) if peer_count else None,
           "missing_angles": missing, "blurry": blurry, "dark": dark,
           "main_photo_ok": main_ok, "main_photo_note": main_note}
    if not peer_count:
        return {**out, "status": "insufficient",
                "reason": "Not enough evidence: no comparable listings to compare photo counts with."}
    if count >= 0.8 * peer_count and len(missing) <= 1:
        status = "ok"
    elif count < 0.5 * peer_count or len(missing) >= 3:
        status = "poor"
    else:
        status = "weak"
    reason = f"{count} photos vs {round(peer_count)} for similar cars"
    if missing:
        reason += f"; {len(missing)} key angle{'s' if len(missing) != 1 else ''} missing"
    return {**out, "status": status, "reason": reason + "."}


def price_position(price: float | None, market_peer: dict | None) -> dict:
    """Asking price vs the median price of comparables, in %. Never a suggested price.

    In line (within +/-3%), Above market (+3% to +7%), Well above (> +7%), Below market (< -3%).
    """
    peer = market_peer or {}
    n = peer.get("n") or 0
    median = peer.get("price_median")
    supply = {"supply_n": peer.get("supply_n"), "high_supply": bool(peer.get("high_supply"))}
    if not price or not median or n < MIN_PEERS:
        return {"status": "insufficient", "pct_vs_peers": None, "peer_n": n, "note": PRICE_NOTE, **supply,
                "reason": "Not enough evidence: thin peer group."}
    pct = round((price - median) / median * 100, 1)
    if pct > 7:
        status, phrase = "well_above", f"{pct:.1f}% above similar cars"
    elif pct > 3:
        status, phrase = "above", f"{pct:.1f}% above similar cars"
    elif pct < -3:
        status, phrase = "below", f"{abs(pct):.1f}% below similar cars"
    else:
        status = "in_line"
        phrase = (f"{abs(pct):.1f}% {'below' if pct < 0 else 'above'} similar cars"
                  if pct != 0 else "level with similar cars")
    return {"status": status, "pct_vs_peers": pct, "peer_n": n, "note": PRICE_NOTE, **supply,
            "reason": f"Asking price is {phrase} (median of {n} comparables)."}


def timing(timeline: dict, peer_funnel: dict | None) -> dict:
    """Repair and photo days vs peer medians; mirrors step 1."""
    peer = peer_funnel or {}
    out = {
        "repair_days": timeline.get("repair_days"),
        "peer_repair_days": _round(peer.get("repair_days")),
        "photo_days": timeline.get("photo_days"),
        "peer_photo_days": _round(peer.get("photo_days")),
        "time_to_live": timeline.get("time_to_live"),
        "peer_time_to_live": _round(peer.get("ttl")),
    }
    if peer.get("ttl") is None:
        return {**out, "status": "insufficient", "reason": "Not enough evidence: no peer timing data."}
    if timeline.get("time_to_live") is None:
        days = timeline.get("days_in_prep") or 0
        status = "slow" if days > SLOW_FACTOR * peer["ttl"] else "ok"
        reason = f"Not live yet after {days} days (similar cars go live in {round(peer['ttl'])})."
        return {**out, "status": status, "reason": reason}
    status = "slow" if timeline["time_to_live"] > SLOW_FACTOR * peer["ttl"] else "ok"
    reason = (f"Repair {timeline['repair_days']} days (peers {_round(peer.get('repair_days'))}), "
              f"photos {timeline['photo_days']} days (peers {_round(peer.get('photo_days'))}).")
    return {**out, "status": status, "reason": reason}


def _round(x):
    return None if x is None else round(float(x))


def points_at(check: str, result: dict, step: int) -> bool | None:
    """Does this evidence check support the given step as the problem? None = no evidence."""
    status = result.get("status")
    if status == "insufficient" or status is None:
        return None
    if check == "timing":
        return status == "slow"
    if check == "price_position":
        return status in ("above", "well_above")
    if check == "listing_completeness":
        return status in ("weak", "poor")
    if check == "photo_quality":
        if step == 3:  # click-through depends mostly on the main photo
            return (not result.get("main_photo_ok")) or status in ("weak", "poor")
        return status in ("weak", "poor")
    return None
