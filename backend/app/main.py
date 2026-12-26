"""FastAPI application entrypoint serving /api endpoints and (in prod) React build."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
import logging
from pathlib import Path
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import ROOT_DIR, get_settings
from app.db.client import db_manager
from app.db.seed import seed_database
from app.monitoring import record_http_request
from app.routers import admin, chat, gtfs, health, monitoring, transit, user_auth, user_data
from app.services.automations import process_disruption_alerts, process_due_reminders

logger = logging.getLogger(__name__)


async def _automation_worker(db) -> None:
    """Periodic background worker for persistent journey reminders and disruption alerts."""
    while True:
        try:
            await process_due_reminders(db)
            await process_disruption_alerts(db)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.warning("Automation worker tick failed: %s", exc)
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Connect MongoDB Atlas via PyMongo AsyncMongoClient on startup if MONGODB_URI is set."""
    settings = get_settings()
    if settings.environment == "production":
        if not settings.auth_secret.strip():
            logger.warning("AUTH_SECRET is unset in production; ephemeral key will invalidate tokens on restart.")
        if not settings.admin_password.strip():
            logger.warning("ADMIN_PASSWORD is unset in production; master admin key login is disabled.")
    worker_task: asyncio.Task | None = None
    if settings.mongodb_uri:
        try:
            db = await db_manager.connect()
            if await db["stops"].count_documents({"city_id": "hyderabad"}) == 0:
                await seed_database(db)
            worker_task = asyncio.create_task(_automation_worker(db))
        except Exception as exc:
            logger.error("MongoDB startup connection failed: %s", exc)
    yield
    if worker_task is not None:
        worker_task.cancel()
        with suppress(asyncio.CancelledError):
            await worker_task
    await db_manager.close()


def create_app() -> FastAPI:
    """Build and configure FastAPI app."""
    settings = get_settings()
    app = FastAPI(
        title="HydraTransit AI API",
        description="Deterministic multi-modal Hyderabad transit planner with Gemini tool calling.",
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-Anon-Id"],
    )

    app.include_router(health.router)
    app.include_router(monitoring.router)
    app.include_router(transit.router)
    app.include_router(chat.router)
    app.include_router(user_auth.router)
    app.include_router(user_data.router)
    app.include_router(admin.router)
    app.include_router(gtfs.router)

    @app.middleware("http")
    async def prometheus_http_middleware(request: Request, call_next):
        path = request.url.path
        if not path.startswith("/api/"):
            return await call_next(request)
        t0 = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            route_path = getattr(route, "path", None) or "/api/_unmatched"
            record_http_request(request.method, route_path, status_code, time.perf_counter() - t0)

    # Serve compiled React frontend when present (Render single web service deployment)
    dist_dir = ROOT_DIR / "frontend" / "dist"
    if dist_dir.exists() and (dist_dir / "index.html").exists():
        assets_dir = dist_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def serve_spa(full_path: str):
            if full_path.startswith("api/"):
                from fastapi import HTTPException
                raise HTTPException(status_code=404, detail="API endpoint not found.")
            target = (dist_dir / full_path).resolve()
            if full_path and target.is_file() and str(target).startswith(str(dist_dir.resolve())):
                return FileResponse(str(target))
            return FileResponse(str(dist_dir / "index.html"))

    return app


app = create_app()
