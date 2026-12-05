"""FastAPI application entry point and factory."""

import time
import uuid
from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.api.agent_guard import router as agent_guard_router
from app.api.analytics import router as analytics_router
from app.api.benchmarks import router as benchmarks_router
from app.api.calls import router as calls_router
from app.api.health import router as health_router
from app.api.policies import router as policies_router
from app.api.realtime import router as realtime_router
from app.api.reports import router as reports_router
from app.config import Settings, get_settings
from app.database import (
    check_database_health,
    dispose_engine,
    get_database_dialect,
    get_db,
    init_db,
)
from app.services.masking_service import TranscriptMaskingService
from app.utils.exceptions import VoiceGuardError
from app.utils.logger import configure_logging, get_logger

logger = get_logger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    resolved_settings = settings or get_settings()
    configure_logging(resolved_settings.log_level)

    @asynccontextmanager
    async def lifespan(app_instance: FastAPI) -> AsyncGenerator[None, None]:
        """Manage startup and shutdown lifecycle events."""
        db_overridden = get_db in app_instance.dependency_overrides
        if not db_overridden:
            if resolved_settings.database_url:
                init_db()
            else:
                logger.warning(
                    "DATABASE_URL is not set; skipping automatic schema initialization until configured"
                )
        db_ok = True if db_overridden else check_database_health()
        logger.info(
            "VoiceGuard AI backend starting",
            extra={
                "environment": resolved_settings.environment,
                "version": resolved_settings.app_version,
                "database_dialect": "overridden" if db_overridden else get_database_dialect(),
                "database_connected": db_ok,
            },
        )
        yield
        if not db_overridden:
            dispose_engine()
        logger.info("VoiceGuard AI backend shutdown complete")

    application = FastAPI(
        title=resolved_settings.app_name,
        version=resolved_settings.app_version,
        description="AI Voice Agent Safety & Invariant Verification Platform",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    @application.middleware("http")
    async def request_logging_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        request_id = str(uuid.uuid4())
        start_time = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "HTTP request processed",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
        return response

    application.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origins,
        allow_origin_regex=(
            resolved_settings.cors_origin_regex
            if resolved_settings.environment == "development"
            else None
        ),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.exception_handler(VoiceGuardError)
    async def voiceguard_exception_handler(
        request: Request,
        exc: VoiceGuardError,
    ) -> JSONResponse:
        logger.warning(
            "Domain error returned",
            extra={
                "method": request.method,
                "path": request.url.path,
                "error_code": exc.error_code,
                "status_code": exc.status_code,
            },
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "detail": exc.message,
                "code": exc.error_code,
                **exc.details,
            },
        )

    masker = TranscriptMaskingService()

    @application.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        scrubbed_errors = masker.scrub_value(jsonable_encoder(exc.errors()))
        logger.warning(
            "Request validation failed",
            extra={
                "method": request.method,
                "path": request.url.path,
                "error_count": len(scrubbed_errors),
            },
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": scrubbed_errors,
                "code": "VALIDATION_ERROR",
            },
        )

    @application.exception_handler(SQLAlchemyError)
    async def sqlalchemy_exception_handler(
        request: Request,
        exc: SQLAlchemyError,
    ) -> JSONResponse:
        logger.error(
            "Unhandled SQLAlchemy exception",
            extra={
                "method": request.method,
                "path": request.url.path,
                "error": masker.mask_text(str(exc)),
            },
        )
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"detail": "Database operation failed.", "code": "DATABASE_ERROR"},
        )

    @application.exception_handler(Exception)
    async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled server exception",
            extra={
                "method": request.method,
                "path": request.url.path,
                "error": masker.mask_text(str(exc)),
            },
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"detail": "Internal server error", "code": "INTERNAL_ERROR"},
        )

    application.include_router(health_router)
    application.include_router(health_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(calls_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(agent_guard_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(realtime_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(analytics_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(benchmarks_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(policies_router, prefix=resolved_settings.api_v1_prefix)
    application.include_router(reports_router, prefix=resolved_settings.api_v1_prefix)

    return application


app = create_app()
