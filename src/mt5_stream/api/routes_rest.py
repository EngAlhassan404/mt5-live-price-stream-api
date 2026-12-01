"""
REST API routes for MT5 Live Price Stream API.

Endpoints:
  GET /health              — health check (no auth)
  GET /v1/symbols          — list known symbols
  GET /v1/quotes           — batch latest quotes
  GET /v1/quotes/{symbol}  — single symbol quote
  GET /v1/export           — downloadable export (JSON/CSV/NDJSON)
"""

from __future__ import annotations

import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from mt5_stream.api.auth import require_api_key
from mt5_stream.api.exporters import build_export_response
from mt5_stream.telemetry import telemetry

router = APIRouter()

_startup_time: float = time.time()


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _error_json(status: int, code: str, message: str) -> dict:
    return {
        "error": {
            "code": code,
            "message": message,
            "status": status,
            "timestamp_utc": _now_utc(),
            "request_id": str(uuid.uuid4()),
        }
    }


def _serialize_tick(tick) -> dict:
    """Serialize a TickQuote to a plain dict, converting datetime fields to strings."""
    d = tick.model_dump() if hasattr(tick, "model_dump") else dict(tick)
    # Convert datetime to ISO-8601 string
    if hasattr(d.get("timestamp_utc"), "strftime"):
        d["timestamp_utc"] = d["timestamp_utc"].strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    # Convert AssetClass enum to its value string
    if hasattr(d.get("asset_class"), "value"):
        d["asset_class"] = d["asset_class"].value
    return d


def _serialize_symbol_info(sym) -> dict:
    """Serialize SymbolInfo to a plain dict suitable for JSON response."""
    d = sym.model_dump() if hasattr(sym, "model_dump") else dict(sym)
    if hasattr(d.get("asset_class"), "value"):
        d["asset_class"] = d["asset_class"].value
    return d


# ---------------------------------------------------------------------------
# GET /health
# ---------------------------------------------------------------------------

@router.get("/health", tags=["Health"])
async def health(request: Request) -> JSONResponse:
    """Health check — no auth required. Always returns 200."""
    poller = request.app.state.poller
    client = request.app.state.mt5_client
    settings = request.app.state.settings

    uptime = round(time.time() - _startup_time, 2)

    # MT5Client uses _connected attribute
    if settings.stream_mode == "realtime":
        mt5_connected = telemetry.get_snapshot()["mt5_connected"]
    else:
        mt5_connected = getattr(client, "_connected", False) and not getattr(client, "_mock", False)

    return JSONResponse({
        "status": "ok",
        "mt5_connected": mt5_connected,
        "mock_mode": settings.mock_mt5,
        "stream_mode": settings.stream_mode,
        "refresh_interval_seconds": settings.refresh_interval_seconds,
        "active_subscribers": len(getattr(poller, "_subscriptions", {})),
        "uptime_seconds": uptime,
        "version": "1.0.0",
    })


# ---------------------------------------------------------------------------
# GET /v1/symbols
# ---------------------------------------------------------------------------

@router.get("/v1/symbols", tags=["Symbols"])
async def list_symbols(
    request: Request,
    asset_class: Optional[str] = Query(default=None, description="Filter by asset class: forex|metal|energy|custom"),
    query: Optional[str] = Query(default=None, description="Substring filter on canonical_symbol"),
    _auth: None = Depends(require_api_key),
) -> JSONResponse:
    """List all known symbols, optionally filtered by asset_class or query string."""
    from mt5_stream.models import AssetClass
    from mt5_stream.symbols import SymbolRegistry

    ac_filter = None
    if asset_class:
        try:
            ac_filter = AssetClass(asset_class)
        except ValueError:
            return JSONResponse(
                status_code=400,
                content=_error_json(400, "INVALID_FORMAT", f"Unknown asset_class: {asset_class!r}"),
            )

    # list_defaults() takes no args, returns all symbols
    symbols = SymbolRegistry.list_defaults()

    # Apply asset_class filter manually
    if ac_filter is not None:
        symbols = [s for s in symbols if s.asset_class == ac_filter]

    if query:
        q = query.upper()
        symbols = [s for s in symbols if q in s.canonical_symbol.upper()]

    result = [_serialize_symbol_info(sym) for sym in symbols]

    return JSONResponse({"symbols": result, "total": len(result)})


# ---------------------------------------------------------------------------
# GET /v1/quotes
# ---------------------------------------------------------------------------

@router.get("/v1/quotes", tags=["Quotes"])
async def get_quotes(
    request: Request,
    symbols: str = Query(..., description="Comma-separated canonical or alias symbol names"),
    _auth: None = Depends(require_api_key),
) -> JSONResponse:
    """Return the latest cached tick snapshot for specified symbols."""
    poller = request.app.state.poller
    settings = request.app.state.settings

    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    if not sym_list:
        return JSONResponse(
            status_code=400,
            content=_error_json(400, "INVALID_SYMBOLS", "No valid symbols provided."),
        )

    quotes = poller.get_batch(sym_list)

    now_ms = _now_ms()
    source = (
        "mock"
        if settings.mock_mt5
        else ("mt5_realtime" if settings.stream_mode == "realtime" else "mt5_scheduled")
    )

    return JSONResponse({
        "quotes": [_serialize_tick(q) for q in quotes],
        "timestamp_utc": _now_utc(),
        "timestamp_ms": now_ms,
        "source": source,
        "stream_mode": settings.stream_mode,
        "refresh_interval_seconds": settings.refresh_interval_seconds,
    })


# ---------------------------------------------------------------------------
# GET /v1/quotes/{symbol}
# ---------------------------------------------------------------------------

@router.get("/v1/quotes/{symbol}", tags=["Quotes"])
async def get_quote_single(
    symbol: str,
    request: Request,
    _auth: None = Depends(require_api_key),
) -> JSONResponse:
    """Return the latest cached tick for a single symbol (canonical name or alias)."""
    poller = request.app.state.poller

    tick = poller.get_latest(symbol)
    if tick is None:
        return JSONResponse(
            status_code=404,
            content=_error_json(404, "NO_DATA", f"No data available for symbol: {symbol!r}"),
        )

    return JSONResponse(_serialize_tick(tick))


# ---------------------------------------------------------------------------
# GET /v1/export
# ---------------------------------------------------------------------------

@router.get("/v1/export", tags=["Export"])
async def export_quotes(
    request: Request,
    symbols: str = Query(..., description="Comma-separated canonical or alias symbol names"),
    format: str = Query(default="json", description="Export format: json | csv | ndjson"),
    _auth: None = Depends(require_api_key),
) -> Response:
    """
    Download a snapshot of the latest prices as JSON, CSV, or NDJSON.
    Returns a file attachment with Content-Disposition header.
    """
    fmt = format.lower().strip()
    if fmt not in ("json", "csv", "ndjson"):
        return JSONResponse(
            status_code=400,
            content=_error_json(400, "INVALID_FORMAT", f"Unsupported export format: {fmt!r}. Use json, csv, or ndjson."),
        )

    poller = request.app.state.poller
    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]
    if not sym_list:
        return JSONResponse(
            status_code=400,
            content=_error_json(400, "INVALID_SYMBOLS", "No valid symbols provided."),
        )

    quotes = poller.get_batch(sym_list)
    if not quotes:
        return JSONResponse(
            status_code=404,
            content=_error_json(404, "NO_DATA", "No data available for the requested symbols."),
        )

    # Serialize ticks to plain dicts before exporting
    serialized = [_serialize_tick(q) for q in quotes]
    content, media_type, filename = build_export_response(serialized, fmt)  # type: ignore[arg-type]

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
