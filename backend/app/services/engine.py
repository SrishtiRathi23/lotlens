"""Glue between the app database and the pure diagnosis code in app/core.

    car_inputs(con, id)  -> everything diagnose() needs, with any demo edit applied
    diagnosis(con, id)   -> the PRD section 9 object (cached in the runtime `diagnoses` table)
    apply_edit(...)      -> demo edit (flow C): store it, re-diagnose, return before/after/diff
    reset_car(...)       -> restore one car's original listing

A demo edit never touches the committed data: it is stored in `listing_state` in the
writable runtime copy, and the car's funnel is re-simulated with the edited listing
(core/counterfactual.py). Reset deletes the edit, so the original diagnosis comes back.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import date, datetime
from functools import lru_cache

from .. import config, db
from ..core import counterfactual as cf
from ..core.diagnoser import IST, diagnose
from ..core.simkernel import load_params
from ..db import meta

STATUS_WORDS = {
    "ok": "OK", "weak": "Weak", "poor": "Poor", "failing": "Failing", "not_reached": "Not reached",
    "insufficient": "Not enough evidence", "slow": "Slow", "in_line": "In line", "above": "Above market",
    "well_above": "Well above", "below": "Below market",
}
EVIDENCE_NAMES = {"listing_completeness": "Listing completeness", "photo_quality": "Photo quality",
                  "price_position": "Price position", "timing": "Timing"}
CAR_STATUS_WORDS = {"late": "Late", "at_risk": "At risk", "on_track": "On track", "sold": "Sold", "unknown": "Unknown"}


class NotFound(Exception):
    pass


class InvalidEdit(Exception):
    pass


# --- reference data --------------------------------------------------------------------------

@lru_cache(maxsize=1)
def _params_from_file() -> dict:
    return load_params()


def sim_params(con: sqlite3.Connection) -> dict:
    """Simulator parameters stored in the app DB at export time (falls back to the YAML file)."""
    return meta(con, "sim_params") or _params_from_file()


def as_of(con: sqlite3.Connection) -> date:
    """The data's "today" (the simulator's last day), not the server clock."""
    return date.fromisoformat(meta(con, "as_of") or sim_params(con)["today"])


def _d(value) -> date | None:
    return date.fromisoformat(value) if value else None


def base_row(con: sqlite3.Connection, stock_id: str) -> dict:
    row = con.execute(
        """SELECT v.*, p.*, e.acquired_on, e.recon_start, e.recon_end, e.photographed_on, e.listed_on, e.sold_on,
                  t.live_days AS f_live_days, t.srp_views AS f_srp, t.vdp_views AS f_vdp, t.leads AS f_leads,
                  t.test_drives AS f_td, pr.expected_days
           FROM vehicles v
           JOIN peer_stats p ON p.stock_id = v.stock_id
           JOIN sim_events e ON e.stock_id = v.stock_id
           LEFT JOIN sim_funnel_totals t ON t.stock_id = v.stock_id
           LEFT JOIN predictions pr ON pr.stock_id = v.stock_id
           WHERE v.stock_id = ?""", (str(stock_id),)).fetchone()
    if row is None:
        raise NotFound(stock_id)
    out = dict(row)
    # descriptions are stored zlib-compressed in the app DB to keep the file small
    out["description"] = db.unpack_text(out.pop("description_z", None))
    return out


def photos(con: sqlite3.Connection, stock_id: str) -> list[dict]:
    # photo ids are "<stock>-<position>" (for example 4521-03), so they are derived, not stored
    rows = con.execute("""SELECT stock_id || '-' || printf('%02d', position) AS photo_id, position, angle_label, caption,
                                 blur, lighting, is_active, path, sim_flag
                          FROM photos WHERE stock_id = ? ORDER BY position""", (str(stock_id),)).fetchall()
    return [{"photo_id": r["photo_id"], "position": r["position"], "angle": r["angle_label"], "caption": r["caption"],
             "blur": r["blur"], "lighting": r["lighting"], "is_active": bool(r["is_active"]), "path": r["path"],
             "sim_flag": bool(r["sim_flag"])} for r in rows]


def listing_state(con: sqlite3.Connection, stock_id: str) -> dict | None:
    row = con.execute("SELECT * FROM listing_state WHERE stock_id = ?", (str(stock_id),)).fetchone()
    return dict(row) if row else None


# --- inputs ----------------------------------------------------------------------------------

def _peers(row: dict) -> dict:
    funnel = None
    if row.get("funnel_level") is not None:
        funnel = {"level": row["funnel_level"], "n": row["funnel_n"], "srp_per_day": row["srp_per_day"],
                  "ctr": row["ctr"], "lead_rate": row["lead_rate"], "td_rate": row["td_rate"],
                  "srp_total": row["srp_total"], "ttl": row["ttl"], "repair_days": row["peer_repair_days"],
                  "photo_days": row["peer_photo_days"]}
    market = {"level": row["market_level"], "n": row["market_n"] or 0, "price_median": row["price_median"],
              "photo_median": row["photo_median"], "supply_n": row["supply_n"], "high_supply": row["high_supply"]}
    words = {"level": row["words_level"], "n": row["words_n"] or 0, "median": row["words_median"]}
    return {"funnel": funnel, "market": market, "words": words}


def _original_listing(row: dict, photo_list: list[dict]) -> dict:
    return {"description": row["description"], "price": row["price"], "photos": photo_list,
            "listed_on": row["listed_on"]}


def _edited_listing(original: dict, state: dict | None) -> dict:
    if not state:
        return original
    out = dict(original)
    if state.get("description") is not None:
        out["description"] = state["description"]
    if state.get("price") is not None:
        out["price"] = int(state["price"])
    if state.get("listed_on") is not None:
        out["listed_on"] = state["listed_on"]
    if state.get("photos_active_json") is not None:
        active = set(json.loads(state["photos_active_json"]))
        out["photos"] = [{**p, "is_active": p["photo_id"] in active} for p in original["photos"]]
    return out


def _timeline(row: dict, listed_on: str | None) -> dict:
    """Event dates; an edited listing date moves photos and listing (repair must be done by then)."""
    tl = {"acquired_on": _d(row["acquired_on"]), "recon_start": _d(row["recon_start"]),
          "recon_end": _d(row["recon_end"]), "photographed_on": _d(row["photographed_on"]),
          "listed_on": _d(row["listed_on"]), "sold_on": _d(row["sold_on"])}
    if listed_on != row["listed_on"]:
        new = _d(listed_on)
        tl["listed_on"] = tl["photographed_on"] = new
        if new is not None and (tl["recon_end"] is None or tl["recon_end"] > new):
            tl["recon_end"] = new
    return tl


def _live_days(tl: dict, today: date) -> int:
    if tl["listed_on"] is None or tl["listed_on"] > today:
        return 0
    return max(0, ((tl["sold_on"] or today) - tl["listed_on"]).days)


def car_inputs(con: sqlite3.Connection, stock_id: str) -> dict:
    row = base_row(con, stock_id)
    params = sim_params(con)
    today = as_of(con)
    photo_list = photos(con, stock_id)
    original = _original_listing(row, photo_list)
    state = listing_state(con, stock_id)
    listing = _edited_listing(original, state)
    features = json.loads(row["features_json"] or "[]")
    peers = _peers(row)
    tl = _timeline(row, listing["listed_on"])

    funnel = None
    if row["f_live_days"] is not None or tl["listed_on"] is not None:
        funnel = {"srp": int(row["f_srp"] or 0), "vdp": int(row["f_vdp"] or 0),
                  "leads": int(row["f_leads"] or 0), "test_drives": int(row["f_td"] or 0)}
    if state and funnel is not None:
        # Re-simulate the funnel for the edited listing (labelled Simulated, like the original).
        thresholds = params["thresholds"]
        old_faults = cf.listing_faults(original, features, peers["market"], thresholds)
        new_faults = cf.listing_faults(listing, features, peers["market"], thresholds)
        old_tl = _timeline(row, row["listed_on"])
        funnel = cf.counterfactual_funnel(funnel, _live_days(old_tl, today), _live_days(tl, today),
                                          old_faults, new_faults, peers["funnel"], params)

    car = {k: row.get(k) for k in ("stock_id", "year", "make", "model", "trim", "mileage", "vin", "body",
                                    "colour", "drivetrain")}
    car.update({"price": listing["price"], "description": listing["description"], "features": features,
                "photos": listing["photos"]})
    # The deck car (#4521) uses the team's demo listing: not source data, so it is labelled like simulated data.
    demo = bool(row.get("demo_listing"))
    sim_flags = {"description": (bool(row.get("sim_description")) or demo)
                 and not (state and state.get("description") is not None),
                 "photo_count": bool(row.get("sim_photo_count")) or demo, "demo_listing": demo}
    return {
        "row": row, "car": car, "timeline": tl, "funnel": funnel, "peers": peers,
        "expected_days": row["expected_days"], "as_of": today, "sim_flags": sim_flags,
        "pinned_fields": json.loads(row.get("pinned_fields_json") or "[]"), "edited": bool(state),
        "original": original, "listing": listing,
    }


def inputs_hash(inp: dict) -> str:
    payload = {
        "car": {k: v for k, v in inp["car"].items() if k != "photos"},
        "photos": [(p["photo_id"], p["is_active"]) for p in inp["car"]["photos"]],
        "timeline": {k: v.isoformat() if v else None for k, v in inp["timeline"].items()},
        "funnel": inp["funnel"], "peers": inp["peers"], "expected": inp["expected_days"],
        "as_of": inp["as_of"].isoformat(), "holding": config.HOLDING_COST_PER_DAY,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


# --- diagnosis ---------------------------------------------------------------------------------

def run_diagnosis(inp: dict) -> dict:
    return diagnose(inp["car"], inp["timeline"], inp["funnel"], inp["peers"], inp["expected_days"], inp["as_of"],
                    holding_cost=config.HOLDING_COST_PER_DAY, sim_flags=inp["sim_flags"],
                    pinned_fields=inp["pinned_fields"])


def diagnosis(con: sqlite3.Connection, stock_id: str) -> tuple[dict, dict]:
    """(diagnosis, inputs). Reuses the stored diagnosis when its inputs have not changed."""
    inp = car_inputs(con, stock_id)
    h = inputs_hash(inp)
    row = con.execute("SELECT diagnosis_json, inputs_hash FROM diagnoses WHERE stock_id = ?",
                      (str(stock_id),)).fetchone()
    if row and row["inputs_hash"] == h:
        return json.loads(row["diagnosis_json"]), inp
    diag = run_diagnosis(inp)
    con.execute("INSERT OR REPLACE INTO diagnoses (stock_id, computed_at, diagnosis_json, inputs_hash) VALUES (?, ?, ?, ?)",
                (str(stock_id), diag["computed_at"], json.dumps(diag), h))
    update_lot_index(con, diag, inp)
    con.commit()
    return diag, inp


def lot_index_row(diag: dict, inp: dict) -> dict:
    """One line of the late-car list (kept in `lot_index` so the list never recomputes 1,500 cars)."""
    car = inp["car"]
    return {
        "stock_id": diag["stock_id"], "year": car["year"], "make": car["make"], "model": car["model"],
        "trim": car["trim"], "body": car["body"], "colour": car["colour"], "price": car["price"],
        "is_hero": int(inp["row"].get("is_hero") or 0), "status": diag["status"], "age_days": diag["age_days"],
        "expected_days": diag["expected_days"], "extra_days": diag["extra_days"],
        "cost_of_extra_days": diag["cost_of_extra_days"], "main_step": diag["verdict"]["main_step"],
        "verdict_label": diag["verdict"]["label"], "confidence_label": diag["confidence"]["label"],
        "confidence_score": diag["confidence"]["score"],
        "secondary_steps": json.dumps([s["step"] for s in diag["verdict"]["secondary"]]),
        "vin": car.get("vin"), "headline": headline(diag),
    }


def headline(diag: dict) -> str:
    """The list's one-line main issue: the verdict without its "Main problem: Step n (...)" prefix."""
    text = diag["verdict"]["text"]
    if diag["verdict"]["main_step"] is not None and "). " in text:
        return text.split("). ", 1)[1]
    return text


LOT_INDEX_COLUMNS = ["stock_id", "year", "make", "model", "trim", "body", "colour", "price", "is_hero", "status",
                     "age_days", "expected_days", "extra_days", "cost_of_extra_days", "main_step", "verdict_label",
                     "confidence_label", "confidence_score", "secondary_steps", "vin", "headline"]


def update_lot_index(con: sqlite3.Connection, diag: dict, inp: dict) -> None:
    r = lot_index_row(diag, inp)
    cols = ", ".join(LOT_INDEX_COLUMNS)
    marks = ", ".join("?" for _ in LOT_INDEX_COLUMNS)
    updates = ", ".join(f"{c} = excluded.{c}" for c in LOT_INDEX_COLUMNS[1:])
    con.execute(f"INSERT INTO lot_index ({cols}) VALUES ({marks}) ON CONFLICT(stock_id) DO UPDATE SET {updates}",
                [r[c] for c in LOT_INDEX_COLUMNS])


# --- demo edits (flow C) -------------------------------------------------------------------------

def _now() -> str:
    return datetime.now(IST).replace(microsecond=0).isoformat()


def audit(con: sqlite3.Connection, stock_id: str | None, event: str, detail: dict) -> None:
    con.execute("INSERT INTO audit_log (created_at, stock_id, event, detail_json) VALUES (?, ?, ?, ?)",
                (_now(), stock_id, event, json.dumps(detail, default=str)))


def validate_edit(inp: dict, edit: dict) -> dict:
    """Return the normalised changes, or raise InvalidEdit (HTTP 422)."""
    changes: dict = {}
    if edit.get("price") is not None:
        price = edit["price"]
        if not isinstance(price, (int, float)) or price <= 0:
            raise InvalidEdit("Price must be a positive number.")
        if price > 1_000_000:
            raise InvalidEdit("Price is not realistic for a used car.")
        changes["price"] = int(round(price))
    if edit.get("description") is not None:
        text = str(edit["description"]).strip()
        if not text:
            raise InvalidEdit("Description cannot be empty.")
        if len(text) > 5000:
            raise InvalidEdit("Description is too long (5,000 characters at most).")
        changes["description"] = text
    if edit.get("listed_on") is not None:
        try:
            new = date.fromisoformat(str(edit["listed_on"]))
        except ValueError as exc:
            raise InvalidEdit("Listing date must be YYYY-MM-DD.") from exc
        acquired, today = inp["timeline"]["acquired_on"], inp["as_of"]
        sold = inp["timeline"]["sold_on"]
        if new < acquired or new > (sold or today):
            raise InvalidEdit(f"Listing date must be between {acquired.isoformat()} and {(sold or today).isoformat()}.")
        changes["listed_on"] = new.isoformat()
    if edit.get("photos_active") is not None:
        ids = [str(x) for x in edit["photos_active"]]
        known = {p["photo_id"] for p in inp["car"]["photos"]}
        unknown = [x for x in ids if x not in known]
        if unknown:
            raise InvalidEdit(f"Unknown photo id: {unknown[0]}.")
        changes["photos_active"] = sorted(set(ids), key=lambda x: ids.index(x))
    if not changes:
        raise InvalidEdit("Nothing to change: send photos_active, description, price or listed_on.")
    return changes


def apply_edit(con: sqlite3.Connection, stock_id: str, edit: dict) -> dict:
    before, inp = diagnosis(con, stock_id)
    changes = validate_edit(inp, edit)
    state = listing_state(con, stock_id) or {}
    current = inp["listing"]
    old_active = [p["photo_id"] for p in current["photos"] if p["is_active"]]
    log = []
    if "price" in changes and changes["price"] != current["price"]:
        log.append(("price", current["price"], changes["price"]))
        state["price"] = changes["price"]
    if "description" in changes and changes["description"] != (current["description"] or ""):
        log.append(("description", current["description"], changes["description"]))
        state["description"] = changes["description"]
    if "listed_on" in changes and changes["listed_on"] != current["listed_on"]:
        log.append(("listed_on", current["listed_on"], changes["listed_on"]))
        state["listed_on"] = changes["listed_on"]
    if "photos_active" in changes and set(changes["photos_active"]) != set(old_active):
        log.append(("photos_active", json.dumps(old_active), json.dumps(changes["photos_active"])))
        state["photos_active_json"] = json.dumps(changes["photos_active"])
    if log:
        con.execute("""INSERT OR REPLACE INTO listing_state (stock_id, description, price, listed_on, photos_active_json,
                       updated_at) VALUES (?, ?, ?, ?, ?, ?)""",
                    (str(stock_id), state.get("description"), state.get("price"), state.get("listed_on"),
                     state.get("photos_active_json"), _now()))
        for field, old, new in log:
            con.execute("INSERT INTO listing_edits (stock_id, field, old_value, new_value, created_at) VALUES (?, ?, ?, ?, ?)",
                        (str(stock_id), field, None if old is None else str(old), str(new), _now()))
        audit(con, str(stock_id), "listing_edit", {"fields": [f for f, _, _ in log]})
        con.commit()
    after, _ = diagnosis(con, stock_id)
    return {"before": before, "after": after, "diff": diff(before, after), "changed_fields": [f for f, _, _ in log]}


def reset_car(con: sqlite3.Connection, stock_id: str, log_event: bool = True) -> dict:
    base_row(con, stock_id)  # 404 for unknown cars
    con.execute("DELETE FROM listing_state WHERE stock_id = ?", (str(stock_id),))
    con.execute("DELETE FROM listing_edits WHERE stock_id = ?", (str(stock_id),))
    con.execute("DELETE FROM fixes WHERE stock_id = ?", (str(stock_id),))
    con.execute("DELETE FROM diagnoses WHERE stock_id = ?", (str(stock_id),))
    if log_event:
        audit(con, str(stock_id), "reset_car", {})
    con.commit()
    diag, _ = diagnosis(con, stock_id)
    return diag


def reset_all(con: sqlite3.Connection) -> int:
    """Restore every demo edit and fix decision (the audit log keeps a record of the reset)."""
    edited = {r[0] for r in con.execute("SELECT stock_id FROM listing_state UNION SELECT stock_id FROM fixes")}
    for sid in edited:
        reset_car(con, sid, log_event=False)
    con.execute("DELETE FROM fixes")
    audit(con, None, "admin_reset", {"cars": sorted(edited)})
    con.commit()
    return len(edited)


# --- before/after diff -----------------------------------------------------------------------------

def _word(status: str | None, step: int | None = None) -> str:
    if status == "weak" and step == 1:
        return "Slow"
    return STATUS_WORDS.get(status or "", str(status))


def diff(before: dict, after: dict) -> list[dict]:
    """Human-readable list of what changed between two diagnoses (the diff banner)."""
    out: list[dict] = []
    for key, name in EVIDENCE_NAMES.items():
        a, b = before["evidence"][key], after["evidence"][key]
        if a.get("status") != b.get("status"):
            out.append({"kind": "evidence", "key": key,
                        "text": f"{name}: {_word(a.get('status'))} → {_word(b.get('status'))}"})
    mb, ma = before["verdict"]["main_step"], after["verdict"]["main_step"]
    if mb != ma:
        if ma is None:
            text = f"Main problem: Step {mb} no longer failing ({after['verdict']['label']})"
        elif mb is None:
            text = f"Main problem is now Step {ma} ({after['steps'][ma - 1]['question']})"
        else:
            text = f"Main problem moved from Step {mb} to Step {ma} ({after['steps'][ma - 1]['question']})"
        out.append({"kind": "verdict", "key": "main_step", "text": text})
    for sb, sa in zip(before["steps"], after["steps"]):
        if sb["status"] != sa["status"]:
            out.append({"kind": "step", "key": f"step_{sa['n']}",
                        "text": f"Step {sa['n']} ({sa['question']}): {_word(sb['status'], sb['n'])} → {_word(sa['status'], sa['n'])}"})
        elif sb.get("value") != sa.get("value") and sa.get("value") is not None:
            out.append({"kind": "metric", "key": f"step_{sa['n']}_value",
                        "text": f"Step {sa['n']} {sa.get('unit', '')}: {sb.get('value')} → {sa.get('value')}"})
    if before["confidence"]["label"] != after["confidence"]["label"]:
        out.append({"kind": "confidence", "key": "confidence",
                    "text": f"Confidence: {before['confidence']['label']} → {after['confidence']['label']}"})
    if before["status"] != after["status"]:
        out.append({"kind": "status", "key": "status",
                    "text": f"Car status: {CAR_STATUS_WORDS.get(before['status'])} → {CAR_STATUS_WORDS.get(after['status'])}"})
    return out
