"""Tests for the MT5 Expert Advisor real-time ingestion flow."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi.testclient import TestClient

from mt5_stream.api.app import create_app
from mt5_stream.config import (
    Settings,
    load_runtime_overrides,
    save_runtime_overrides,
    settings,
)
from mt5_stream.poller import poller
from mt5_stream.telemetry import telemetry


def test_stream_mode_is_persisted_and_validated(tmp_path, monkeypatch, caplog):
    runtime_settings = tmp_path / "runtime_settings.json"
    monkeypatch.setattr("mt5_stream.config.RUNTIME_SETTINGS_FILE", runtime_settings)
    configured = Settings(_env_file=None, stream_mode="scheduled")
    save_runtime_overrides(configured)

    restarted = Settings(_env_file=None, stream_mode="realtime")
    load_runtime_overrides(restarted)
    assert restarted.stream_mode == "scheduled"

    runtime_settings.write_text('{"stream_mode":"invalid"}', encoding="utf-8")
    fallback = Settings(_env_file=None, stream_mode="realtime")
    load_runtime_overrides(fallback)
    assert fallback.stream_mode == "realtime"
    assert "Ignoring invalid runtime settings file" in caplog.text


def test_realtime_ingestion_switches_feed_and_broadcasts_ticks(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "api_keys", [])
    monkeypatch.setattr(
        "mt5_stream.config.RUNTIME_SETTINGS_FILE",
        tmp_path / "runtime_settings.json",
    )
    monkeypatch.setattr(settings, "stream_mode", "scheduled")
    poller._cache.clear()
    telemetry.reset()

    with TestClient(create_app()) as client:
        settings_response = client.patch(
            "/v1/settings",
            json={"stream_mode": "realtime", "refresh_interval_seconds": 0.5},
        )
        assert settings_response.status_code == 200
        assert settings_response.json()["stream_mode"] == "realtime"

        with client.websocket_connect("/v1/ws") as websocket:
            websocket.send_json({"action": "subscribe", "symbols": ["EURUSD"]})
            assert websocket.receive_json()["event"] == "subscribed"

            tick_time_ms = int(datetime.now(timezone.utc).timestamp() * 1000)
            response = client.post(
                "/v1/ingest/tick",
                json={
                    "symbol": "EURUSD.pro",
                    "bid": 1.1,
                    "ask": 1.1002,
                    "timestamp_ms": tick_time_ms,
                    "digits": 5,
                    "volume": 2,
                },
            )
            assert response.status_code == 202
            assert websocket.receive_json()["data"]["source"] == "mt5_realtime"

            stale = client.post(
                "/v1/ingest/tick",
                json={
                    "symbol": "EURUSD.pro",
                    "bid": 1.0999,
                    "ask": 1.1001,
                    "timestamp_ms": tick_time_ms - 1,
                    "digits": 5,
                },
            )
            assert stale.status_code == 409

        quote_response = client.get("/v1/quotes?symbols=EURUSD")
        quote = quote_response.json()["quotes"][0]
        assert quote["symbol"] == "EURUSD.PRO"
        assert quote["canonical_symbol"] == "EURUSD"
        assert quote["timestamp_ms"] == tick_time_ms

        heartbeat = client.post("/v1/ingest/heartbeat")
        assert heartbeat.status_code == 202
        telemetry_response = client.get("/v1/telemetry")
        assert telemetry_response.json()["total_ticks_received"] == 1
        assert telemetry_response.json()["mt5_connected"] is True

        scheduled = client.patch("/v1/settings", json={"stream_mode": "scheduled"})
        assert scheduled.json()["stream_mode"] == "scheduled"
        rejected = client.post(
            "/v1/ingest/tick",
            json={
                "symbol": "EURUSD",
                "bid": 1.1,
                "ask": 1.1002,
                "timestamp_ms": tick_time_ms + 1,
                "digits": 5,
            },
        )
        assert rejected.status_code == 409
