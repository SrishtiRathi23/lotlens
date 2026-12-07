"""Fix decisions: a human approves, edits or dismisses every drafted fix (PRD rule 6)."""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException

from .. import db, schemas
from ..services import fixes
from .deps import get_con

router = APIRouter(prefix="/api", tags=["fixes"])


@router.post("/fixes/{fix_id}/decision", response_model=schemas.Fix,
             responses={404: {"model": schemas.ErrorResponse}, 422: {"model": schemas.ErrorResponse}})
def decide(fix_id: str, body: schemas.DecisionRequest, con: sqlite3.Connection = Depends(get_con)):
    """Approve, edit (with new text) or dismiss a drafted fix; the decision and its time go to the audit log."""
    try:
        with db.write_lock():
            return fixes.decide(con, fix_id, body.decision, body.text)
    except KeyError:
        raise HTTPException(404, f"Unknown fix {fix_id}") from None
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
