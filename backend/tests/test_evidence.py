"""Evidence checks: synonyms, price bands, completeness and photo rules (PRD 7.4)."""
from app.core.evidence import listing_completeness, photo_quality, price_position
from app.core.features import features_in_text


def test_synonyms():
    assert "AWD" in features_in_text("Sure-footed all-wheel drive for winter.")
    assert "AWD" in features_in_text("all wheel drive")
    assert "Sunroof" in features_in_text("Power moonroof and heated seats")
    assert "Apple CarPlay" in features_in_text("Apple CarPlay and Android Auto")
    assert "Heated seats" in features_in_text("heated seats")
    assert "AWD" not in features_in_text("awdx")


def market(n=30, median=20000.0):
    return {"n": n, "price_median": median, "supply_n": 10, "high_supply": 0}


def test_price_bands():
    assert price_position(20600, market())["status"] == "in_line"       # +3.0%
    assert price_position(20620, market())["status"] == "above"         # +3.1%
    assert price_position(21400, market())["status"] == "above"         # +7.0%
    assert price_position(21420, market())["status"] == "well_above"    # +7.1%
    assert price_position(19400, market())["status"] == "in_line"       # -3.0%
    assert price_position(19380, market())["status"] == "below"         # -3.1%
    out = price_position(19760, market())
    assert out["pct_vs_peers"] == -1.2 and "does not suggest prices" in out["note"]


def test_price_needs_15_comparables():
    assert price_position(20000, market(n=14))["status"] == "insufficient"


def test_completeness_score_and_missing_features():
    text = "Clean car with heated seats and a backup camera. " * 2
    out = listing_completeness(text, ["Heated seats", "Backup camera", "AWD", "Sunroof"], peer_words=40)
    # 18 words of 40 -> 0.45 x 0.4 = 0.18; 2 of 4 features -> 0.3; score 48 -> poor
    assert out["score"] == 48 and out["status"] == "poor"
    assert out["missing_features"] == ["AWD", "Sunroof"]
    assert listing_completeness(text, [], peer_words=None)["status"] == "insufficient"


def _photos(angles, blur=None):
    return [{"angle": a, "position": i + 1, "is_active": True, "blur": (blur or {}).get(i, "low"),
             "lighting": "good"} for i, a in enumerate(angles)]


def test_photo_quality_rules():
    from app.core.constants import CHECKLIST_ANGLES as A
    full = _photos(A + ["other"] * 12)                         # 20 photos, all angles
    assert photo_quality(full, 20)["status"] == "ok"
    few = _photos(A[:3] + [A[4], A[7], "other"])               # 6 photos, 3 angles missing
    out = photo_quality(few, 18)
    assert out["status"] == "poor" and len(out["missing_angles"]) == 3
    mid = _photos(A[:6] + ["other"] * 6)                       # 12 vs 18 (0.67x), 2 missing
    assert photo_quality(mid, 18)["status"] == "weak"
    assert photo_quality(full, None)["status"] == "insufficient"
