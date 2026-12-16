"""Queen Wash API application (FastAPI).

Run:  python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
"""

from __future__ import annotations

import asyncio
import logging
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.api.body_limit import BodyLimitMiddleware
from app.api import errors
from app.api.routes import admin, analytics, auth, billing, customers, ingest, media, notifications, recognition, review, sources, visits
from app.api.ws import router as ws_router
from app.core import events
from app.core.config import PROJECT_DIR, get_settings
from app.core.db import dispose_engine, init_engine, session_scope
from app.core.logging import configure_logging
from app.realtime.hub import hub

log = logging.getLogger("app")


def migrate_database() -> None:
    """Apply Alembic migrations (creates the database on first run)."""
    from alembic import command
    from alembic.config import Config

    backend = Path(__file__).resolve().parent.parent
    cfg = Config(str(backend / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend / "migrations"))
    cfg.set_main_option("sqlalchemy.url", get_settings().resolved_database_url)
    command.upgrade(cfg, "head")


def _warm_models() -> None:
    try:
        from app.jobs.recognition_jobs import model_config
        from app.services.settings_service import SettingsService
        from app.vision.registry import registry

        with session_scope() as db:
            from app.models import Branch

            bid = db.query(Branch.id).order_by(Branch.id).limit(1).scalar()
            st = SettingsService(db, bid)
            if not st.get("recognition.enabled"):
                return
            cfg = model_config(st)
        registry.get(cfg)
        log.info("AI models loaded: %s", "ready" if registry.ready() else "NOT READY (see System Health)")
    except Exception:  # noqa: BLE001
        log.exception("model warm-up failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    configure_logging(s.log_level, s.log_json)
    problems = s.validate_for_runtime()
    if problems:
        raise RuntimeError("Configuration problems: " + "; ".join(problems))
    s.data_dir.mkdir(parents=True, exist_ok=True)
    init_engine()
    migrate_database()
    from app.bootstrap import bootstrap

    with session_scope() as db:
        bootstrap(db)

    events.subscribe(lambda topic, data, branch_id: hub.publish(topic, data, branch_id=branch_id))
    hub.bind_loop(asyncio.get_running_loop())

    from app.jobs.runner import get_runner

    runner = get_runner()
    runner.start()
    if s.vision_enabled:
        threading.Thread(target=_warm_models, name="qw-model-warmup", daemon=True).start()

    stop = asyncio.Event()
    sched_task = None
    if s.scheduler_enabled:
        from app.jobs.scheduler import run_forever

        sched_task = asyncio.create_task(run_forever(stop))
    log.info("Queen Wash started (%s)", s.environment)
    try:
        yield
    finally:
        stop.set()
        if sched_task:
            sched_task.cancel()
        from app.ingest.stream_manager import stream_manager

        stream_manager.stop_all()
        runner.shutdown()
        events.clear_subscribers()
        dispose_engine()
        log.info("Queen Wash stopped")


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Queen Wash API",
        version="1.0.0",
        description="Vehicle wash tracking: ANPR recognition, visits, billing, notifications.",
        lifespan=lifespan,
        docs_url="/api/docs" if not s.is_production else None,
        redoc_url=None,
        openapi_url="/api/openapi.json" if not s.is_production else None,
    )
    errors.install(app)
    app.add_middleware(BodyLimitMiddleware, upload_limit=(max(s.max_video_upload_mb, s.max_image_upload_mb) + 1) << 20)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=s.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Content-Type", "X-Requested-With", "Authorization", "X-API-Key"],
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        h = response.headers
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if not request.url.path.startswith("/api/docs"):
            h.setdefault(
                "Content-Security-Policy",
                "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; "
                "connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
            )
        if request.url.path.startswith("/api/") and "Cache-Control" not in h:
            h["Cache-Control"] = "no-store"
        if s.cookie_secure:
            h.setdefault("Strict-Transport-Security", "max-age=31536000")
        return response

    prefix = s.api_prefix
    for r in (auth, customers, visits, review, recognition, sources, media, billing, notifications, analytics, admin):
        app.include_router(r.router, prefix=prefix)
    app.include_router(ingest.router, prefix=prefix)
    app.include_router(ws_router, prefix=prefix)

    # Serve the built web app (frontend/dist) from the same origin when present.
    dist = PROJECT_DIR / "frontend" / "dist"
    if dist.exists():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"title": "Not found", "status": 404}, status_code=404, media_type="application/problem+json")
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
