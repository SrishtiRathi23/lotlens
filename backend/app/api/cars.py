"""Car endpoints: summary strip, late-car list, diagnosis card, demo edits, chat, photo audit."""
from __future__ import annotations

import json
import sqlite3
from typing import Literal, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from .. import config, db, schemas
from ..core.constants import STEP_QUESTIONS
from ..core.features import vocabulary
from ..services import chat, engine, fixes, followup, photo_audit
from ..services import vin as vin_service
from .deps import get_con
from .evaluation import load_results

router = APIRouter(prefix="/api", tags=["cars"])

AGE_BANDS = {"0-15": (0, 15), "16-30": (16, 30), "31-45": (31, 45), "45+": (46, 100000)}
LIST_SIMULATED = ["status", "age_days", "expected_days", "extra_days", "cost_of_extra_days", "main_step",
                  "verdict_label", "confidence_label", "confidence_score", "secondary_steps"]
NOT_ENOUGH = "Not enough evidence"


def age_band(age: int) -> str:
    for name, (lo, hi) in AGE_BANDS.items():
        if lo <= age <= hi:
            return name
    return "45+"


def _list_item(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["is_hero"] = bool(d["is_hero"])
    d["secondary_steps"] = json.loads(d.get("secondary_steps") or "[]")
    d["main_step_question"] = STEP_QUESTIONS.get(d["main_step"]) if d.get("main_step") else None
    d["age_band"] = age_band(d["age_days"])
    return d


# --- summary and list ---------------------------------------------------------------------------

@router.get("/summary", response_model=schemas.Summary)
def summary(con: sqlite3.Connection = Depends(get_con)):
    """Landing strip: late and at-risk cars, extra days and their cost, early catch."""
    row = con.execute("""SELECT
            SUM(status != 'sold') AS on_lot,
            SUM(status = 'late') AS late, SUM(status = 'at_risk') AS at_risk,
            SUM(CASE WHEN status = 'late' THEN extra_days ELSE 0 END) AS extra,
            SUM(CASE WHEN status = 'late' THEN cost_of_extra_days ELSE 0 END) AS cost,
            SUM(status = 'late' AND early_flag = 1) AS caught,
            SUM(status = 'late' AND early_flag IS NOT NULL) AS checked,
            SUM(status IN ('late', 'at_risk') AND verdict_label = ?) AS nee
        FROM lot_index""", (NOT_ENOUGH,)).fetchone()
    ev = load_results() or {}
    early = ev.get("early_catch", {})
    return {
        "as_of": engine.as_of(con).isoformat(),
        "cars_on_lot": row["on_lot"] or 0, "late_count": row["late"] or 0, "at_risk_count": row["at_risk"] or 0,
        "total_extra_days": row["extra"] or 0, "total_cost_of_extra_days": row["cost"] or 0,
        "holding_cost_per_day": config.HOLDING_COST_PER_DAY,
        "caught_by_day_15": row["caught"] or 0, "late_cars_checked": row["checked"] or 0,
        "early_catch_rate": (early.get("lotlens") or {}).get("rate"),
        "early_catch_rate_flat_rule": (early.get("flat_45_day_rule") or {}).get("rate"),
        "not_enough_evidence_count": row["nee"] or 0,
        "simulated_fields": ["late_count", "at_risk_count", "total_extra_days", "total_cost_of_extra_days",
                             "caught_by_day_15", "early_catch_rate"],
    }


@router.get("/cars", response_model=schemas.CarList)
def list_cars(
    status: Literal["late", "at_risk", "flagged", "all"] = Query("flagged", description="flagged = late + at risk"),
    step: Optional[int] = Query(None, ge=1, le=5, description="main failing step"),
    age_band_q: Optional[Literal["0-15", "16-30", "31-45", "45+"]] = Query(None, alias="age_band"),
    evidence: Optional[Literal["insufficient"]] = Query(None, description="insufficient = Not enough evidence"),
    sort: Literal["cost", "age", "confidence"] = "cost",
    limit: int = Query(50, ge=1, le=2000),
    offset: int = Query(0, ge=0),
    con: sqlite3.Connection = Depends(get_con),
):
    """Late-car list, sorted by cost of extra days, then by confidence (PRD 7.2)."""
    where, args = [], []
    if status == "flagged":
        where.append("status IN ('late', 'at_risk')")
    elif status != "all":
        where.append("status = ?")
        args.append(status)
    else:
        where.append("status != 'sold'")
    if step is not None:
        where.append("main_step = ?")
        args.append(step)
    if age_band_q:
        lo, hi = AGE_BANDS[age_band_q]
        where.append("age_days BETWEEN ? AND ?")
        args += [lo, hi]
    if evidence == "insufficient":
        where.append("verdict_label = ?")
        args.append(NOT_ENOUGH)
    order = {"cost": "cost_of_extra_days DESC, confidence_score DESC, age_days DESC",
             "age": "age_days DESC, cost_of_extra_days DESC",
             "confidence": "confidence_score DESC, cost_of_extra_days DESC"}[sort]
    clause = " AND ".join(where) or "1"
    total = con.execute(f"SELECT COUNT(*) FROM lot_index WHERE {clause}", args).fetchone()[0]
    rows = con.execute(f"SELECT * FROM lot_index WHERE {clause} ORDER BY {order}, stock_id LIMIT ? OFFSET ?",
                       args + [limit, offset]).fetchall()
    return {"total": total, "limit": limit, "offset": offset, "items": [_list_item(r) for r in rows],
            "simulated_fields": LIST_SIMULATED}


@router.get("/lot", response_model=schemas.Lot)
def lot(con: sqlite3.Connection = Depends(get_con)):
    """Minimal list for the 3D lot scene: cars still on the lot."""
    rows = con.execute("""SELECT stock_id, status, body, colour, is_hero, main_step FROM lot_index
                          WHERE status != 'sold' ORDER BY stock_id""").fetchall()
    return {"items": [{**dict(r), "is_hero": bool(r["is_hero"])} for r in rows], "simulated_fields": ["status", "main_step"]}


# --- diagnosis card ---------------------------------------------------------------------------------



def _vin_decode(con: sqlite3.Connection, vin: str | None) -> dict:
    if not vin:
        return {}
    row = con.execute("SELECT decoded_json, fetched_at FROM vin_cache WHERE vin = ?", (vin,)).fetchone()
    if row is None:
        return {"available": False}
    d = json.loads(row["decoded_json"])
    return {"available": True, "source": "NHTSA vPIC", "fetched_at": row["fetched_at"],
            "fields": {k: d.get(k) for k in vin_service.DISPLAY_FIELDS if d.get(k)}}


def _provenance(con: sqlite3.Connection, inp: dict) -> dict:
    build = db.meta(con, "build", {}) or {}
    row, sim = inp["row"], inp["sim_flags"]
    demo = sim.get("demo_listing")
    facts = "VIN, year, make, model, trim and body" if demo else "VIN, year, make, model, trim, body, mileage and asking price"
    real = [f"{facts} (real listing)",
            f"Price and photo-count comparables: {row.get('market_n') or 0} similar real listings"]
    simulated = ["Purchase, repair, photo and listing dates", "Search views, listing views, leads and test drives",
                 "Photo angles, blur and lighting", "Expected days (model trained on the simulated sales history)"]
    edited_text = inp["listing"]["description"] != inp["original"]["description"]
    if demo:
        what = "Mileage, asking price and photo set" if edited_text else "Mileage, asking price, description and photo set"
        simulated.append(f"{what}: the team's demo listing for the Stage 2 deck, not the source data")
    elif sim["photo_count"]:
        simulated.append("Photo count")
    else:
        real.append("Photo count (real listing)")
    if edited_text:
        real.append("Description text: as edited in this demo")
    elif not demo:
        if sim["description"]:
            simulated.append("Description text (written by the simulator from the car's real features)")
        else:
            real.append("Description text (real listing)")
    if row.get("vin_decoded"):
        real.append("Features from the NHTSA vPIC VIN decode")
    real.append(f"Description-length comparables: {row.get('words_n') or 0} real descriptions")
    return {"real": real, "simulated": simulated, "source": build.get("source"), "region": (build.get("region") or {}).get("name"),
            "dealer": "Demo Motors (fictional)"}


def car_detail(con: sqlite3.Connection, stock_id: str) -> dict:
    with db.write_lock():
        diag, inp = engine.diagnosis(con, stock_id)
        h = engine.inputs_hash(inp)
        # During a live edit, drafts come from the cache or the template so the card stays fast.
        fix_rows = fixes.ensure(con, inp["car"], diag, h, model_call=not inp["edited"])
    params = engine.sim_params(con)
    for f in fix_rows:
        if f["status"] in ("approved", "edited"):
            f["followup"] = followup.simulate(inp, diag, f["type"], params)
    row, original, listing = inp["row"], inp["original"], inp["listing"]
    edits = [dict(r) for r in con.execute("""SELECT field, old_value, new_value, created_at FROM listing_edits
                                              WHERE stock_id = ? ORDER BY edit_id""", (str(stock_id),))]
    listing_out = {
        "description": listing["description"], "original_description": original["description"],
        "price": listing["price"], "original_price": original["price"],
        "listed_on": listing["listed_on"], "original_listed_on": original["listed_on"],
        "acquired_on": row["acquired_on"], "options": json.loads(row.get("options_json") or "[]"),
        "features": inp["car"]["features"], "photos": listing["photos"],
        # synonyms for the edit drawer's live "listed / not listed" chips (same list as the backend check)
        "feature_synonyms": {f: vocabulary()["features"].get(f, {}).get("synonyms", []) for f in inp["car"]["features"]},
    }
    simulated = list(diag["simulated_fields"]) + ["listing.photos.angle", "listing.photos.blur",
                                                  "listing.photos.lighting", "listing.listed_on", "listing.acquired_on"]
    if inp["sim_flags"]["description"]:
        simulated.append("listing.description")
    if inp["sim_flags"].get("demo_listing"):
        simulated += ["listing.price", "listing.mileage"]
    return {"stock_id": str(stock_id), "is_hero": bool(row.get("is_hero")), "listing": listing_out, "diagnosis": diag,
            "fixes": fix_rows, "edited": inp["edited"], "edits": edits, "vin_decode": _vin_decode(con, row.get("vin")),
            "provenance": _provenance(con, inp), "simulated_fields": simulated}


@router.get("/cars/{stock_id}", response_model=schemas.CarDetail)
def get_car(stock_id: str, con: sqlite3.Connection = Depends(get_con)):
    """Car facts + diagnosis + drafted fixes: one call renders the whole card."""
    return car_detail(con, stock_id)


@router.get("/cars/{stock_id}/peers/prices", response_model=schemas.PeerPrices)
def peer_prices(stock_id: str, con: sqlite3.Connection = Depends(get_con)):
    """Prices of comparable listings for the strip chart. Prices only: never a suggested price."""
    with db.write_lock():
        diag, inp = engine.diagnosis(con, stock_id)
    row = inp["row"]
    pp = diag["evidence"]["price_position"]
    return {"stock_id": str(stock_id), "car_price": inp["car"]["price"],
            "prices": json.loads(row.get("peer_prices_json") or "[]"), "n": row.get("market_n") or 0,
            "median": row.get("price_median"), "level": row.get("market_level"),
            "pct_vs_peers": pp.get("pct_vs_peers"), "note": pp["note"]}


# --- demo edits -----------------------------------------------------------------------------------

@router.post("/cars/{stock_id}/edit", response_model=schemas.EditResponse,
             responses={422: {"model": schemas.ErrorResponse}})
def edit_car(stock_id: str, body: schemas.EditRequest, con: sqlite3.Connection = Depends(get_con)):
    """Demo edit (photos, description, price or listing date), then re-diagnose. Returns before/after/diff."""
    with db.write_lock():
        out = engine.apply_edit(con, stock_id, body.model_dump(exclude_none=True))
    out["simulated_fields"] = out["after"]["simulated_fields"]
    return out


@router.post("/cars/{stock_id}/reset", response_model=schemas.ResetResponse)
def reset_car(stock_id: str, con: sqlite3.Connection = Depends(get_con)):
    """Restore one car's original listing (and clear its fix decisions)."""
    with db.write_lock():
        diag = engine.reset_car(con, stock_id)
    return {"ok": True, "cars_reset": 1, "diagnosis": diag}


# --- Ask LotLens and photo audit (Stretch) ------------------------------------------------------------

@router.post("/cars/{stock_id}/ask", response_model=schemas.AskResponse)
def ask(stock_id: str, body: schemas.AskRequest, con: sqlite3.Connection = Depends(get_con)):
    """Ask LotLens: answers only from this car's diagnosis JSON; refuses price advice."""
    with db.write_lock():
        diag, inp = engine.diagnosis(con, stock_id)
        fix_rows = fixes.ensure(con, inp["car"], diag, engine.inputs_hash(inp), model_call=False)
        return chat.ask(con, body.question, diag, fix_rows)


@router.post("/cars/{stock_id}/photos", response_model=schemas.PhotoAudit,
             responses={400: {"model": schemas.ErrorResponse}, 503: {"model": schemas.ErrorResponse}})
async def upload_photo(stock_id: str, file: UploadFile = File(...), con: sqlite3.Connection = Depends(get_con)):
    """Upload one JPEG/PNG (at most 5 MB) for a hero car and get the vision audit (cached)."""
    inp = engine.car_inputs(con, stock_id)
    if not inp["row"].get("is_hero"):
        raise HTTPException(400, "Photo upload is available for the 10 hero cars only.")
    data = await file.read(photo_audit.MAX_BYTES + 1)
    if len(data) > photo_audit.MAX_BYTES:
        raise HTTPException(400, "Photo is larger than 5 MB.")
    kind = photo_audit.image_kind(data)
    if kind is None:
        raise HTTPException(400, "Only JPEG or PNG photos are accepted.")
    with db.write_lock():
        audit, source = photo_audit.audit(con, data, kind)
    if audit is None:
        raise photo_audit.Unavailable()
    return {"stock_id": str(stock_id), "audit": audit, "source": source}
