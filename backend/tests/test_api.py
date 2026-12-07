"""API tests on a scratch copy of the app DB (PRD 12): the deck numbers for #4521, edit then
reset, input validation, fix decisions, the no-price guarantee and the admin token."""
from __future__ import annotations

import re

DECK_VERDICT = ("Main problem: Step 4 (Reached out?). 2 leads vs 7 for similar cars. "
                "Photos and description are weak; price is not the problem.")
# same pattern evaluate.py uses for the no-price scan
PRICE_ADVICE = re.compile(
    r"\b(lower|reduce|drop|cut|raise|increase|adjust)\b[^.\n]{0,30}\bprice\b"
    r"|\bprice\b[^.\n]{0,20}\b(to|at)\s*\$"
    r"|\b(suggested|recommended|target|optimal|fair|new)\s+(asking\s+)?price\b"
    r"|\bshould\s+be\s+priced\b|\bprice\s+(it|this car)\s+at\b|\blist\s+it\s+at\b|\bdiscount(ed|ing)?\b",
    re.IGNORECASE)
CORE = ("status", "age_days", "expected_days", "extra_days", "cost_of_extra_days", "steps", "verdict", "confidence", "evidence")


def core(d: dict) -> dict:
    return {k: d[k] for k in CORE}


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["cars"] == 1500 and body["data_as_of"] == "2026-12-04"


def test_4521_matches_the_deck(client):
    r = client.get("/api/cars/4521")
    assert r.status_code == 200
    d = r.json()["diagnosis"]
    assert (d["status"], d["age_days"], d["expected_days"], d["extra_days"], d["cost_of_extra_days"]) == ("late", 42, 24, 18, 720)
    steps = [(s["n"], s["status"], s.get("value"), s.get("peer")) for s in d["steps"]]
    assert steps[:4] == [(1, "weak", 14, 7), (2, "ok", 1850, 1700), (3, "ok", 410, 390), (4, "failing", 2, 7)]
    assert steps[4][1] == "not_reached"
    assert round(d["steps"][3]["p_value"], 3) == 0.022
    assert d["verdict"]["main_step"] == 4
    assert d["verdict"]["text"] == DECK_VERDICT
    sec = d["verdict"]["secondary"]
    assert [(s["step"], s["extra_days"], s["cost"]) for s in sec] == [(1, 7, 280)]
    assert d["confidence"]["label"] == "High" and d["confidence"]["score"] == 0.92
    assert d["evidence"]["listing_completeness"]["missing_features"] == ["AWD", "Sunroof", "Apple CarPlay"]
    assert d["evidence"]["photo_quality"]["status"] == "poor"
    assert "pinned_fields" in d and len(d["pinned_fields"]) > 0


def test_demo_listing_is_never_called_real(client):
    """#4521's mileage, price, text and photos are the team's deck listing: labelled, never 'real listing'."""
    body = client.get("/api/cars/4521").json()
    assert {"listing.description", "listing.price", "listing.mileage"} <= set(body["simulated_fields"])
    prov = body["provenance"]
    assert any("demo listing" in s for s in prov["simulated"])
    assert not any("mileage" in s or s.startswith("Description text") or s.startswith("Photo count") for s in prov["real"])

    other = client.get("/api/cars/4188").json()
    assert "listing.price" not in other["simulated_fields"] and "listing.description" in other["simulated_fields"]
    assert other["provenance"]["real"][0].startswith("VIN, year, make, model, trim, body, mileage and asking price")
    assert any(s.startswith("Description text (written by the simulator") for s in other["provenance"]["simulated"])


def test_card_has_no_price_advice(client):
    for sid in ("4521", "4188", "4917"):
        r = client.get(f"/api/cars/{sid}")
        assert r.status_code == 200
        assert not PRICE_ADVICE.search(r.text), PRICE_ADVICE.search(r.text).group(0)


def test_edit_then_reset_restores_the_original(client):
    before = client.get("/api/cars/4521").json()
    keep = [p["photo_id"] for p in before["listing"]["photos"] if p["is_active"]][:2]
    r = client.post("/api/cars/4521/edit", json={"photos_active": keep})
    assert r.status_code == 200
    out = r.json()
    assert out["changed_fields"] == ["photos_active"]
    assert out["after"]["evidence"]["photo_quality"]["count"] == 2
    assert core(out["before"]) == core(before["diagnosis"])
    edited = client.get("/api/cars/4521").json()
    assert edited["edited"] is True and edited["diagnosis"]["evidence"]["photo_quality"]["count"] == 2
    assert client.post("/api/cars/4521/reset").status_code == 200
    after = client.get("/api/cars/4521").json()
    assert after["edited"] is False
    assert core(after["diagnosis"]) == core(before["diagnosis"])


def test_adding_missing_features_moves_completeness(client):
    car = client.get("/api/cars/4521").json()
    text = car["listing"]["description"] + " All-wheel drive, power moonroof and Apple CarPlay."
    out = client.post("/api/cars/4521/edit", json={"description": text}).json()
    try:
        assert out["after"]["evidence"]["listing_completeness"]["missing_features"] == []
        # score 52 -> 65: still Weak (50-74) because the text stays far shorter than similar listings
        assert out["after"]["evidence"]["listing_completeness"]["score"] > out["before"]["evidence"]["listing_completeness"]["score"]
    finally:
        client.post("/api/cars/4521/reset")


def test_live_edit_demo_story(client):
    """PRD 15 live edit: fixing #4521's listing clears Step 4; cutting #5208 to 5 photos makes Step 4 fail."""
    car = client.get("/api/cars/4521").json()
    text = car["listing"]["description"] + " All-wheel drive, power moonroof and Apple CarPlay."
    out = client.post("/api/cars/4521/edit", json={"photos_active": [p["photo_id"] for p in car["listing"]["photos"]],
                                                   "description": text}).json()
    try:
        assert out["after"]["steps"][3]["status"] == "ok" and out["after"]["evidence"]["photo_quality"]["status"] == "ok"
        assert any(d["text"] == "Step 4 (Reached out?): Failing → OK" for d in out["diff"])
    finally:
        client.post("/api/cars/4521/reset")

    car = client.get("/api/cars/5208").json()
    assert car["diagnosis"]["verdict"]["main_step"] is None
    keep = [p["photo_id"] for p in car["listing"]["photos"] if p["is_active"]][:5]
    out = client.post("/api/cars/5208/edit", json={"photos_active": keep}).json()
    try:
        assert out["after"]["verdict"]["main_step"] == 4
        assert out["after"]["evidence"]["photo_quality"]["status"] == "poor"
        assert not PRICE_ADVICE.search(str(out))
    finally:
        client.post("/api/cars/5208/reset")


def test_price_edit_never_changes_the_verdict_into_price_advice(client):
    out = client.post("/api/cars/4521/edit", json={"price": 32000}).json()
    try:
        assert out["after"]["evidence"]["price_position"]["status"] in ("above", "well_above")
        assert not PRICE_ADVICE.search(str(out))
    finally:
        client.post("/api/cars/4521/reset")


def test_edit_validation(client):
    bad = [
        {"price": -5}, {"price": 5_000_000}, {"description": "   "}, {"listed_on": "2020-01-01"},
        {"listed_on": "not-a-date"}, {"photos_active": ["nope-99"]}, {}, {"colour": "red"},
    ]
    for body in bad:
        r = client.post("/api/cars/4521/edit", json=body)
        assert r.status_code == 422, (body, r.status_code, r.text)
        assert "detail" in r.json()
    assert client.get("/api/cars/4521").json()["edited"] is False


def test_not_found(client):
    assert client.get("/api/cars/999999").status_code == 404
    assert client.post("/api/cars/999999/edit", json={"price": 1000}).status_code == 404
    assert client.post("/api/fixes/nope/decision", json={"decision": "approve"}).status_code == 404
    assert client.get("/api/nope").status_code == 404


def test_fix_decisions_are_logged(client):
    car = client.get("/api/cars/4521").json()
    kinds = {f["type"]: f for f in car["fixes"]}
    assert {"description_rewrite", "photo_checklist"} <= set(kinds)
    fix = kinds["description_rewrite"]
    assert fix["status"] == "proposed"
    allowed = set(car["listing"]["features"])
    assert set(fix["details"]["features_used"]) <= allowed
    try:
        r = client.post(f"/api/fixes/{fix['fix_id']}/decision", json={"decision": "approve"})
        assert r.status_code == 200 and r.json()["status"] == "approved" and r.json()["decided_at"]
        again = {f["type"]: f for f in client.get("/api/cars/4521").json()["fixes"]}
        assert again["description_rewrite"]["status"] == "approved"
        assert again["description_rewrite"]["followup"]["label"] == "Simulated follow-up"
        r = client.post(f"/api/fixes/{kinds['photo_checklist']['fix_id']}/decision", json={"decision": "edit", "text": "Shoot all 8 angles today."})
        assert r.status_code == 200 and r.json()["status"] == "edited" and r.json()["draft_text"] == "Shoot all 8 angles today."
        assert client.post(f"/api/fixes/{fix['fix_id']}/decision", json={"decision": "maybe"}).status_code == 422
        assert client.post(f"/api/fixes/{fix['fix_id']}/decision", json={"decision": "edit", "text": ""}).status_code == 422
    finally:
        client.post("/api/cars/4521/reset")
    assert all(f["status"] == "proposed" for f in client.get("/api/cars/4521").json()["fixes"])


def test_chat_refuses_price_advice(client):
    for q in ("Should we drop the price?", "What price should we list it at?", "Can we discount it?"):
        r = client.post("/api/cars/4521/ask", json={"question": q})
        assert r.status_code == 200
        body = r.json()
        assert body["refused_price"] is True
        assert body["answer"].startswith("LotLens doesn't set prices")
        assert not PRICE_ADVICE.search(body["answer"])
    r = client.post("/api/cars/4521/ask", json={"question": "Why is this car aging?"})
    assert r.status_code == 200 and "Step 4" in r.json()["answer"]
    assert client.post("/api/cars/4521/ask", json={"question": ""}).status_code == 422


def test_list_filters_and_sort(client):
    r = client.get("/api/cars", params={"step": 4, "limit": 2000})
    items = r.json()["items"]
    assert items and all(c["main_step"] == 4 for c in items)
    costs = [c["cost_of_extra_days"] for c in items]
    assert costs == sorted(costs, reverse=True)
    band = client.get("/api/cars", params={"age_band": "0-15", "limit": 2000}).json()["items"]
    assert all(0 <= c["age_days"] <= 15 for c in band)
    nee = client.get("/api/cars", params={"evidence": "insufficient", "limit": 2000}).json()["items"]
    assert all(c["verdict_label"] == "Not enough evidence" for c in nee)
    flagged = client.get("/api/cars", params={"limit": 2000}).json()
    assert all(c["status"] in ("late", "at_risk") for c in flagged["items"])
    s = client.get("/api/summary").json()
    assert s["late_count"] + s["at_risk_count"] == flagged["total"]
    assert client.get("/api/cars", params={"sort": "price"}).status_code == 422


def test_admin_reset_needs_the_token(client):
    from app import config

    assert client.post("/api/admin/reset").status_code == 401
    assert client.post("/api/admin/reset", headers={"X-Admin-Token": "wrong"}).status_code == 401
    client.post("/api/cars/5208/edit", json={"price": 99999})
    r = client.post("/api/admin/reset", headers={"X-Admin-Token": config.ADMIN_TOKEN})
    assert r.status_code == 200 and r.json()["ok"] is True and r.json()["cars_reset"] >= 1
    assert client.get("/api/cars/5208").json()["edited"] is False


def test_photo_upload_rules(client):
    non_hero = next(c["stock_id"] for c in client.get("/api/cars", params={"limit": 50}).json()["items"] if not c["is_hero"])
    r = client.post(f"/api/cars/{non_hero}/photos", files={"file": ("a.jpg", b"\xff\xd8\xff" + b"0" * 10, "image/jpeg")})
    assert r.status_code == 400
    r = client.post("/api/cars/4521/photos", files={"file": ("a.txt", b"hello", "text/plain")})
    assert r.status_code == 400 and "JPEG or PNG" in r.json()["detail"]


def test_errors_never_leak_stack_traces(client):
    r = client.post("/api/cars/4521/edit", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 422
    assert "Traceback" not in r.text
