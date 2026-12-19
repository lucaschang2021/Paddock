"""FastAPI application factory, middleware, and exception handlers for Paddock Event Radar."""

from __future__ import annotations

import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from paddock_service import API_VERSION, SERVICE_NAME
from paddock_service.api import router
from paddock_service.auth import AuthError
from paddock_service.config import Settings, get_settings
from paddock_service.db import DatabaseManager
from paddock_service.live_hints import install_hints
from paddock_service.logging_config import configure_logging
from paddock_service.service import ServiceError

if TYPE_CHECKING:
    from paddock_service.push_trial import PushTrial

logger = structlog.get_logger(__name__)


def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseManager | None = None,
    *,
    push: PushTrial | None = None,
) -> FastAPI:
    """Create and configure the FastAPI v1.1-rc1 application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    owns_db = db_manager is None

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if app.state.db_manager is None:
            app.state.db_manager = DatabaseManager.from_settings(resolved_settings)
        logger.info(
            "paddock_service_started",
            service=resolved_settings.service_name,
            version=resolved_settings.api_version,
            environment=resolved_settings.environment,
        )
        try:
            if push:
                await push.start(app.state.db_manager.engine, hints.signal if hints else None)
            yield
        finally:
            if push:
                await push.close()
            if owns_db and app.state.db_manager is not None:
                await app.state.db_manager.dispose()
            logger.info("paddock_service_stopped", service=resolved_settings.service_name)

    app = FastAPI(
        title="Paddock Event Radar",
        version=resolved_settings.api_version,
        description="Paddock Event Radar v1.1-rc1 Backend API & Event Intelligence Service",
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings
    app.state.db_manager = db_manager
    hints = install_hints(app) if resolved_settings.live_hints else None
    if push is not None:
        push.install(app)

    @app.middleware("http")
    async def attach_api_version_and_log(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        started = time.perf_counter()
        response = await call_next(request)
        if (request.method in ("POST", "PATCH", "DELETE")
                and (request.url.path == "/v1/observations"
                     or request.url.path.startswith("/v1/admin/"))
                and 200 <= response.status_code < 300):
            # A wake-up carries no event data. Both workers read committed state.
            if hints:
                hints.signal()
            if push:
                push.dirty.set()
        response.headers["X-API-Version"] = resolved_settings.api_version
        if hints and request.method == "GET" and request.url.path == "/v1/events":
            # Advertise one fixed same-origin path, including on conditional hits.
            response.headers["X-Paddock-Live"] = "events-v1"
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 2)
        logger.info(
            "http_request",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=elapsed_ms,
        )
        return response

    @app.exception_handler(AuthError)
    async def handle_auth_error(_request: Request, exc: AuthError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else {}
        return JSONResponse(
            status_code=exc.status_code,
            headers=headers,
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(ServiceError)
    async def handle_service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"code": exc.code, "message": exc.message},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errs = exc.errors()
        first = errs[0] if errs else {"loc": ("request",), "msg": "Invalid request parameter"}
        loc_parts = tuple(str(p) for p in first.get("loc", ()))
        # Query / header / path validation errors map to 400 Invalid per OpenAPI v1.1;
        # request body validation errors map to 422.
        is_body_error = len(loc_parts) > 0 and loc_parts[0] == "body"
        status_code = 422 if is_body_error else 400
        loc_str = ".".join(loc_parts)
        return JSONResponse(
            status_code=status_code,
            content={
                "code": "validation_error" if is_body_error else "invalid_parameter",
                "message": f"{loc_str}: {first.get('msg')}",
            },
        )

    app.include_router(router)
    return app


def get_default_asgi_app() -> FastAPI:
    """ASGI entrypoint for `uvicorn paddock_service.main:app --factory` or direct import."""
    return create_app()


app = FastAPI(title=SERVICE_NAME, version=API_VERSION)
# Lazy default app if PADDOCK_DATABASE_URL is configured at import time:
if get_settings().database_url:
    app = create_app()
