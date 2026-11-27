"""Integration tests for WebSocket (/v1/ws) and SSE (/v1/stream/sse) streaming."""

from __future__ import annotations

import json

import pytest
from pydantic import SecretStr
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from mt5_stream.api.app import create_app, get_settings
from mt5_stream.config import settings


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("MOCK_MT5", "true")
    monkeypatch.setenv("REFRESH_INTERVAL_SECONDS", "0.5")
    monkeypatch.setattr(settings, "mock_mt5", True)
    monkeypatch.setattr(settings, "refresh_interval_seconds", 0.5)
    monkeypatch.setattr(settings, "api_keys", [])
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as tc:
        yield tc
    get_settings.cache_clear()


def test_websocket_subscribe_unsubscribe_set_symbols_and_ping(client: TestClient):
    with client.websocket_connect("/v1/ws") as ws:
        # Ping -> Pong
        ws.send_json({"action": "ping"})
        pong = ws.receive_json()
        assert pong["event"] == "pong"
        assert "timestamp_ms" in pong

        # Subscribe to EURUSD and XAUUSD
        ws.send_json({"action": "subscribe", "symbols": ["EURUSD", "XAUUSD"]})
        ack = ws.receive_json()
        assert ack["event"] == "subscribed"
        assert set(ack["symbols"]) == {"EURUSD", "XAUUSD"}

        # Receive tick for subscribed symbol
        tick = ws.receive_json()
        assert tick["event"] == "tick"
        assert tick["data"]["canonical_symbol"] in {"EURUSD", "XAUUSD"}
        assert tick["data"]["source"] == "mock"

        # Unsubscribe XAUUSD
        ws.send_json({"action": "unsubscribe", "symbols": ["XAUUSD"]})
        # Drain any in-flight tick until subscribed ack
        msg = ws.receive_json()
        while msg["event"] == "tick":
            msg = ws.receive_json()
        assert msg["event"] == "subscribed"
        assert msg["symbols"] == ["EURUSD"]

        # set_symbols to USOIL (resolves to canonical WTI)
        ws.send_json({"action": "set_symbols", "symbols": ["USOIL"]})
        msg = ws.receive_json()
        while msg["event"] == "tick":
            msg = ws.receive_json()
        assert msg["event"] == "subscribed"
        assert msg["symbols"] == ["WTI"]

        # Next tick must be WTI (drain any heartbeats that arrive first)
        next_tick = ws.receive_json()
        while next_tick["event"] == "heartbeat":
            next_tick = ws.receive_json()
        assert next_tick["event"] == "tick"
        assert next_tick["data"]["canonical_symbol"] == "WTI"

        # Unknown action returns error event
        ws.send_json({"action": "bogus"})
        err = ws.receive_json()
        while err["event"] == "tick":
            err = ws.receive_json()
        assert err["event"] == "error"
        assert err["error"]["code"] == "INVALID_FORMAT"


def test_websocket_auth_enforced(monkeypatch):
    monkeypatch.setenv("MOCK_MT5", "true")
    monkeypatch.setenv("REFRESH_INTERVAL_SECONDS", "0.5")
    monkeypatch.setattr(settings, "mock_mt5", True)
    monkeypatch.setattr(settings, "refresh_interval_seconds", 0.5)
    monkeypatch.setattr(settings, "api_keys", [SecretStr("ws-secret")])
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as tc:
        with pytest.raises(WebSocketDisconnect) as exc:
            with tc.websocket_connect("/v1/ws"):
                pass
        assert exc.value.code == 4001

        with tc.websocket_connect("/v1/ws?api_key=ws-secret") as ws:
            ws.send_json({"action": "ping"})
            assert ws.receive_json()["event"] == "pong"

    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_sse_stream_format(monkeypatch):
    import asyncio
    from starlette.requests import Request
    from mt5_stream.api.routes_stream import sse_stream
    from mt5_stream.poller import Poller

    monkeypatch.setenv("MOCK_MT5", "true")
    monkeypatch.setenv("REFRESH_INTERVAL_SECONDS", "0.5")
    monkeypatch.setattr(settings, "mock_mt5", True)
    monkeypatch.setattr(settings, "refresh_interval_seconds", 0.5)
    monkeypatch.setattr(settings, "api_keys", [])
    get_settings.cache_clear()

    app = create_app()
    poller = Poller()
    app.state.poller = poller
    app.state.settings = settings
    await poller.start()

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    scope = {
        "type": "http",
        "method": "GET",
        "path": "/v1/stream/sse",
        "query_string": b"symbols=EURUSD",
        "headers": [],
        "app": app,
    }
    request = Request(scope, receive)

    try:
        resp = await sse_stream(request=request, symbols="EURUSD", api_key=None)
        assert resp.status_code == 200
        assert resp.media_type == "text/event-stream"

        it = resp.body_iterator
        first = await asyncio.wait_for(it.__anext__(), timeout=2.0)
        assert "retry: 6000" in first

        second = await asyncio.wait_for(it.__anext__(), timeout=2.0)
        assert "event: tick" in second
        data_line = [l for l in second.splitlines() if l.startswith("data: ")][0]
        payload = json.loads(data_line[len("data: "):])
        assert payload["canonical_symbol"] == "EURUSD"
        assert payload["source"] == "mock"
        await it.aclose()
    finally:
        await poller.stop()
        get_settings.cache_clear()
