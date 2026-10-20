"""FastAPI Application Entry Point for Gemini FMCMS."""

from contextlib import asynccontextmanager
from typing import AsyncGenerator
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.logging import get_logger, setup_logging

settings: Settings = get_settings()
setup_logging(debug=settings.DEBUG)
logger = get_logger("main")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan context manager handling startup and shutdown."""
    logger.info("==================================================")
    logger.info("Starting %s v%s", settings.PROJECT_NAME, settings.APP_VERSION)
    logger.info("Environment: %s | Debug: %s", settings.APP_ENV, settings.DEBUG)
    logger.info("Gemini Model configured: %s", settings.GEMINI_MODEL)
    logger.info("Thinking Mode: %s (Budget: %d)", settings.GEMINI_INCLUDE_THOUGHTS, settings.GEMINI_THINKING_BUDGET)
    logger.info("Gemini API Key: %s", "CONFIGURED" if settings.GEMINI_API_KEY else "NOT SET (Simulation Mode)")
    logger.info("==================================================")
    yield
    logger.info("Shutting down %s gracefully.", settings.PROJECT_NAME)


def create_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    app = FastAPI(
        title=settings.PROJECT_NAME,
        version=settings.APP_VERSION,
        description=(
            "Fast Multi-Agent Control & Management System (FMCMS) powered by Google Gemini.\n\n"
            "Features:\n"
            "- Multi-turn agent reasoning with visible thinking process\n"
            "- Real-time thinking and answer streaming via Server-Sent Events (SSE)\n"
            "- Thread-safe session context & history management\n"
            "- Clean Agent Control Service for command execution & diagnostics\n"
            "- Environment variable management powered by pydantic-settings"
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # Configure CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Global Exception Handler
    @app.exception_handler(Exception)
    async def global_exception_handler(request: Request, exc: Exception):
        logger.error("Unhandled exception at %s %s: %s", request.method, request.url.path, exc, exc_info=True)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "success": False,
                "error": "InternalServerError",
                "detail": str(exc) if settings.DEBUG else "An unexpected internal server error occurred.",
            },
        )

    # Root welcome & discovery endpoint
    @app.get("/", tags=["Root"])
    async def root():
        return {
            "name": settings.PROJECT_NAME,
            "version": settings.APP_VERSION,
            "status": "operational",
            "docs": "/docs",
            "redoc": "/redoc",
            "api_v1": {
                "health": f"{settings.API_V1_PREFIX}/health",
                "chat": f"{settings.API_V1_PREFIX}/chat",
                "chat_stream": f"{settings.API_V1_PREFIX}/chat/stream",
                "sessions": f"{settings.API_V1_PREFIX}/chat/sessions",
                "agent_status": f"{settings.API_V1_PREFIX}/agent/status",
                "agent_action": f"{settings.API_V1_PREFIX}/agent/action",
                "database_status": f"{settings.API_V1_PREFIX}/database/status",
                "database_tables": f"{settings.API_V1_PREFIX}/database/tables",
                "database_query": f"{settings.API_V1_PREFIX}/database/query",
                "database_ask": f"{settings.API_V1_PREFIX}/database/ask",
                "database_ask_stream": f"{settings.API_V1_PREFIX}/database/ask/stream",
            },
        }

    # Mount API V1 Router
    app.include_router(api_v1_router, prefix=settings.API_V1_PREFIX)

    return app


app = create_app()
