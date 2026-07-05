"""
InvoiceIQ — FastAPI Application Factory

Entry point for the API service. Configures middleware, routers, exception
handlers, and lifespan events. Business logic lives in services, not here.
"""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.exceptions import ApplicationError
from app.core.logging import configure_logging, get_logger, set_correlation_id
from app.middleware.metrics import record_request
from app.middleware.xray import XRayMiddleware

logger = get_logger(__name__)


# ── Lifespan ──────────────────────────────────────────────────────────────────


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Run startup tasks, yield to serve requests, then run shutdown tasks."""
    configure_logging(log_level=settings.log_level, environment=settings.environment)

    logger.info(
        "application_startup",
        app=settings.app_name,
        version=settings.app_version,
        environment=settings.environment,
        debug=settings.debug,
    )

    yield  # ← Application serves requests here

    logger.info("application_shutdown", app=settings.app_name)


# ── App Factory ────────────────────────────────────────────────────────────────


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "Autonomous Accounts Payable Invoice Processing — "
            "PDF in, structured data out, human-in-loop approval."
        ),
        docs_url="/docs" if settings.is_development else None,
        redoc_url="/redoc" if settings.is_development else None,
        openapi_url="/openapi.json" if settings.is_development else None,
        lifespan=lifespan,
    )

    _add_middleware(app)
    _add_routers(app)
    _add_exception_handlers(app)

    return app


# ── Middleware ─────────────────────────────────────────────────────────────────


def _add_middleware(app: FastAPI) -> None:
    # X-Ray — outermost so every request gets a trace segment
    app.add_middleware(XRayMiddleware, service_name=settings.app_name)

    # CORS — must be added before other middleware
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["X-Correlation-ID", "X-Request-ID"],
    )

    # Correlation ID + latency logging + CloudWatch metrics
    @app.middleware("http")
    async def correlation_id_middleware(request: Request, call_next):
        correlation_id = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        set_correlation_id(correlation_id)
        start = time.monotonic()

        logger.info(
            "request_received",
            method=request.method,
            path=request.url.path,
            correlation_id=correlation_id,
            client_ip=request.client.host if request.client else None,
        )

        response = await call_next(request)
        duration_ms = (time.monotonic() - start) * 1000
        response.headers["X-Correlation-ID"] = correlation_id

        logger.info(
            "request_completed",
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=round(duration_ms, 2),
            correlation_id=correlation_id,
        )

        # Publish to CloudWatch asynchronously (no-op in development)
        await record_request(
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration_ms,
        )

        return response


# ── Routers ────────────────────────────────────────────────────────────────────


def _add_routers(app: FastAPI) -> None:
    from app.api.v1.health import router as health_router

    app.include_router(health_router)

    from app.api.v1.invoices import router as invoices_router

    app.include_router(invoices_router, prefix="/api/v1")

    from app.api.v1.vendors import router as vendors_router

    app.include_router(vendors_router, prefix="/api/v1")

    from app.api.v1.approvals import router as approvals_router

    app.include_router(approvals_router, prefix="/api/v1")

    from app.api.v1.reports import router as reports_router

    app.include_router(reports_router, prefix="/api/v1")


# ── Exception Handlers ────────────────────────────────────────────────────────


def _add_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApplicationError)
    async def application_error_handler(
        request: Request, exc: ApplicationError
    ) -> JSONResponse:
        logger.warning(
            "application_error",
            error_code=exc.error_code,
            message=exc.message,
            path=request.url.path,
        )
        return _error_response(exc.status_code, exc.error_code, exc.message, exc.details)

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.exception(
            "unhandled_exception",
            path=request.url.path,
            exc_info=exc,
        )
        return _error_response(
            status.HTTP_500_INTERNAL_SERVER_ERROR,
            "INTERNAL_ERROR",
            "An unexpected error occurred. Please try again later.",
        )


def _error_response(
    http_status: int,
    error_code: str,
    message: str,
    details: list[str] | None = None,
) -> JSONResponse:
    """Standardised error envelope — never expose stack traces."""
    return JSONResponse(
        status_code=http_status,
        content={
            "success": False,
            "data": None,
            "message": message,
            "error": {
                "code": error_code,
                "details": details or [],
            },
        },
    )


def _success_response(data: Any, message: str = "", status_code: int = 200) -> JSONResponse:
    """Standardised success envelope."""
    return JSONResponse(
        status_code=status_code,
        content={
            "success": True,
            "data": data,
            "message": message,
            "error": None,
        },
    )


# ── Application Instance ───────────────────────────────────────────────────────

app = create_app()
