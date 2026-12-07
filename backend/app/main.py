"""LotLens API (FastAPI). Serves /api, the OpenAPI docs at /docs and the built React app at /.

    uvicorn app.main:app --app-dir backend --port 8000
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import config, db, schemas
from .api import admin, cars, evaluation, fixes
from .services import engine, llm

log = logging.getLogger("lotlens")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Copy the committed app DB to a writable place so demo edits never touch the original.
    db.prepare_runtime_db(config.APP_DB, config.RUNTIME_DB, fresh=True)
    with db.session() as con:
        n = llm.load_seed(con)
    log.info("runtime DB ready at %s (%d cached LLM responses); Gemini %s", config.RUNTIME_DB, n,
             "configured" if llm.available() else "not configured: template drafts")
    yield


app = FastAPI(
    title="LotLens API",
    version=config.APP_VERSION,
    description="Explains why a used car is aging past its expected days to sell. "
                "Evidence only: LotLens never sets or suggests a price. Simulated values are listed in "
                "`simulated_fields` in every response that contains them.",
    lifespan=lifespan,
)


# --- errors: short JSON messages, never a stack trace ---------------------------------------------

@app.exception_handler(engine.NotFound)
async def not_found(_: Request, exc: engine.NotFound):
    return JSONResponse(status_code=404, content={"detail": f"Unknown stock id {exc.args[0]}", "fallback": False})


@app.exception_handler(engine.InvalidEdit)
async def invalid_edit(_: Request, exc: engine.InvalidEdit):
    return JSONResponse(status_code=422, content={"detail": str(exc), "fallback": False})


@app.exception_handler(StarletteHTTPException)
async def http_error(_: Request, exc: StarletteHTTPException):
    return JSONResponse(status_code=exc.status_code,
                        content={"detail": exc.detail, "fallback": bool(getattr(exc, "fallback", False))})


@app.exception_handler(RequestValidationError)
async def bad_request(_: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
    return JSONResponse(status_code=422, content={"detail": f"Invalid request: {where} {first.get('msg', '')}".strip(),
                                                  "fallback": False})


@app.exception_handler(Exception)
async def server_error(_: Request, exc: Exception):
    log.exception("unhandled error: %s", exc)
    return JSONResponse(status_code=500, content={"detail": "Internal error.", "fallback": False})


# --- routes ----------------------------------------------------------------------------------------

@app.get("/api/health", response_model=schemas.Health, tags=["health"])
def health():
    """Liveness plus model and data versions (used by the deploy check)."""
    with db.session() as con:
        build = db.meta(con, "build", {}) or {}
        model = db.meta(con, "model", {}) or {}
        n = con.execute("SELECT COUNT(*) FROM vehicles").fetchone()[0]
        as_of = engine.as_of(con).isoformat()
    return {"status": "ok", "version": config.APP_VERSION, "data_as_of": as_of, "data_source": build.get("source"),
            "built_at": build.get("built_at"), "model": model.get("name"), "llm_configured": llm.available(),
            "llm_model": config.GEMINI_MODEL, "cars": n}


app.include_router(cars.router)
app.include_router(fixes.router)
app.include_router(evaluation.router)
app.include_router(admin.router)

if config.HERO_PHOTOS_DIR.exists():
    app.mount("/hero-photos", StaticFiles(directory=config.HERO_PHOTOS_DIR), name="hero-photos")

# --- the built React app (single URL, no CORS) -------------------------------------------------------

DIST = config.FRONTEND_DIST
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{full_path:path}", include_in_schema=False)
def spa(full_path: str):
    if full_path.startswith("api/"):
        raise HTTPException(404, "Not found")
    index = DIST / "index.html"
    if not index.exists():
        return JSONResponse({"detail": "Frontend not built. Run: make build (API docs at /docs)."}, status_code=404)
    target = (DIST / full_path).resolve()
    if full_path and target.is_file() and Path(DIST.resolve()) in target.parents:
        return FileResponse(target)
    return FileResponse(index)
