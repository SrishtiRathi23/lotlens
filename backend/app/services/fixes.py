"""Drafted fixes (PRD 3 "Fix", M7): the right fix for the right team, approved by a human.

    description_rewrite  Listing team   T1: Gemini (cached) or the PRD fallback template
    photo_checklist      Photo team     T2: template (missing angles from the 8-shot checklist)
    repair_alert         Service team   T3: template (repair and photo days vs peers)
    lead_followup        Lead team      template (step 5: leads not turning into test drives)

No fix ever touches the price. When the main problem is search visibility (step 2), the card
shows the price evidence and leaves the decision to the manager.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime

from ..core.constants import CHECKLIST_ANGLES, FAILING, WEAK
from ..core.diagnoser import IST
from ..core.features import features_in_text, strip_identity
from . import llm

TEAMS = {"description_rewrite": "Listing team", "photo_checklist": "Photo team",
         "repair_alert": "Service team", "lead_followup": "Lead team (BDC)"}
TITLES = {"description_rewrite": "Rewrite the description", "photo_checklist": "Shoot the missing photos",
          "repair_alert": "Repair-delay alert", "lead_followup": "Follow up open leads"}
STEP_OF = {"repair_alert": 1, "photo_checklist": 4, "description_rewrite": 4, "lead_followup": 5}

SHOT_TIPS = {
    "front three-quarter": "Stand at a front corner about two car lengths back, wheels turned slightly to the camera. Use it as the main photo.",
    "rear three-quarter": "Same distance from the opposite rear corner, whole car in frame.",
    "driver side profile": "Square to the driver side at door-handle height, clean background.",
    "front seats and dashboard": "From the open driver door, showing seats, dashboard and screen.",
    "odometer or instrument cluster": "Engine on, cluster lit, mileage readable.",
    "rear seats": "Open a rear door and shoot across the seat.",
    "cargo area": "Tailgate or trunk fully open, loose items removed.",
    "wheel or tyre close-up": "Front wheel turned slightly, wheel and tread filling the frame.",
}


def _now() -> str:
    return datetime.now(IST).replace(microsecond=0).isoformat()


def car_name(car: dict) -> str:
    return " ".join(str(x) for x in (car.get("year"), car.get("make"), car.get("model"), car.get("trim")) if x)


def needed(diag: dict) -> list[str]:
    """Which fixes this diagnosis calls for, the main problem's fixes first."""
    ev = diag["evidence"]
    steps = {s["n"]: s for s in diag["steps"]}
    out = []
    if steps[1]["status"] in (WEAK, FAILING) or ev["timing"].get("status") == "slow":
        out.append("repair_alert")
    photos = ev["photo_quality"]
    if photos.get("status") in ("weak", "poor") or (photos.get("count") and not photos.get("main_photo_ok")):
        out.append("photo_checklist")
    listing = ev["listing_completeness"]
    if listing.get("status") in ("weak", "poor") or listing.get("missing_features"):
        out.append("description_rewrite")
    if steps[5]["status"] in (WEAK, FAILING):
        out.append("lead_followup")
    main = diag["verdict"]["main_step"]
    return sorted(out, key=lambda t: (STEP_OF[t] != main, STEP_OF[t]))


# --- T1 description rewrite ---------------------------------------------------------------

def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+", text or "") if s.strip()]


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def fallback_description(car: dict, allowed: list[str], original: str | None) -> str:
    """PRD 8 fallback: "{year} {make} {model} {trim} with {mileage:,} miles. Features include ... ."

    The closing sentence is copied from the original listing only if it has no price, names no
    feature outside the allowed list and has no exclamation mark. Among those, the one naming the
    fewest features wins (the feature list above already names them), earliest first on ties.
    """
    head = f"{car_name(car)} with {int(car['mileage']):,} miles."
    parts = [head]
    if allowed:
        parts.append(f"Features include {_join(allowed)}.")
    identity = [str(car.get(k) or "") for k in ("year", "make", "model", "trim")]
    candidates = []
    for s in _sentences(original or ""):
        if "!" in s or len(s.split()) < 3 or len(s.split()) > 40:
            continue
        if llm.check_draft(s, allowed, identity):
            continue
        if s.lower().startswith(str(car.get("year", ""))):   # repeats the heading
            continue
        candidates.append(s)
    if candidates:
        s = min(candidates, key=lambda c: len(features_in_text(strip_identity(c, identity))))
        parts.append(s if s.endswith((".", "?")) else s + ".")
    return " ".join(parts)


def description_fix(con: sqlite3.Connection, car: dict, diag: dict, allowed_model_call=True) -> dict:
    allowed = list(car.get("features") or [])
    original = car.get("description") or ""
    missing = list(diag["evidence"]["listing_completeness"].get("missing_features") or [])
    facts = {k: car.get(k) for k in ("year", "make", "model", "trim", "mileage", "body", "colour", "drivetrain")}
    payload = {"car_facts": facts, "allowed_features": allowed, "missing_features": missing,
               "original_description": original}
    user_text = (f"<car_facts>{llm.as_json(facts)}</car_facts>\n"
                 f"<allowed_features>{llm.as_json(allowed)}</allowed_features>\n"
                 f"<missing_features>{llm.as_json(missing)}</missing_features>\n"
                 f"<original_description>{original}</original_description>")
    identity = [str(car.get(k) or "") for k in ("year", "make", "model", "trim")]
    response, source = (llm.call(con, "description", payload, user_text, llm.DescriptionDraft)
                        if allowed_model_call else (None, "no_key"))
    rejected = None
    if response is not None:
        problems = llm.check_draft(response.get("draft", ""), allowed, identity)
        if problems:
            rejected = {"draft": response.get("draft"), "problems": problems}
            llm.log.warning("T1 draft for #%s rejected by post-check: %s", car["stock_id"], problems)
            response = None
    if response is not None:
        text = response["draft"].strip()
        used = sorted(features_in_text(strip_identity(text, identity)) & set(allowed))
        tag = "Gemini draft (cached)" if source == "cache" else "Gemini draft"
        src = "gemini"
    else:
        text = fallback_description(car, allowed, original)
        used = sorted(features_in_text(strip_identity(text, identity)) & set(allowed))
        tag, src = "Template draft", "template"
    covered = [f for f in missing if f in used]
    return {
        "draft_text": text, "source": src,
        "details": {"tag": tag, "features_used": used, "missing_features": missing,
                    "missing_now_mentioned": covered, "allowed_features": allowed,
                    "llm_status": source, "post_check": "passed", "rejected_draft": rejected,
                    "word_count": len(text.split())},
    }


# --- T2, T3 and the lead follow-up (templates) --------------------------------------------------

def photo_fix(car: dict, diag: dict) -> dict:
    pq = diag["evidence"]["photo_quality"]
    active = sorted((p for p in car.get("photos", []) if p.get("is_active")), key=lambda p: p["position"])
    shots = []
    if active and not pq.get("main_photo_ok"):
        shots.append({"angle": CHECKLIST_ANGLES[0], "reason": pq.get("main_photo_note", "Main photo is weak"),
                      "tip": SHOT_TIPS[CHECKLIST_ANGLES[0]]})
    for angle in pq.get("missing_angles", []):
        if angle != CHECKLIST_ANGLES[0] or not shots:
            shots.append({"angle": angle, "reason": "Missing from the listing", "tip": SHOT_TIPS[angle]})
    for p in active:
        if p.get("blur") == "high" or p.get("lighting") == "dim":
            why = "blurry" if p.get("blur") == "high" else "too dark"
            if p.get("angle") in CHECKLIST_ANGLES and all(s["angle"] != p["angle"] for s in shots):
                shots.append({"angle": p["angle"], "reason": f"Retake: current photo is {why}",
                              "tip": SHOT_TIPS[p["angle"]]})
    lines = [f"Photo team: please shoot {len(shots)} photo{'s' if len(shots) != 1 else ''} for "
             f"#{car['stock_id']} {car_name(car)}."]
    if pq.get("peer_count"):
        lines.append(f"It has {pq['count']} photos online; similar cars have {pq['peer_count']}.")
    for i, s in enumerate(shots, 1):
        lines.append(f"{i}. {s['angle'].capitalize()}: {s['tip']} ({s['reason']}.)")
    return {"draft_text": "\n".join(lines), "source": "template",
            "details": {"tag": "Template", "shots": shots, "count": pq.get("count"), "peer_count": pq.get("peer_count")}}


def repair_fix(car: dict, diag: dict) -> dict:
    t = diag["timeline"]
    head = f"Service team: #{car['stock_id']} {car_name(car)}"
    if t.get("listed_on") is None:
        text = (f"{head} is still not live after {t.get('days_in_prep')} days "
                f"(similar cars go live in {t.get('peer_time_to_live')}). Repair has taken {t.get('repair_days')} days so far "
                f"(similar cars: {t.get('peer_repair_days')}). Please confirm the finish date so photos can be booked.")
    else:
        sec = next((s for s in diag["verdict"]["secondary"] if s["step"] == 1), None)
        extra = sec["extra_days"] if sec else max(0, (t.get("time_to_live") or 0) - (t.get("peer_time_to_live") or 0))
        cost = sec["cost"] if sec else 0
        text = (f"{head} spent {t.get('repair_days')} days in repair (similar cars: {t.get('peer_repair_days')}) and "
                f"{t.get('photo_days')} days waiting for photos (similar cars: {t.get('peer_photo_days')}). "
                f"It went live {extra} days later than similar cars, about ${cost:,} in holding cost. "
                f"Please note what held it up so the next car moves faster.")
    return {"draft_text": text, "source": "template", "details": {"tag": "Template"}}


def lead_fix(car: dict, diag: dict) -> dict:
    s5 = diag["steps"][4]
    text = (f"Lead team: #{car['stock_id']} {car_name(car)} has {s5.get('value')} test drives from "
            f"{diag['steps'][3].get('value')} leads; similar cars turn the same leads into about {s5.get('peer')}. "
            f"Please check reply times on its open leads and call back any lead without a reply in 24 hours.")
    return {"draft_text": text, "source": "template", "details": {"tag": "Template"}}


def draft(con: sqlite3.Connection, kind: str, car: dict, diag: dict, model_call: bool = True) -> dict:
    if kind == "description_rewrite":
        return description_fix(con, car, diag, model_call)
    if kind == "photo_checklist":
        return photo_fix(car, diag)
    if kind == "repair_alert":
        return repair_fix(car, diag)
    return lead_fix(car, diag)


# --- storage ---------------------------------------------------------------------------------

def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["details"] = json.loads(d.pop("details_json") or "{}")
    return d


def ensure(con: sqlite3.Connection, car: dict, diag: dict, inputs_hash: str, model_call: bool = True) -> list[dict]:
    """Create the drafts this diagnosis needs; keep human decisions; refresh stale proposals."""
    sid = str(car["stock_id"])
    wanted = needed(diag)
    existing = {r["type"]: _row(r) for r in con.execute("SELECT * FROM fixes WHERE stock_id = ?", (sid,))}
    for kind, fx in list(existing.items()):
        if fx["status"] != "proposed":
            continue                        # human decisions are never overwritten
        if kind not in wanted or fx["details"].get("inputs_hash") != inputs_hash:
            con.execute("DELETE FROM fixes WHERE fix_id = ?", (fx["fix_id"],))
            del existing[kind]
    for kind in wanted:
        if kind in existing:
            continue
        d = draft(con, kind, car, diag, model_call)
        details = {**d["details"], "inputs_hash": inputs_hash, "step": STEP_OF[kind]}
        con.execute("""INSERT OR REPLACE INTO fixes (fix_id, stock_id, type, title, team, draft_text, original_text, source,
                       details_json, status, decided_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'proposed', NULL, ?)""",
                    (f"{sid}-{kind}", sid, kind, TITLES[kind], TEAMS[kind], d["draft_text"], d["draft_text"], d["source"],
                     json.dumps(details), _now()))
    con.commit()
    rows = [_row(r) for r in con.execute("SELECT * FROM fixes WHERE stock_id = ?", (sid,))]
    order = {k: i for i, k in enumerate(wanted)}
    return sorted(rows, key=lambda f: order.get(f["type"], 99))


def decide(con: sqlite3.Connection, fix_id: str, decision: str, text: str | None) -> dict:
    row = con.execute("SELECT * FROM fixes WHERE fix_id = ?", (fix_id,)).fetchone()
    if row is None:
        raise KeyError(fix_id)
    status = {"approve": "approved", "edit": "edited", "dismiss": "dismissed"}[decision]
    new_text = row["draft_text"]
    if decision == "edit":
        new_text = (text or "").strip()
        if not new_text:
            raise ValueError("Edited text cannot be empty.")
    now = _now()
    con.execute("UPDATE fixes SET status = ?, draft_text = ?, decided_at = ? WHERE fix_id = ?",
                (status, new_text, now, fix_id))
    con.execute("INSERT INTO audit_log (created_at, stock_id, event, detail_json) VALUES (?, ?, ?, ?)",
                (now, row["stock_id"], f"fix_{status}", json.dumps({"fix_id": fix_id, "type": row["type"]})))
    con.commit()
    return _row(con.execute("SELECT * FROM fixes WHERE fix_id = ?", (fix_id,)).fetchone())
