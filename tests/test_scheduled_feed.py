"""Tests for scheduled MT5 polling configuration and API behavior."""

from __future__ import annotations

from fastapi.testclient import TestClient

from mt5_stream.api.app import create_app
from mt5_stream.config import Settings, load_runtime_overrides, save_runtime_overrides


def test_legacy_realtime_setting_is_ignored(tmp_path, monkeypatch):
    runtime_settings = tmp_path / "runtime_settings.json"
    monkeypatch.setattr("mt5_stream.config.RUNTIME_SETTINGS_FILE", runtime_settings)
    monkeypatch.setenv("STREAM_MODE", "realtime")
    runtime_settings.write_text(
        '{"stream_mode":"realtime","refresh_interval_seconds":1.0}',
        encoding="utf-8",
    )

    configured = Settings(_env_file=None)
    load_runtime_overrides(configured)

    assert configured.refresh_interval_seconds == 1.0
    assert not hasattr(configured, "stream_mode")

    save_runtime_overrides(configured)
    assert "stream_mode" not in runtime_settings.read_text(encoding="utf-8")


def test_api_is_scheduled_only_and_rejects_mode_switches():
    with TestClient(create_app()) as client:
        settings_response = client.get("/v1/settings")
        assert settings_response.status_code == 200
        assert settings_response.json()["stream_mode"] == "scheduled"

        rejected_mode = client.patch("/v1/settings", json={"stream_mode": "realtime"})
        assert rejected_mode.status_code == 422

        missing_ingestion_route = client.post("/v1/ingest/tick", json={})
        assert missing_ingestion_route.status_code == 404

        dashboard = client.get("/dashboard")
        assert dashboard.status_code == 200
        assert "Expert Advisor" in dashboard.text
        assert "cfgStreamMode" not in dashboard.text
