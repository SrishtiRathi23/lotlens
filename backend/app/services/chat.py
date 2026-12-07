"""Ask LotLens (Stretch S1): answers only from the selected car's diagnosis JSON.

With a Gemini key the T5 prompt writes the answer (cached, post-checked); without one, or if
the answer fails the checks, a deterministic answer is built from the same JSON. Price
questions always get the same reply: LotLens does not set prices, here is the price position.
"""
from __future__ import annotations

import json
import re
import sqlite3

from . import llm

NOT_IN_DATA = "I don't have that in this car's data."
PRICE_Q = re.compile(r"\b(prices?|pricing|priced|discounts?|cheaper|msrp|mark ?down|markdown)\b|"
                     r"\bwhat should (we|i) (ask|charge|list)\b|\bhow much (should|to|do) (we |i )?(ask|charge|sell|list)",
                     re.IGNORECASE)
# A chat answer may quote the price position and the cost of extra days, nothing that sets a price.
PRICE_ADVICE = re.compile(r"\b(lower|reduce|drop|cut|raise|increase|set|change)\b[^.]{0,30}\bprice\b|"
                          r"\bprice\b[^.]{0,20}\b(to|at)\s*\$|\bsuggest(ed)? price\b|\brecommend(ed)? price\b|"
                          r"\bdiscount\b", re.IGNORECASE)


def price_reply(diag: dict) -> tuple[str, list[str]]:
    pp = diag["evidence"]["price_position"]
    if pp.get("pct_vs_peers") is None:
        return ("LotLens doesn't set prices. There are not enough comparable cars to show a price position for "
                "this car.", ["evidence.price_position.status"])
    pct = pp["pct_vs_peers"]
    where = "level with" if pct == 0 else f"{abs(pct):.1f}% {'below' if pct < 0 else 'above'}"
    return (f"LotLens doesn't set prices; price position is {where} similar cars "
            f"(median of {pp['peer_n']} comparables). The price decision stays with the manager.",
            ["evidence.price_position.pct_vs_peers", "evidence.price_position.peer_n"])


def _step_line(s: dict) -> str:
    if s.get("value") is None:
        return f"Step {s['n']} ({s['question']}): {s['status'].replace('_', ' ')}."
    return f"Step {s['n']} ({s['question']}): {s['value']:,} vs {s.get('peer', 0):,} {s.get('unit', '')} for similar cars."


def template_answer(question: str, diag: dict, fixes: list[dict]) -> tuple[str, list[str]]:
    q = question.lower()
    ev = diag["evidence"]
    if PRICE_Q.search(q):
        return price_reply(diag)
    if re.search(r"photo|picture|image|shoot", q):
        pq = ev["photo_quality"]
        missing = pq.get("missing_angles") or []
        text = f"Photo quality is {pq['status'].replace('_', ' ')}: {pq.get('reason', '')}"
        if missing:
            text += f" Shoot first: {', '.join(missing[:3])}."
        if not pq.get("main_photo_ok"):
            text += f" {pq.get('main_photo_note')}."
        return text, ["evidence.photo_quality"]
    if re.search(r"descri|feature|text|words|awd|sunroof|carplay|listing", q):
        lc = ev["listing_completeness"]
        missing = lc.get("missing_features") or []
        text = f"Listing completeness is {lc['status']}: {lc.get('reason', '')}"
        if missing:
            text += f" Not mentioned: {', '.join(missing)}."
        return text, ["evidence.listing_completeness"]
    if re.search(r"repair|recon|service|live|slow|late listing|timing|photos? take", q):
        t = ev["timing"]
        return f"Timing is {t['status']}: {t.get('reason', '')}", ["evidence.timing", "timeline"]
    if re.search(r"lead|call|contact|reach", q):
        return _step_line(diag["steps"][3]), ["steps[3]"]
    if re.search(r"view|search|seen|click", q):
        return f"{_step_line(diag['steps'][1])} {_step_line(diag['steps'][2])}", ["steps[1]", "steps[2]"]
    if re.search(r"confiden|sure|trust|certain", q):
        c = diag["confidence"]
        parts = ", ".join(f"{k.replace('_', ' ')} {v:.2f}" for k, v in c["parts"].items())
        return f"Confidence is {c['label']} ({c['score']:.2f}): {parts}.", ["confidence"]
    if re.search(r"\b(first|fix|fixes|team|next|action|to do|should we do)\b", q):
        open_fixes = [f for f in fixes if f["status"] in ("proposed", "edited", "approved")]
        if not open_fixes:
            return (f"{diag['verdict']['text']} There is no drafted fix for this car.", ["verdict.text"])
        f = open_fixes[0]
        return (f"Start with \"{f['title']}\" for the {f['team']}: it targets Step {f['details'].get('step')}, "
                f"the main problem." if f['details'].get('step') == diag['verdict']['main_step']
                else f"Start with \"{f['title']}\" for the {f['team']}.", ["verdict.main_step", "fixes"])
    if re.search(r"why|aging|ageing|problem|wrong|stuck|cause|explain|late", q):
        text = f"#{diag['stock_id']} is {diag['age_days']} days old vs {diag['expected_days']} expected. {diag['verdict']['text']}"
        sec = diag["verdict"]["secondary"]
        if sec:
            text += " Secondary: " + " ".join(s["text"] for s in sec)
        return text, ["age_days", "expected_days", "verdict.text", "verdict.secondary"]
    if re.search(r"expect|days|age|old|cost|extra", q):
        return (f"{diag['age_days']} days on the lot vs {diag['expected_days']} expected: {diag['extra_days']} extra days, "
                f"about ${diag['cost_of_extra_days']:,} in holding cost.",
                ["age_days", "expected_days", "extra_days", "cost_of_extra_days"])
    return NOT_IN_DATA, []


def _answer_ok(text: str, diag: dict) -> bool:
    """Reject model answers that give price advice or quote any dollar figure other than holding costs."""
    if not text.strip() or len(text.split()) > 120 or PRICE_ADVICE.search(text):
        return False
    cleaned = text.replace(f"${diag['cost_of_extra_days']:,}", "")
    for item in diag["verdict"]["secondary"]:
        if item.get("cost") is not None:
            cleaned = cleaned.replace(f"${item['cost']:,}", "")
    return not re.search(r"\$\s?\d|\bfinanc|\bapr\b|\bper month\b", cleaned, re.IGNORECASE)


def ask(con: sqlite3.Connection, question: str, diag: dict, fixes: list[dict]) -> dict:
    question = (question or "").strip()[:500]
    if not question:
        return {"answer": "Ask a question about this car.", "cited_fields": [], "source": "template"}
    if PRICE_Q.search(question):                     # price questions never reach the model
        answer, cited = price_reply(diag)
        return {"answer": answer, "cited_fields": cited, "source": "template", "refused_price": True}
    slim = {k: diag[k] for k in ("stock_id", "car", "status", "age_days", "expected_days", "extra_days",
                                 "cost_of_extra_days", "timeline", "steps", "verdict", "confidence", "evidence")}
    payload = {"diagnosis": slim, "question": question}
    user_text = f"<diagnosis>{json.dumps(slim, sort_keys=True)}</diagnosis>\n<question>{question}</question>"
    response, source = llm.call(con, "chat", payload, user_text, llm.ChatAnswer)
    if response is not None and _answer_ok(response.get("answer", ""), diag):
        return {"answer": response["answer"], "cited_fields": response.get("cited_fields", []), "source": "gemini"}
    answer, cited = template_answer(question, diag, fixes)
    return {"answer": answer, "cited_fields": cited, "source": "template"}
