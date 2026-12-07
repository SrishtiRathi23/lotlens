"""Admin reset: restore every demo edit and fix decision. Protected by the ADMIN_TOKEN header."""
from __future__ import annotations

import hmac
import sqlite3

from fastapi import APIRouter, Depends, Header, HTTPException

from .. import config, db, schemas
from ..services import engine
from .deps import get_con

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.post("/reset", response_model=schemas.ResetResponse, responses={401: {"model": schemas.ErrorResponse}})
def reset_all(x_admin_token: str = Header(default="", alias="X-Admin-Token"),
              con: sqlite3.Connection = Depends(get_con)):
    """Send the token in the X-Admin-Token header."""
    if not hmac.compare_digest(x_admin_token.encode(), config.ADMIN_TOKEN.encode()):
        raise HTTPException(401, "Wrong or missing admin token.")
    with db.write_lock():
        n = engine.reset_all(con)
    return {"ok": True, "cars_reset": n}
