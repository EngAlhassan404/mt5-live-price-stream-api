"""Integration tests for REST endpoints, export formats, and API key auth."""

from __future__ import annotations

import csv
import io
import json
import time

import pytest
from pydantic import SecretStr
from starlette.testclient import TestClient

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
        # Seed poller subscription so cache is populated for snapshot/export tests
        import asyncio
        poller = app.state.poller
        sub_id = asyncio.get_event_loop().run_until_complete(
            poller.subscribe(["EURUSD", "XAUUSD", "USOIL"])
        ) if False else None
        yield tc
    get_settings.cache_clear()


def _seed_cache(tc: TestClient, symbols: list[str]) -> None:
    """Subscribe briefly via WS or wait for poller cache to populate."""
    with tc.websocket_connect("/v1/ws") as ws:
        ws.send_json({"action": "subscribe", "symbols": symbols})
        ws.receive_json()  # subscribed ack
        ws.receive_json()  # at least one tick


def test_health_endpoint(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["mock_mode"] is True
    assert "refresh_interval_seconds" in data
    assert "active_subscribers" in data


def test_symbols_endpoint_and_filtering(client: TestClient):
    resp = client.get("/v1/symbols")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 10
    names = {s["canonical_symbol"] for s in data["symbols"]}
    assert {"EURUSD", "XAUUSD", "WTI", "BRENT"}.issubset(names)

    # Filter by asset_class
    metal = client.get("/v1/symbols?asset_class=metal")
    assert metal.status_code == 200
    assert [s["canonical_symbol"] for s in metal.json()["symbols"]] == ["XAUUSD"]

    # Filter by query
    q_resp = client.get("/v1/symbols?query=BRENT")
    assert q_resp.status_code == 200
    assert {s["canonical_symbol"] for s in q_resp.json()["symbols"]} == {"BRENT"}

    # Invalid asset_class
    bad = client.get("/v1/symbols?asset_class=invalid")
    assert bad.status_code == 400
    assert bad.json()["error"]["code"] == "INVALID_FORMAT"


def test_quotes_and_export_formats(client: TestClient):
    _seed_cache(client, ["EURUSD", "XAUUSD", "USOIL"])

    # Batch quotes
    resp = client.get("/v1/quotes?symbols=EURUSD,XAUUSD,USOIL")
    assert resp.status_code == 200
    body = resp.json()
    assert body["source"] == "mock"
    assert {q["canonical_symbol"] for q in body["quotes"]} == {"EURUSD", "XAUUSD", "WTI"}

    # Single quote
    single = client.get("/v1/quotes/EURUSD")
    assert single.status_code == 200
    assert single.json()["canonical_symbol"] == "EURUSD"

    # Export JSON
    exp_json = client.get("/v1/export?symbols=EURUSD,XAUUSD&format=json")
    assert exp_json.status_code == 200
    assert "attachment" in exp_json.headers.get("content-disposition", "")
    assert exp_json.headers["content-type"].startswith("application/json")
    parsed = exp_json.json()
    assert isinstance(parsed, list)
    assert {row["canonical_symbol"] for row in parsed} == {"EURUSD", "XAUUSD"}

    # Export CSV
    exp_csv = client.get("/v1/export?symbols=EURUSD&format=csv")
    assert exp_csv.status_code == 200
    assert exp_csv.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(exp_csv.text)))
    assert len(rows) == 1
    assert rows[0]["canonical_symbol"] == "EURUSD"

    # Export NDJSON
    exp_nd = client.get("/v1/export?symbols=EURUSD,USOIL&format=ndjson")
    assert exp_nd.status_code == 200
    assert exp_nd.headers["content-type"].startswith("application/x-ndjson")
    lines = [json.loads(line) for line in exp_nd.text.strip().splitlines()]
    assert {row["canonical_symbol"] for row in lines} == {"EURUSD", "WTI"}

    # Invalid export format
    bad_fmt = client.get("/v1/export?symbols=EURUSD&format=xml")
    assert bad_fmt.status_code == 400
    assert bad_fmt.json()["error"]["code"] == "INVALID_FORMAT"


def test_api_key_auth_enforced(monkeypatch):
    monkeypatch.setenv("MOCK_MT5", "true")
    monkeypatch.setenv("REFRESH_INTERVAL_SECONDS", "0.5")
    monkeypatch.setattr(settings, "mock_mt5", True)
    monkeypatch.setattr(settings, "refresh_interval_seconds", 0.5)
    monkeypatch.setattr(settings, "api_keys", [SecretStr("secret-key-123")])
    get_settings.cache_clear()

    app = create_app()
    with TestClient(app) as tc:
        # /health remains open
        assert tc.get("/health").status_code == 200

        # /v1/symbols requires auth
        unauth = tc.get("/v1/symbols")
        assert unauth.status_code == 401
        assert unauth.json()["error"]["code"] == "UNAUTHORIZED"

        # Valid via X-API-Key
        assert tc.get("/v1/symbols", headers={"X-API-Key": "secret-key-123"}).status_code == 200
        # Valid via Bearer
        assert tc.get("/v1/symbols", headers={"Authorization": "Bearer secret-key-123"}).status_code == 200
        # Valid via query param
        assert tc.get("/v1/symbols?api_key=secret-key-123").status_code == 200

    get_settings.cache_clear()
