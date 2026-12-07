"""Evaluation results: every number on the Evaluation page comes from docs/evaluation_results.json."""
from __future__ import annotations

import json

from fastapi import APIRouter, HTTPException

from .. import config, schemas

router = APIRouter(prefix="/api", tags=["evaluation"])


def load_results() -> dict | None:
    if not config.EVALUATION_JSON.exists():
        return None
    return json.loads(config.EVALUATION_JSON.read_text(encoding="utf-8"))


@router.get("/evaluation", response_model=schemas.Loose, responses={404: {"model": schemas.ErrorResponse}})
def evaluation():
    """Contents of docs/evaluation_results.json, written by ml/evaluate.py (never typed by hand)."""
    results = load_results()
    if results is None:
        raise HTTPException(404, "docs/evaluation_results.json not found. Run: make eval")
    return results
