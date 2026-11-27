"""Configuration settings for MT5 Live Price Stream API.

Uses Pydantic Settings (pydantic-settings) to read from environment variables or .env.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, List, Optional

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """Application configuration loaded from environment variables or a .env file.

    All defaults are provided for development; production should override via env.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Refresh and heartbeat intervals (seconds)
    refresh_interval_seconds: float = Field(
        5.0,
        description="Polling interval in seconds for fetching latest MT5 tick data.",
        ge=0.5,
    )
    heartbeat_interval_seconds: float = Field(
        15.0,
        description="Heartbeat interval in seconds for WS/SSE streaming connections.",
        ge=1.0,
    )

    # MetaTrader5 connection details – optional because MT5 may be started locally without credentials.
    mt5_path: Optional[str] = Field(
        None,
        description="Full path to the MetaTrader5 terminal executable if a custom location is required.",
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
        default_factory=lambda: [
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
        ]
    )

    # Toggle mock mode – useful for CI / local dev when MT5 is unavailable.
    mock_mt5: bool = Field(
        False,
        description="When true, the MT5 client uses a deterministic mock driver instead of the real MetaTrader5 library.",
    )

    # Server settings
    host: str = Field("0.0.0.0", description="Bind host for uvicorn.")
    port: int = Field(8000, description="Bind port for uvicorn.")
    log_level: str = Field("info", description="Logging level.")

    @field_validator("mt5_login", mode="before")
    @classmethod
    def _empty_login_to_none(cls, v: Any) -> Optional[int]:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        return int(v)

    @field_validator("api_keys", mode="before")
    @classmethod
    def _parse_api_keys(cls, v: Any) -> List[SecretStr]:
        if v is None:
            return []
        if isinstance(v, list):
            return [k if isinstance(k, SecretStr) else SecretStr(str(k).strip()) for k in v if str(k).strip()]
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


# Export a singleton Settings instance for the rest of the package.
settings = Settings()
