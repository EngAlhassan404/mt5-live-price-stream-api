"""
FastAPI application factory for MT5 Live Price Stream API.

Responsibilities:
  - Create FastAPI app with lifespan (startup/shutdown).
  - Attach Settings, SymbolRegistry, MT5Client, Poller to app.state.
  - Register CORS middleware and all routers.
  - Standard error handlers for 401, 404, 422, 500.
"""

from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from functools import lru_cache

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _error_body(status: int, code: str, message: str) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "status": status,
            "timestamp_utc": _now_utc(),
            "request_id": str(uuid.uuid4()),
        }
    }


# ---------------------------------------------------------------------------
# Settings accessor (cached singleton)
# ---------------------------------------------------------------------------

@lru_cache(maxsize=1)
def get_settings():
    from mt5_stream.config import Settings
    return Settings()


# ---------------------------------------------------------------------------
# Lifespan
# ---------------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Manage startup and shutdown of Poller and MT5Client."""
    # All three are singletons — just instantiate (no-arg constructors)
    from mt5_stream.config import settings
    from mt5_stream.mt5_client import MT5Client
    from mt5_stream.poller import Poller
    from mt5_stream.symbols import SymbolRegistry

    client = MT5Client()
    poller = Poller()

    app.state.settings = settings
    app.state.symbol_registry = SymbolRegistry  # class — all methods are @classmethod
    app.state.mt5_client = client
    app.state.poller = poller

    # Startup
    await poller.start()

    yield

    # Shutdown
    await poller.stop()
    client.shutdown()


# ---------------------------------------------------------------------------
# App factory
# ---------------------------------------------------------------------------

def create_app() -> FastAPI:
    app = FastAPI(
        title="MT5 Live Price Stream API",
        description=(
            "Real-time Forex, Gold, and Oil price feed from MetaTrader 5.\n\n"
            "Supports REST snapshots, WebSocket streams, Server-Sent Events, "
            "and downloadable exports (JSON/CSV/NDJSON)."
        ),
        version="1.0.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )

    # CORS
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Routers
    from mt5_stream.api.routes_dashboard import router as dashboard_router
    from mt5_stream.api.routes_ingest import router as ingest_router
    from mt5_stream.api.routes_rest import router as rest_router
    from mt5_stream.api.routes_stream import router as stream_router

    app.include_router(rest_router)
    app.include_router(stream_router)
    app.include_router(dashboard_router)
    app.include_router(ingest_router)

    # ---------------------------------------------------------------------------
    # Error handlers
    # ---------------------------------------------------------------------------

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
        detail = exc.detail
        if isinstance(detail, dict) and "error" in detail:
            return JSONResponse(status_code=exc.status_code, content=detail)
        code_map = {
            400: "BAD_REQUEST",
            401: "UNAUTHORIZED",
            403: "FORBIDDEN",
            404: "NOT_FOUND",
            409: "CONFLICT",
        }
        code = code_map.get(exc.status_code, "HTTP_ERROR")
        message = detail if isinstance(detail, str) else str(detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_body(exc.status_code, code, message),
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=_error_body(500, "INTERNAL_ERROR", "An unexpected server error occurred."),
        )

    return app


# Module-level app instance used by uvicorn
app = create_app()
