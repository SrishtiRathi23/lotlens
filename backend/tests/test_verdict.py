"""Decision rule and verdict text (PRD 3, 7.3, 7.6)."""
from app.core.verdict import NO_SINGLE_STEP, NOT_ENOUGH_EVIDENCE, decide, secondary_items, verdict_text


def step(n, status, **kw):
    q = {1: "Live?", 2: "Seen?", 3: "Clicked?", 4: "Reached out?", 5: "Closed?"}[n]
    return {"n": n, "question": q, "status": status, **kw}


DECK_STEPS = [
    step(1, "weak", value=14, peer=7, unit="days to go live", live=True),
    step(2, "ok", value=1850, peer=1700, unit="search views"),
    step(3, "ok", value=410, peer=390, unit="listing views"),
    step(4, "failing", value=2, peer=7, unit="leads", ratio=0.27, p_value=0.022),
    step(5, "not_reached"),
]
DECK_EVIDENCE = {
    "listing_completeness": {"status": "weak"},
    "photo_quality": {"status": "poor", "main_photo_ok": True},
    "price_position": {"status": "in_line", "pct_vs_peers": -1.2},
    "timing": {"status": "slow"},
}


def test_deck_example():
    d = decide(DECK_STEPS)
    assert d["main"]["n"] == 4
    assert [s["n"] for s in d["secondary"]] == [1]
    assert verdict_text(d, DECK_EVIDENCE, "High") == (
        "Main problem: Step 4 (Reached out?). 2 leads vs 7 for similar cars. "
        "Photos and description are weak; price is not the problem.")
    sec = secondary_items(d["secondary"], {}, 40)
    assert sec == [{"step": 1, "status": "weak", "extra_days": 7, "cost": 280,
                    "text": "Went live 7 days later than similar cars, about $280."}]


def test_earliest_failing_step_wins():
    steps = [step(1, "ok", value=5, peer=7), step(2, "failing", value=500, peer=1500, unit="search views"),
             step(3, "ok", value=1, peer=1), step(4, "failing", value=0, peer=6, unit="leads"), step(5, "insufficient")]
    d = decide(steps)
    assert d["main"]["n"] == 2
    assert [s["n"] for s in d["secondary"]] == [4]


def test_no_failing_step():
    steps = [step(1, "ok"), step(2, "weak", value=1000, peer=1300, unit="search views"), step(3, "ok"),
             step(4, "ok"), step(5, "insufficient")]
    d = decide(steps)
    assert d["main"] is None and d["label"] == NO_SINGLE_STEP
    assert verdict_text(d, DECK_EVIDENCE, "Medium").startswith("No single broken step found.")


def test_all_insufficient_means_not_enough_evidence():
    steps = [step(1, "weak", value=12, peer=7, live=True)] + [step(n, "insufficient") for n in (2, 3, 4, 5)]
    d = decide(steps)
    assert d["main"] is None and d["label"] == NOT_ENOUGH_EVIDENCE
    assert verdict_text(d, DECK_EVIDENCE, "Low") == "Not enough evidence yet to name a cause."


def test_low_confidence_says_possible():
    d = decide(DECK_STEPS)
    assert verdict_text(d, DECK_EVIDENCE, "Low").startswith("Possible main problem: Step 4")
