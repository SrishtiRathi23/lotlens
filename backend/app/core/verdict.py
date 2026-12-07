"""Decision rule and verdict text (PRD 3, 7.3 and 7.6).

The main problem is the earliest journey step that is still failing today. A step that is
only weak (for example a late listing) is a secondary issue. Order matters because nobody
can contact a dealer about a car they never saw. The text is a deterministic template; the
LLM is never involved in deciding or wording a verdict.
"""
from __future__ import annotations

from .constants import FAILING, INSUFFICIENT, WEAK
from .evidence import points_at

NOT_ENOUGH_EVIDENCE = "Not enough evidence"
NO_SINGLE_STEP = "No single broken step found"


def decide(steps: list[dict]) -> dict:
    """Pick the main step and secondary steps. Mirrors the PRD pseudo-code exactly."""
    failing = [s for s in steps if s["status"] == FAILING]
    if failing:
        main = failing[0]                                   # earliest step still failing today
        label = None
    elif all(s["status"] == INSUFFICIENT for s in steps[1:]):
        main, label = None, NOT_ENOUGH_EVIDENCE
    else:
        main, label = None, NO_SINGLE_STEP                  # late, but no single broken step
    secondary = [s for s in steps if s["status"] == WEAK or (s["status"] == FAILING and s is not main)]
    return {"main": main, "label": label, "secondary": secondary}


def _fmt(n) -> str:
    return f"{int(round(n)):,}"


def metric_sentence(step: dict) -> str:
    n, v, p = step["n"], step.get("value"), step.get("peer")
    if n == 1:
        if step.get("live") is False:
            return f"Not live after {v} days vs {p} days for similar cars."
        return f"Took {v} days to go live vs {p} for similar cars."
    unit = {2: "search views", 3: "listing views", 4: "leads", 5: "test drives"}[n]
    return f"{_fmt(v)} {unit} vs {_fmt(p)} for similar cars."


def evidence_sentence(step_n: int, evidence: dict) -> str:
    """One sentence naming the strongest evidence for (or against) the main step."""
    price = evidence.get("price_position", {})
    photos = evidence.get("photo_quality", {})
    listing = evidence.get("listing_completeness", {})
    price_ok = price.get("status") in ("in_line", "below")
    price_high = price.get("status") in ("above", "well_above")

    if step_n == 1:
        t = evidence.get("timing", {})
        if t.get("time_to_live") is None:
            return f"Repair has taken {t.get('repair_days')} days so far (similar cars: {t.get('peer_repair_days')})."
        return t.get("reason", "")
    if step_n == 2:
        if price_high:
            return f"Price is {price['pct_vs_peers']:.1f}% above similar cars, which lowers search ranking."
        if price.get("high_supply"):
            return f"{price.get('supply_n')} similar cars are listed nearby; price is not the problem."
        return "Price is in line with similar cars; search visibility itself is low."
    if step_n == 3:
        if points_at("photo_quality", photos, 3):
            return f"{photos.get('main_photo_note', 'The main photo is weak')}."
        if price_high:
            return f"Price is {price['pct_vs_peers']:.1f}% above similar cars."
        return "Main photo and price look fine; check the search thumbnail."
    if step_n == 4:
        weak = []
        if points_at("photo_quality", photos, 4):
            weak.append("Photos")
        if points_at("listing_completeness", listing, 4):
            weak.append("description")
        if len(weak) == 2:
            first = "Photos and description are weak"
        elif weak == ["Photos"]:
            first = "Photos are weak"
        elif weak == ["description"]:
            first = "The description is weak"
        else:
            first = "Photos and description look fine"
        if price_ok:
            return f"{first}; price is not the problem."
        if price_high:
            return f"{first}; price is {price['pct_vs_peers']:.1f}% above similar cars."
        return f"{first}."
    if step_n == 5:
        return "Listing evidence looks fine; leads are not turning into visits."
    return ""


def secondary_items(secondary: list[dict], timeline: dict, holding_cost: float) -> list[dict]:
    items = []
    for s in secondary:
        if s["n"] == 1 and s.get("live", True) and s.get("value") is not None:
            extra = max(0, int(s["value"]) - int(s["peer"]))
            cost = int(extra * holding_cost)
            items.append({"step": 1, "status": s["status"], "extra_days": extra, "cost": cost,
                          "text": f"Went live {extra} days later than similar cars, about ${cost:,}."})
        else:
            word = "is also failing" if s["status"] == FAILING else "is weak"
            text = f"Step {s['n']} ({s['question']}) {word}: {_fmt(s['value'])} vs {_fmt(s['peer'])} {s['unit']}."
            items.append({"step": s["n"], "status": s["status"], "text": text})
    return items


def verdict_text(decision: dict, evidence: dict, confidence_label: str) -> str:
    main = decision["main"]
    if main is None:
        if decision["label"] == NOT_ENOUGH_EVIDENCE:
            return "Not enough evidence yet to name a cause."
        weak = [f"Step {s['n']} ({s['question']})" for s in decision["secondary"]]
        return NO_SINGLE_STEP + "." + (f" Weak: {', '.join(weak)}." if weak else "")
    prefix = "Possible main problem" if confidence_label == "Low" else "Main problem"
    return (f"{prefix}: Step {main['n']} ({main['question']}). "
            f"{metric_sentence(main)} {evidence_sentence(main['n'], evidence)}").strip()
