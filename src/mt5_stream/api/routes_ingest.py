"""Authenticated ingestion endpoints used by the MT5 Expert Advisor."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status

from mt5_stream.api.auth import require_api_key
from mt5_stream.models import MT5TickIngest, TickQuote
from mt5_stream.symbols import SymbolRegistry
from mt5_stream.telemetry import telemetry

router = APIRouter(prefix="/v1/ingest", tags=["MT5 Ingestion"])


def _ensure_realtime_mode(request: Request) -> None:
    if request.app.state.settings.stream_mode != "realtime":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Tick ingestion is available only when stream_mode is 'realtime'.",
        )


@router.post("/tick", status_code=status.HTTP_202_ACCEPTED)
async def ingest_tick(
    payload: MT5TickIngest,
    request: Request,
    _auth: None = Depends(require_api_key),
) -> dict:
    """Accept an MT5 tick, update the quote cache, and notify stream subscribers."""
    _ensure_realtime_mode(request)

    symbol = payload.symbol.strip()
    info = SymbolRegistry.resolve(symbol)
    timestamp_ms = payload.timestamp_ms or int(datetime.now(timezone.utc).timestamp() * 1000)
    timestamp = datetime.fromtimestamp(timestamp_ms / 1000, tz=timezone.utc)
    tick = TickQuote(
        symbol=symbol.upper(),
        canonical_symbol=info.canonical_symbol,
        asset_class=info.asset_class,
        bid=payload.bid,
        ask=payload.ask,
        mid=(payload.bid + payload.ask) / 2,
        spread=payload.ask - payload.bid,
        digits=payload.digits,
        volume=payload.volume,
        timestamp_utc=timestamp,
        timestamp_ms=timestamp_ms,
        source="mt5_realtime",
    )

    if not await request.app.state.poller.publish_tick(tick):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An older tick for this symbol was received; the cached quote was preserved.",
        )

    telemetry.record_realtime_tick(tick)
    telemetry.maybe_save_report()
    return {
        "status": "accepted",
        "symbol": tick.symbol,
        "canonical_symbol": tick.canonical_symbol,
        "timestamp_ms": tick.timestamp_ms,
    }


@router.post("/heartbeat", status_code=status.HTTP_202_ACCEPTED)
async def ingest_heartbeat(
    request: Request,
    _auth: None = Depends(require_api_key),
) -> dict:
    """Record that the MT5 Expert Advisor is connected, even when markets are idle."""
    _ensure_realtime_mode(request)
    telemetry.record_publisher_heartbeat()
    telemetry.maybe_save_report()
    return {"status": "accepted", "stream_mode": "realtime"}
