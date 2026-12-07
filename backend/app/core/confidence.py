"""Confidence in a verdict (PRD 7.5).

confidence = mean(data_sufficiency, peer_quality, effect_strength, agreement), each 0-1.
Labels: High >= 0.75, Medium 0.50-0.74, Low < 0.50. The score is rounded to two decimals
before labelling so the number on screen and the label always agree.
"""
from __future__ import annotations

from .constants import FAIL_RATIO, INSUFFICIENT, NOT_REACHED, PEER_QUALITY, RELEVANT_CHECKS
from .evidence import points_at


def label_for(score: float) -> str:
    if score >= 0.75:
        return "High"
    if score >= 0.50:
        return "Medium"
    return "Low"


def effect_strength(ratio: float | None) -> float:
    """How far the ratio sits below 0.60: 0.60 -> 0.5, 0.30 or lower -> 1.0 (linear in between)."""
    if ratio is None:
        return 0.5
    value = 0.5 + 0.5 * (FAIL_RATIO - ratio) / 0.30
    return max(0.5, min(1.0, value))


def agreement(step_n: int, evidence: dict) -> float:
    """Share of the relevant evidence checks that point at this step (0.5 when none can say)."""
    votes = [points_at(name, evidence.get(name, {}), step_n) for name in RELEVANT_CHECKS.get(step_n, [])]
    votes = [v for v in votes if v is not None]
    if not votes:
        return 0.5
    return sum(votes) / len(votes)


def confidence(main_step: dict | None, steps: list[dict], evidence: dict, peer_level: int | None) -> dict:
    peer_quality = PEER_QUALITY.get(peer_level or 0, 0.0)
    if main_step is not None:
        parts = {
            "data_sufficiency": float(main_step.get("data_sufficiency", 1.0)),
            "peer_quality": peer_quality,
            "effect_strength": effect_strength(main_step.get("ratio")),
            "agreement": agreement(main_step["n"], evidence),
        }
    else:
        # No single broken step: confidence that the journey looks healthy given the data we have.
        judged = [s for s in steps if s["status"] != NOT_REACHED]
        sufficiency = [1.0 if s["status"] != INSUFFICIENT else float(s.get("data_sufficiency", 0.0)) for s in judged]
        parts = {
            "data_sufficiency": sum(sufficiency) / len(sufficiency) if sufficiency else 0.0,
            "peer_quality": peer_quality,
            "effect_strength": 0.5,
            "agreement": 0.5,
        }
    parts = {k: round(v, 2) for k, v in parts.items()}
    score = round(sum(parts.values()) / 4, 2)
    return {"label": label_for(score), "score": score, "parts": parts}
