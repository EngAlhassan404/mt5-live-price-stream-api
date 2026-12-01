"""Configuration settings for MT5 Live Price Stream API.

Uses Pydantic Settings (pydantic-settings) to read from environment variables or .env.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Annotated, Any, List, Literal, Optional

from pydantic import Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# Edit these defaults here. Environment variables, .env, and persisted runtime settings
# can override them.
REFRESH_INTERVAL_SECONDS = 5.0
HEARTBEAT_INTERVAL_SECONDS = 15.0
OUTAGE_THRESHOLD_SECONDS = 15.0
REPORT_SAVE_INTERVAL_SECONDS = 30.0
STREAM_MODE: Literal["realtime", "scheduled"] = "realtime"
DEFAULT_SYMBOLS = (
    "EURUSD",
    "GBPUSD",
    "USDJPY",
    "USDCHF",
    "USDCAD",
    "AUDUSD",
    "NZDUSD",
    "XAUUSD",
    "WTI",
    "BRENT",
)
MOCK_MT5 = False
HOST = "0.0.0.0"
PORT = 8000
LOG_LEVEL = "info"
REPORTS_DIR = "reports"
log = logging.getLogger(__name__)


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or a .env file.

    All defaults are provided for development; production should override via env.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
        validate_assignment=True,
    )

    # Refresh and heartbeat intervals (seconds)
    refresh_interval_seconds: float = Field(
        REFRESH_INTERVAL_SECONDS,
        description="Polling interval in seconds when stream_mode is scheduled.",
        ge=0.5,
    )
    stream_mode: Literal["realtime", "scheduled"] = Field(
        STREAM_MODE,
        description=(
            "realtime receives tick events pushed by the MT5 Expert Advisor; "
            "scheduled polls MT5 at refresh_interval_seconds."
        ),
    )
    heartbeat_interval_seconds: float = Field(
        HEARTBEAT_INTERVAL_SECONDS,
        description="Heartbeat interval in seconds for WS/SSE streaming connections.",
        ge=1.0,
    )

    # MetaTrader5 connection details – optional because MT5 may be started locally
    # without credentials.
    mt5_path: Optional[str] = Field(
        None,
        description=(
            "Full path to the MetaTrader5 terminal executable if a custom location is required."
        ),
    )
    mt5_login: Optional[int] = Field(
        None,
        description="Login number for the MT5 account (integer).",
    )
    mt5_password: Optional[SecretStr] = Field(
        None,
        description="Password for the MT5 account. Stored as SecretStr for safety.",
    )
    mt5_server: Optional[str] = Field(
        None,
        description="Server name for the MT5 account.",
    )

    # API authentication for external clients
    api_keys: Annotated[List[SecretStr], NoDecode] = Field(
        default_factory=list,
        description="List of valid API keys. If empty, API operates in open mode for local dev.",
    )

    # Default symbols that the service publishes when no subscription is provided.
    default_symbols: Annotated[List[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_SYMBOLS)
    )

    # Toggle mock mode – useful for CI / local dev when MT5 is unavailable.
    mock_mt5: bool = Field(
        MOCK_MT5,
        description=(
            "When true, the MT5 client uses a deterministic mock driver instead of "
            "the real MetaTrader5 library."
        ),
    )

    # Server settings
    host: str = Field(HOST, description="Bind host for uvicorn.")
    port: int = Field(PORT, description="Bind port for uvicorn.")
    log_level: str = Field(LOG_LEVEL, description="Logging level.")

    # Telemetry & reporting settings
    outage_threshold_seconds: float = Field(
        OUTAGE_THRESHOLD_SECONDS,
        description="Gap in seconds beyond which a poll delay is logged as a stall/outage.",
        ge=2.0,
    )
    report_save_interval_seconds: float = Field(
        REPORT_SAVE_INTERVAL_SECONDS,
        description="How often (seconds) the live session report is flushed to disk.",
        ge=5.0,
    )
    reports_dir: str = Field(
        REPORTS_DIR,
        description="Directory where live session JSON and Markdown reports are saved.",
    )

    @field_validator("mt5_login", mode="before")
    @classmethod
    def _empty_login_to_none(cls, v: Any) -> Optional[int]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return int(v.strip()) if isinstance(v, str) else int(v)

    @field_validator("mock_mt5", mode="before")
    @classmethod
    def _trim_mock_mt5(cls, v: Any) -> Any:
        return v.strip() if isinstance(v, str) else v

    @field_validator("api_keys", mode="before")
    @classmethod
    def _parse_api_keys(cls, v: Any) -> List[SecretStr]:
        if v is None:
            return []
        if isinstance(v, list):
            return [
                k if isinstance(k, SecretStr) else SecretStr(str(k).strip())
                for k in v
                if str(k).strip()
            ]
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return []
            if s.startswith("["):
                items = json.loads(s)
                return [SecretStr(str(k).strip()) for k in items if str(k).strip()]
            return [SecretStr(k.strip()) for k in s.split(",") if k.strip()]
        return []

    @field_validator("default_symbols", mode="before")
    @classmethod
    def _parse_default_symbols(cls, v: Any) -> List[str]:
        if v is None:
            return []
        if isinstance(v, list):
            return [str(s).strip() for s in v if str(s).strip()]
        if isinstance(v, str):
            s = v.strip()
            if not s:
                return []
            if s.startswith("["):
                return [str(x).strip() for x in json.loads(s) if str(x).strip()]
            return [x.strip() for x in s.split(",") if x.strip()]
        return []


RUNTIME_SETTINGS_FILE = Path("runtime_settings.json")


def load_runtime_overrides(target: Settings) -> None:
    """Apply persisted runtime overrides, warning and ignoring invalid files."""
    if not RUNTIME_SETTINGS_FILE.exists():
        return
    try:
        data = json.loads(RUNTIME_SETTINGS_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("runtime settings must contain a JSON object")
        allowed_keys = (
            "refresh_interval_seconds",
            "stream_mode",
            "heartbeat_interval_seconds",
            "outage_threshold_seconds",
            "report_save_interval_seconds",
            "default_symbols",
        )
        overrides = {key: data[key] for key in allowed_keys if key in data}
        target.__class__.model_validate({**target.model_dump(), **overrides})
    except (OSError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        log.warning("Ignoring invalid runtime settings file %s: %s", RUNTIME_SETTINGS_FILE, exc)
        return

    for key, value in overrides.items():
        setattr(target, key, value)


def save_runtime_overrides(target: Settings) -> None:
    """Persist mutable runtime settings to runtime_settings.json."""
    payload = {
        "refresh_interval_seconds": target.refresh_interval_seconds,
        "stream_mode": target.stream_mode,
        "heartbeat_interval_seconds": target.heartbeat_interval_seconds,
        "outage_threshold_seconds": target.outage_threshold_seconds,
        "report_save_interval_seconds": target.report_save_interval_seconds,
        "default_symbols": list(target.default_symbols),
    }
    RUNTIME_SETTINGS_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


# Export a singleton Settings instance for the rest of the package.
settings = Settings()
load_runtime_overrides(settings)
