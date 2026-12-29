"""Repozen FastAPI application factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException as StarletteHTTPException

from repozen import __version__
from repozen.api import ai as ai_routes
from repozen.api import auth as auth_routes
from repozen.api import findings as finding_routes
from repozen.api import integrations as integration_routes
from repozen.api import jobs as job_routes
from repozen.api import notifications as notification_routes
from repozen.api import reports as report_routes
from repozen.api import repositories as repository_routes
from repozen.api import scans as scan_routes
from repozen.api import workspaces as workspace_routes
from repozen.config import get_settings
from repozen.db import get_engine, init_engine
from repozen.errors import ApiError
from repozen.logging_setup import configure_logging, get_logger
from repozen.middleware import RequestContextMiddleware
from repozen.security import redact_text

logger = get_logger("repozen.app")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging()
    init_engine()
    if settings.auto_create_schema:
        from repozen import models  # noqa: F401  (register tables)
        from repozen.db import Base

        Base.metadata.create_all(bind=get_engine())
    if settings.seed_demo:
        from repozen.demo import seed_demo_workspace

        seed_demo_workspace()
    logger.info("Repozen API started", extra={"environment": settings.environment})
    yield
    logger.info("Repozen API stopped")


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    app = FastAPI(
        title="Repozen API",
        description="AI-assisted repository intelligence and application security platform.",
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if not settings.is_production else None,
        redoc_url=None,
        openapi_url="/openapi.json" if not settings.is_production else None,
    )
    app.add_middleware(RequestContextMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Request-ID", "Authorization"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )

    @app.exception_handler(ApiError)
    async def api_error_handler(_request: Request, exc: ApiError) -> JSONResponse:
        headers = {}
        if exc.status_code == 429:
            retry_after = exc.details.get("retry_after")
            if isinstance(retry_after, int):
                headers["Retry-After"] = str(retry_after)
        return JSONResponse(status_code=exc.status_code, content=exc.envelope(), headers=headers)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = []
        for error in exc.errors():
            details.append(
                {
                    "field": ".".join(str(part) for part in error.get("loc", [])[1:]),
                    "message": error.get("msg", "Invalid value"),
                    "type": error.get("type", "value_error"),
                }
            )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": "The request contains invalid fields",
                    "details": {"fields": details},
                }
            },
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_error_handler(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = {401: "unauthorized", 403: "forbidden", 404: "not_found"}.get(
            exc.status_code, "http_error"
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": code, "message": str(exc.detail)}},
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None)
        logger.exception(
            "unhandled error", extra={"request_id": request_id, "path": request.url.path}
        )
        message = (
            redact_text(str(exc), max_length=500)
            if not settings.is_production
            else "An internal error occurred. The incident has been logged."
        )
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": message,
                    "details": {"request_id": request_id} if not settings.is_production else {},
                }
            },
        )

    @app.get("/healthz", tags=["health"])
    def liveness() -> dict:
        return {"status": "ok", "service": "repozen-api", "version": __version__}

    @app.get("/readyz", tags=["health"])
    def readiness() -> JSONResponse:
        checks: dict[str, str] = {}
        ok = True
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception:
            checks["database"] = "error"
            ok = False
        if settings.redis_url:
            try:
                import redis

                redis.Redis.from_url(settings.redis_url, socket_connect_timeout=1).ping()
                checks["redis"] = "ok"
            except Exception:
                checks["redis"] = "error"
                ok = False
        return JSONResponse(
            status_code=200 if ok else 503,
            content={"status": "ok" if ok else "degraded", "checks": checks},
        )

    @app.get("/metrics", tags=["health"])
    def metrics() -> dict:
        from sqlalchemy import func, select

        from repozen.db import session_scope, utcnow
        from repozen.models import Job, Scan, ScannerRun
        from repozen.scanners.external import resolve_tool, tool_version

        with session_scope() as db:
            job_rows = db.execute(
                select(Job.status, func.count()).group_by(Job.status)
            ).all()
            jobs_by_status = {str(status): count for status, count in job_rows}
            job_type_rows = db.execute(
                select(Job.type, Job.status, func.count()).group_by(Job.type, Job.status)
            ).all()
            jobs_by_type_status: dict[str, dict[str, int]] = {}
            for job_type, status, count in job_type_rows:
                jobs_by_type_status.setdefault(str(job_type), {})[str(status)] = count
            active_jobs = db.execute(
                select(Job.status, Job.created_at, Job.started_at).where(
                    Job.status.in_(["queued", "running"])
                )
            ).all()
            now = utcnow()
            queued_ages = [
                max(0.0, (now - created_at).total_seconds())
                for status, created_at, _started_at in active_jobs
                if status == "queued" and created_at
            ]
            running_ages = [
                max(0.0, (now - started_at).total_seconds())
                for status, _created_at, started_at in active_jobs
                if status == "running" and started_at
            ]
            completed_jobs = db.execute(
                select(Job.started_at, Job.finished_at)
                .where(Job.started_at.is_not(None), Job.finished_at.is_not(None))
                .order_by(Job.finished_at.desc())
                .limit(200)
            ).all()
            durations = [
                (finished - started).total_seconds()
                for started, finished in completed_jobs
                if started and finished and finished >= started
            ]
            scan_rows = db.execute(
                select(Scan.status, func.count()).group_by(Scan.status)
            ).all()
            scans_by_status = {str(status): count for status, count in scan_rows}
            scanner_failures = (
                db.scalar(
                    select(func.count())
                    .select_from(ScannerRun)
                    .where(ScannerRun.status == "failed")
                )
                or 0
            )
            scanner_status_rows = db.execute(
                select(ScannerRun.scanner, ScannerRun.status, func.count()).group_by(
                    ScannerRun.scanner, ScannerRun.status
                )
            ).all()
            scanner_runs_by_status: dict[str, dict[str, int]] = {}
            for scanner, status, count in scanner_status_rows:
                scanner_runs_by_status.setdefault(str(scanner), {})[str(status)] = count
            stuck_queued = sum(age >= 300 for age in queued_ages)
            stuck_running = sum(age >= settings.job_timeout_seconds for age in running_ages)
        gitleaks_bin = resolve_tool(settings.gitleaks_path)
        semgrep_bin = resolve_tool(settings.semgrep_path)
        return {
            "service": "repozen-api",
            "version": __version__,
            "jobs": {
                "by_status": jobs_by_status,
                "by_type_status": jobs_by_type_status,
                "queue_depth": jobs_by_status.get("queued", 0),
                "running": jobs_by_status.get("running", 0),
                "oldest_queued_age_seconds": round(max(queued_ages), 2) if queued_ages else None,
                "oldest_running_age_seconds": round(max(running_ages), 2) if running_ages else None,
                "stuck_queued_count": stuck_queued,
                "stuck_running_count": stuck_running,
                "stuck_queued_threshold_seconds": 300,
                "stuck_running_threshold_seconds": settings.job_timeout_seconds,
                "avg_duration_seconds": (
                    round(sum(durations) / len(durations), 2) if durations else None
                ),
            },
            "scans": {
                "by_status": scans_by_status,
                "scanner_failures": scanner_failures,
                "scanner_runs_by_status": scanner_runs_by_status,
            },
            "scanners": {
                "gitleaks": {
                    "available": bool(gitleaks_bin),
                    "version": tool_version(settings.gitleaks_path) if gitleaks_bin else None,
                },
                "semgrep": {
                    "available": bool(semgrep_bin),
                    "version": tool_version(settings.semgrep_path) if semgrep_bin else None,
                },
                "osv": {"enabled": settings.osv_enabled},
                "builtin_fallback": settings.builtin_scanners,
            },
        }

    @app.get("/", tags=["health"])
    def root() -> dict:
        return {
            "name": "Repozen",
            "version": __version__,
            "docs": "/docs" if not settings.is_production else None,
            "health": "/healthz",
        }

    app.include_router(auth_routes.router, prefix=settings.api_prefix)
    app.include_router(workspace_routes.router, prefix=settings.api_prefix)
    app.include_router(workspace_routes.public_router, prefix=settings.api_prefix)
    app.include_router(repository_routes.router, prefix=settings.api_prefix)
    app.include_router(scan_routes.router, prefix=settings.api_prefix)
    app.include_router(finding_routes.router, prefix=settings.api_prefix)
    app.include_router(report_routes.router, prefix=settings.api_prefix)
    app.include_router(ai_routes.router, prefix=settings.api_prefix)
    app.include_router(integration_routes.router, prefix=settings.api_prefix)
    app.include_router(integration_routes.public_router, prefix=settings.api_prefix)
    app.include_router(job_routes.router, prefix=settings.api_prefix)
    app.include_router(notification_routes.router, prefix=settings.api_prefix)
    return app


app = create_app()
