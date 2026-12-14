"""FastAPI application factory."""

from __future__ import annotations

import hashlib
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from backend import __version__
from backend.api import analysis as analysis_api
from backend.api import auth as auth_api
from backend.api import explorer as explorer_api
from backend.api import kb_user as kb_user_api
from backend.api import mcp_user as mcp_user_api
from backend.api import settings_history
from backend.api import usage as usage_api
from backend.api.router import api_router
from backend.core.config import Settings, get_settings
from backend.core.errors import DevPilotError
from backend.core.ratelimit import RateLimiter
from backend.database.session import create_all, dispose_engine, get_engine
from backend.observability.logging import configure_logging, get_logger, new_trace_id, trace_id_var
from backend.schemas.common import HealthOut

log = get_logger("api")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if settings.devpilot_env in ("development", "test") and settings.database_url.startswith("sqlite"):
            await create_all()
        from backend.services.indexing import fail_orphaned_runs

        orphaned = await fail_orphaned_runs()
        if orphaned:
            log.warning("index_runs_orphaned", count=orphaned)
        log.info("startup", env=settings.devpilot_env, auth_mode=settings.auth_mode, version=__version__)
        yield
        from backend.services.container import shutdown_container

        await shutdown_container()
        await dispose_engine()

    # Optional in-process MCP (see Settings.mcp_mount_in_process). Built before the lifespan
    # so the MCP session manager starts and stops with this app.
    mcp_app = None
    if settings.mcp_mount_in_process:
        from mcp_server.server import create_http_app

        mcp_app = create_http_app()

    @asynccontextmanager
    async def combined_lifespan(app: FastAPI) -> AsyncIterator[None]:
        if mcp_app is None:
            async with lifespan(app):
                yield
            return
        async with mcp_app.router.lifespan_context(mcp_app), lifespan(app):
            yield

    app = FastAPI(
        title="DevPilot AI API",
        version=__version__,
        lifespan=combined_lifespan,
        docs_url="/docs" if settings.devpilot_env != "production" else None,
        redoc_url=None,
    )

    if settings.cors_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_list,
            allow_methods=["*"],
            allow_headers=["Authorization", "Content-Type"],
            allow_credentials=False,
        )

    from backend.observability.tracing import setup_tracing

    setup_tracing(settings, app)

    limiter = RateLimiter(settings.rate_limit_per_minute)

    @app.middleware("http")
    async def request_context(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        tid = request.headers.get("x-trace-id", "")[:32] or new_trace_id()
        trace_id_var.set(tid)
        if request.url.path not in ("/health", "/healthz", "/health/ready"):
            who = request.headers.get("authorization") or (request.client.host if request.client else "anon")
            if settings.devpilot_env != "test":
                ok, retry = limiter.check(hashlib.sha256(who.encode()).hexdigest()[:24])
                if not ok:
                    return JSONResponse(
                        {"error": "rate_limited", "message": "Too Many requests", "trace_id": tid},
                        status_code=429,
                        headers={"Retry-After": str(retry), "X-Trace-Id": tid},
                    )
        resp = await call_next(request)
        resp.headers["X-Trace-Id"] = tid
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.exception_handler(DevPilotError)
    async def _domain_err(_: Request, exc: DevPilotError) -> JSONResponse:
        if exc.status_code >= 500:
            log.error("request_failed", code=exc.code, message=exc.message)
        return JSONResponse(
            {"error": exc.code, "message": exc.message, "trace_id": trace_id_var.get(), "detail": exc.detail},
            status_code=exc.status_code,
            headers={"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None,
        )

    @app.exception_handler(RequestValidationError)
    async def _val_err(_: Request, exc: RequestValidationError) -> JSONResponse:
        errs = [{"loc": [str(x) for x in e["loc"]], "msg": e["msg"]} for e in exc.errors()]
        return JSONResponse(
            {
                "error": "validation_failed",
                "message": "Invalid request",
                "trace_id": trace_id_var.get(),
                "detail": {"errors": errs},
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled_exception", error=f"{type(exc).__name__}: {exc}", exc_info=True)
        return JSONResponse(
            {"error": "internal_error", "message": "Internal server error", "trace_id": trace_id_var.get()},
            status_code=500,
        )

    @app.get("/health/ready", response_model=HealthOut, tags=["health"])
    @app.get("/healthz", response_model=HealthOut, tags=["health"])
    @app.get("/health", response_model=HealthOut, tags=["health"])
    async def health() -> HealthOut:
        """Liveness + dependency summary. Never leaks secrets; reports only configured/not."""
        checks: dict[str, str] = {}
        try:
            async with get_engine().connect() as c:
                await c.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as e:
            checks["database"] = f"error: {type(e).__name__}"
        checks["openrouter_key"] = "configured" if settings.openrouter_api_key.get_secret_value() else "missing"
        checks["github_token"] = "configured" if settings.github_token.get_secret_value() else "missing"
        from backend.services.container import component_health

        checks.update(await component_health())
        degraded = any(v.startswith("error") for v in checks.values())
        return HealthOut(
            status="degraded" if degraded else "ok",
            version=__version__,
            env=settings.devpilot_env,
            auth_mode=settings.auth_mode,
            checks=checks,
        )

    app.include_router(api_router, prefix="/api/v1")
    app.include_router(kb_user_api.router, prefix="/api/v1")
    app.include_router(mcp_user_api.router, prefix="/api/v1")
    app.include_router(usage_api.router, prefix="/api/v1")
    app.include_router(settings_history.router, prefix="/api/v1")
    app.include_router(analysis_api.router, prefix="/api/v1")
    app.include_router(explorer_api.router, prefix="/api/v1")
    if settings.auth_mode == "dev":
        app.include_router(auth_api.build_dev_router(), prefix="/api/v1")
    if settings.admin_username:
        app.include_router(auth_api.build_admin_router(), prefix="/api/v1")
    if settings.auth_mode == "otp":
        app.include_router(auth_api.build_otp_router(), prefix="/api/v1")

    # The React app is built into web/dist and served here, so running needs no Node.
    # Routing is hash-based, so one static mount is enough (no deep-link fallback needed).
    web_dist = Path(__file__).resolve().parents[1] / "web" / "dist"
    if web_dist.is_dir():
        app.mount("/app", StaticFiles(directory=web_dist, html=True), name="web")
    if mcp_app is not None:
        # Mounted last so it never shadows API routes; it answers only /mcp.
        app.mount("/", mcp_app, name="mcp")
    return app


# Run with: uvicorn backend.main:create_app --factory
