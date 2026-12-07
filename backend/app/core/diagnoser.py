"""One-car diagnosis: expected vs actual, journey steps, verdict, confidence and evidence.

This is a pure function of its inputs (no database access), so the same code runs in the
API, in the offline export and in the evaluation suite. It never reads the simulator's
ground-truth fault flags.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from . import confidence as conf_mod
from . import evidence as ev
from .constants import DEFAULT_HOLDING_COST_PER_DAY, FAILING
from .steps import journey
from .verdict import decide, secondary_items, verdict_text

IST = timezone(timedelta(hours=5, minutes=30))

# Values that come from the history simulator (PRD rule 3): the UI badges these "Simulated".
BASE_SIMULATED_FIELDS = [
    "age_days", "expected_days", "extra_days", "cost_of_extra_days", "timeline", "steps",
    "verdict", "confidence", "evidence.timing", "evidence.photo_quality.missing_angles",
    "evidence.photo_quality.blurry", "evidence.photo_quality.dark", "evidence.photo_quality.main_photo_ok",
]


def _visible(d: date | None, as_of: date) -> date | None:
    """Hide events that have not happened yet on the as-of date (used for day-15 checks)."""
    return d if d is not None and d <= as_of else None


def build_timeline(raw: dict, as_of: date) -> dict:
    acquired = raw["acquired_on"]
    recon_start = _visible(raw.get("recon_start"), as_of) or acquired
    recon_end = _visible(raw.get("recon_end"), as_of)
    photographed = _visible(raw.get("photographed_on"), as_of)
    listed = _visible(raw.get("listed_on"), as_of)
    sold = _visible(raw.get("sold_on"), as_of)
    end = sold or as_of
    repair_days = (recon_end - recon_start).days if recon_end else max(0, (as_of - recon_start).days)
    if photographed and recon_end:
        photo_days = (photographed - recon_end).days
    elif recon_end:
        photo_days = max(0, (as_of - recon_end).days)
    else:
        photo_days = None
    return {
        "acquired_on": acquired,
        "recon_start": recon_start,
        "recon_end": recon_end,
        "photographed_on": photographed,
        "listed_on": listed,
        "sold_on": sold,
        "repair_days": repair_days,
        "photo_days": photo_days,
        "time_to_live": (listed - acquired).days if listed else None,
        "days_in_prep": None if listed else (as_of - acquired).days,
        "live_days": max(0, (end - listed).days) if listed else 0,
        "in_recon": recon_end is None,
    }


def diagnose(car: dict, raw_timeline: dict, funnel: dict | None, peers: dict, expected_days: int | None,
             as_of: date, holding_cost: float = DEFAULT_HOLDING_COST_PER_DAY,
             sim_flags: dict | None = None, pinned_fields: list[str] | None = None) -> dict:
    """Return the diagnosis object described in PRD section 9."""
    peer_funnel = peers.get("funnel")
    market = peers.get("market")
    words = peers.get("words")

    tl = build_timeline(raw_timeline, as_of)
    sold = tl["sold_on"] is not None
    age = ((tl["sold_on"] if sold else as_of) - tl["acquired_on"]).days

    steps = journey(tl, funnel, tl["live_days"], peer_funnel, as_of)
    evidence = {
        "listing_completeness": ev.listing_completeness(car.get("description"), car.get("features", []),
                                                        (words or {}).get("median")),
        "photo_quality": ev.photo_quality(car.get("photos", []), (market or {}).get("photo_median")),
        "price_position": ev.price_position(car.get("price"), market),
        "timing": ev.timing(tl, peer_funnel),
    }
    decision = decide(steps)
    peer_level = (peer_funnel or {}).get("level")
    confidence = conf_mod.confidence(decision["main"], steps, evidence, peer_level)

    if expected_days is None:
        status, extra = "unknown", 0
    elif sold:
        status, extra = "sold", max(0, age - expected_days)
    elif age > expected_days:
        status, extra = "late", age - expected_days
    elif age >= 7 and decision["main"] is not None and decision["main"]["status"] == FAILING \
            and confidence["label"] in ("Medium", "High"):
        status, extra = "at_risk", 0
    else:
        status, extra = "on_track", 0

    main = decision["main"]
    simulated = list(BASE_SIMULATED_FIELDS)
    flags = sim_flags or {}
    if flags.get("description"):
        simulated += ["car.description", "evidence.listing_completeness.words",
                      "evidence.listing_completeness.missing_features", "evidence.listing_completeness.score"]
    if flags.get("photo_count"):
        simulated += ["evidence.photo_quality.count", "evidence.photo_quality.peer_count"]

    timeline_out = {
        "acquired_on": tl["acquired_on"].isoformat(),
        "listed_on": tl["listed_on"].isoformat() if tl["listed_on"] else None,
        "sold_on": tl["sold_on"].isoformat() if tl["sold_on"] else None,
        "repair_days": tl["repair_days"],
        "photo_days": tl["photo_days"],
        "time_to_live": tl["time_to_live"],
        "peer_time_to_live": evidence["timing"]["peer_time_to_live"],
        "peer_repair_days": evidence["timing"]["peer_repair_days"],
        "peer_photo_days": evidence["timing"]["peer_photo_days"],
        "live_days": tl["live_days"],
        "days_in_prep": tl["days_in_prep"],
        "in_recon": tl["in_recon"],
    }
    return {
        "stock_id": str(car["stock_id"]),
        "car": {k: car.get(k) for k in ("year", "make", "model", "trim", "mileage", "price", "vin", "body",
                                          "colour", "drivetrain")},
        "status": status,
        "age_days": age,
        "expected_days": expected_days,
        "extra_days": extra,
        "cost_of_extra_days": int(extra * holding_cost),
        "timeline": timeline_out,
        "steps": steps,
        "verdict": {
            "main_step": main["n"] if main else None,
            "label": decision["label"],
            "text": verdict_text(decision, evidence, confidence["label"]),
            "secondary": secondary_items(decision["secondary"], tl, holding_cost),
        },
        "confidence": confidence,
        "evidence": evidence,
        "peer_group": {
            "level": peer_level,
            "n": (peer_funnel or {}).get("n"),
            "market_level": (market or {}).get("level"),
            "market_n": (market or {}).get("n"),
            "words_n": (words or {}).get("n"),
        },
        "simulated_fields": simulated,
        "pinned_fields": list(pinned_fields or []),
        "computed_at": datetime.now(IST).replace(microsecond=0).isoformat(),
    }
