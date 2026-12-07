"""Confidence labels and parts (PRD 7.5)."""
from app.core.confidence import confidence, effect_strength, label_for


def test_labels_at_boundaries():
    assert label_for(0.75) == "High"
    assert label_for(0.74) == "Medium"
    assert label_for(0.50) == "Medium"
    assert label_for(0.49) == "Low"


def test_effect_strength():
    assert effect_strength(0.60) == 0.5
    assert effect_strength(0.30) == 1.0
    assert effect_strength(0.10) == 1.0
    assert abs(effect_strength(0.45) - 0.75) < 1e-9


def test_deck_confidence():
    main = {"n": 4, "status": "failing", "ratio": 0.27, "data_sufficiency": 1.0}
    evidence = {"photo_quality": {"status": "poor"}, "listing_completeness": {"status": "weak"},
                "price_position": {"status": "in_line"}}
    c = confidence(main, [main], evidence, 1)
    assert c["parts"] == {"data_sufficiency": 1.0, "peer_quality": 1.0, "effect_strength": 1.0, "agreement": 0.67}
    assert c["score"] == 0.92 and c["label"] == "High"
