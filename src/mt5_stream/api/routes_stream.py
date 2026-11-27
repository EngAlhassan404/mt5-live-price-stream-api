"""
Streaming routes for MT5 Live Price Stream API.

Endpoints:
  WS  /v1/ws              — WebSocket stream with subscribe/unsubscribe/set_symbols/ping
  GET /v1/stream/sse      — Server-Sent Events stream for selected symbols
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse

router = APIRouter()


def _now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _now_ms() -> int:
    return int(time.time() * 1000)


def _serialize_tick(tick) -> dict:
    """Convert TickQuote to JSON-serializable dict."""
    d = tick.model_dump() if hasattr(tick, "model_dump") else dict(tick)
    if hasattr(d.get("timestamp_utc"), "strftime"):
        d["timestamp_utc"] = d["timestamp_utc"].strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
    if hasattr(d.get("asset_class"), "value"):
        d["asset_class"] = d["asset_class"].value
    return d


# ---------------------------------------------------------------------------
# WebSocket /v1/ws
# ---------------------------------------------------------------------------

@router.websocket("/v1/ws")
async def websocket_stream(websocket: WebSocket):
    """
    WebSocket endpoint.

    Client → Server frames:
      {"action": "subscribe",   "symbols": ["EURUSD", "XAUUSD"]}
      {"action": "unsubscribe", "symbols": ["WTI"]}
      {"action": "set_symbols", "symbols": ["GBPUSD", "BRENT"]}
      {"action": "ping"}

    Server → Client frames:
      subscribed / tick / heartbeat / pong / error
    """
    from mt5_stream.api.auth import validate_ws_auth
    from mt5_stream.symbols import SymbolRegistry

    if not validate_ws_auth(websocket):
        await websocket.close(code=4001)
        return

    await websocket.accept()

    poller = websocket.app.state.poller
    settings = websocket.app.state.settings

    subscriber_id: Optional[int] = None
    subscribed_symbols: list[str] = []
    heartbeat_interval = settings.heartbeat_interval_seconds

    async def send_json(data: dict):
        try:
            await websocket.send_text(json.dumps(data))
        except Exception:
            pass

    async def heartbeat_task():
        while True:
            await asyncio.sleep(heartbeat_interval)
            try:
                await websocket.send_text(json.dumps({
                    "event": "heartbeat",
                    "timestamp_utc": _now_utc(),
                    "timestamp_ms": _now_ms(),
                }))
            except Exception:
                break

    async def tick_dispatcher():
        """Reads from the subscriber queue and forwards ticks to the WebSocket client."""
        nonlocal subscriber_id
        while True:
            if subscriber_id is None:
                await asyncio.sleep(0.1)
                continue
            try:
                queue = poller.get_queue(subscriber_id)
            except KeyError:
                await asyncio.sleep(0.1)
                continue
            try:
                tick = await asyncio.wait_for(
                    queue.get(),
                    timeout=settings.refresh_interval_seconds + 2,
                )
                data = _serialize_tick(tick)
                await send_json({"event": "tick", "data": data})
            except asyncio.TimeoutError:
                continue
            except Exception:
                break

    hb_task = asyncio.create_task(heartbeat_task())
    dispatch_task = asyncio.create_task(tick_dispatcher())

    try:
        async for raw in websocket.iter_text():
            try:
                msg = json.loads(raw)
            except json.JSONDecodeError:
                await send_json({"event": "error", "error": {
                    "code": "INVALID_FORMAT",
                    "message": "Invalid JSON.",
                    "details": {},
                }})
                continue

            action = msg.get("action", "")
            symbols_in = msg.get("symbols", [])

            if action == "ping":
                await websocket.send_text(json.dumps({"event": "pong", "timestamp_ms": _now_ms()}))
                continue

            if action in ("subscribe", "unsubscribe", "set_symbols"):
                resolved = []
                failed = []
                for sym in symbols_in:
                    try:
                        info = SymbolRegistry.resolve(sym)
                        resolved.append(info.canonical_symbol)
                    except Exception:
                        failed.append(sym)

                if action == "subscribe":
                    new_symbols = list(set(subscribed_symbols + resolved))
                elif action == "unsubscribe":
                    removal = set(resolved)
                    new_symbols = [s for s in subscribed_symbols if s not in removal]
                else:  # set_symbols
                    new_symbols = resolved

                subscribed_symbols = new_symbols

                # Poller uses unsubscribe+resubscribe for update (no update_subscription method)
                if subscriber_id is not None:
                    await poller.unsubscribe(subscriber_id)
                    subscriber_id = None

                if subscribed_symbols:
                    subscriber_id = await poller.subscribe(subscribed_symbols)

                await send_json({
                    "event": "subscribed",
                    "symbols": subscribed_symbols,
                    "failed": failed,
                    "timestamp_utc": _now_utc(),
                })
            else:
                await send_json({"event": "error", "error": {
                    "code": "INVALID_FORMAT",
                    "message": f"Unknown action: {action!r}",
                    "details": {},
                }})

    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        hb_task.cancel()
        dispatch_task.cancel()
        if subscriber_id is not None:
            try:
                await poller.unsubscribe(subscriber_id)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# SSE GET /v1/stream/sse
# ---------------------------------------------------------------------------

@router.get("/v1/stream/sse", tags=["Streaming"])
async def sse_stream(
    request: Request,
    symbols: str = Query(..., description="Comma-separated canonical or alias symbol names"),
    api_key: Optional[str] = Query(default=None),
):
    """
    Server-Sent Events stream for selected symbols.

    Stream format per ARCHITECTURE.md §8.1:
      id: {timestamp_ms}\\nevent: tick\\ndata: {TickQuote JSON}\\n\\n
      id: {timestamp_ms}\\nevent: heartbeat\\ndata: {HeartbeatJSON}\\n\\n

    Sends `retry: 6000` on connect.
    """
    from mt5_stream.api.auth import validate_ws_auth
    from mt5_stream.symbols import SymbolRegistry

    if not validate_ws_auth(request):
        async def _unauth():
            yield 'event: error\ndata: {"code":"UNAUTHORIZED","message":"Valid API key required."}\n\n'
        return StreamingResponse(
            _unauth(),
            media_type="text/event-stream",
            status_code=401,
        )

    poller = request.app.state.poller
    settings = request.app.state.settings

    sym_list = [s.strip() for s in symbols.split(",") if s.strip()]

    resolved = []
    for sym in sym_list:
        try:
            info = SymbolRegistry.resolve(sym)
            resolved.append(info.canonical_symbol)
        except Exception:
            pass

    if not resolved:
        async def _no_symbols():
            yield 'event: error\ndata: {"code":"INVALID_SYMBOLS","message":"No valid symbols resolved."}\n\n'
        return StreamingResponse(
            _no_symbols(),
            media_type="text/event-stream",
        )

    async def generate():
        subscriber_id = await poller.subscribe(resolved)
        queue = poller.get_queue(subscriber_id)
        heartbeat_interval = settings.heartbeat_interval_seconds
        refresh_timeout = settings.refresh_interval_seconds + 2

        try:
            yield "retry: 6000\n\n"
            last_heartbeat = time.time()

            while True:
                if await request.is_disconnected():
                    break

                try:
                    tick = await asyncio.wait_for(queue.get(), timeout=refresh_timeout)
                    data = _serialize_tick(tick)
                    ts_ms = data.get("timestamp_ms", _now_ms())
                    yield f"id: {ts_ms}\nevent: tick\ndata: {json.dumps(data)}\n\n"
                except asyncio.TimeoutError:
                    pass

                now = time.time()
                if now - last_heartbeat >= heartbeat_interval:
                    hb_ms = _now_ms()
                    hb_data = json.dumps({"timestamp_utc": _now_utc(), "timestamp_ms": hb_ms})
                    yield f"id: {hb_ms}\nevent: heartbeat\ndata: {hb_data}\n\n"
                    last_heartbeat = now

        except asyncio.CancelledError:
            pass
        finally:
            try:
                await poller.unsubscribe(subscriber_id)
            except Exception:
                pass

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
