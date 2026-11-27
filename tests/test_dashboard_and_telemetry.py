"""Tests for dashboard HTML, live telemetry, runtime settings, and report saving."""

from __future__ import annotations

from fastapi.testclient import TestClient

from mt5_stream.api.app import create_app


def test_dashboard_telemetry_settings_and_report(tmp_path, monkeypatch) -> None:
    from mt5_stream.config import settings

    monkeypatch.setattr(settings, "reports_dir", str(tmp_path / "reports"))
    monkeypatch.setattr(
        "mt5_stream.config.RUNTIME_SETTINGS_FILE",
        tmp_path / "runtime_settings.json",
    )

    app = create_app()
    with TestClient(app) as client:
        # Dashboard HTML
        resp_html = client.get("/dashboard")
        assert resp_html.status_code == 200
        assert "لوحة مراقبة وبث أسعار MT5 المباشرة" in resp_html.text

        # Telemetry
        resp_tel = client.get("/v1/telemetry")
        assert resp_tel.status_code == 200
        tel = resp_tel.json()
        assert "latency_ms" in tel
        assert "outages" in tel

        # Settings GET & PATCH
        resp_get = client.get("/v1/settings")
        assert resp_get.status_code == 200
        assert resp_get.json()["refresh_interval_seconds"] == settings.refresh_interval_seconds

        resp_patch = client.patch(
            "/v1/settings",
            json={"refresh_interval_seconds": 5.0, "default_symbols": ["EURUSD", "XAUUSD"]},
        )
        assert resp_patch.status_code == 200
        assert resp_patch.json()["default_symbols"] == ["EURUSD", "XAUUSD"]

        # Save report
        resp_save = client.post("/v1/reports/save")
        assert resp_save.status_code == 200
        files = resp_save.json()["files"]
        assert (tmp_path / "reports" / "latest_session_report.json").exists()
        assert (tmp_path / "reports" / "latest_session_report.md").exists()
        assert files["latest_md"].endswith("latest_session_report.md")
