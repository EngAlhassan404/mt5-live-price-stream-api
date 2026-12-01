"""Pydantic models and enums for the MT5 Live Price Stream API.

These definitions follow the contracts outlined in docs/ARCHITECTURE.md.
"""

from __future__ import annotations

import enum
from datetime import datetime
from typing import List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AssetClass(str, enum.Enum):
    """Classification of an asset type."""

    forex = "forex"
    metal = "metal"
    energy = "energy"
    custom = "custom"


class SymbolInfo(BaseModel):
    """Metadata about a tradable symbol."""

    model_config = ConfigDict(frozen=True)

    symbol: str = Field(..., description="Exact symbol name as used by MT5 (may include broker suffix).")
    canonical_symbol: str = Field(..., description="Standardised symbol name without broker suffix.")
    asset_class: AssetClass = Field(..., description="Asset classification.")
    description: Optional[str] = Field(None, description="Human‑readable description.")
    digits: int = Field(..., description="Number of decimal places for price formatting.")
    contract_size: Optional[float] = Field(None, description="Contract size for futures/CFDs if applicable.")


class TickQuote(BaseModel):
    """A single tick price quote for a symbol."""

    model_config = ConfigDict(frozen=True)

    symbol: str = Field(..., description="Original symbol identifier as requested.")
    canonical_symbol: str = Field(..., description="Standardised symbol identifier.")
    asset_class: AssetClass = Field(..., description="Asset class.")
    bid: float = Field(..., description="Bid price.")
    ask: float = Field(..., description="Ask price.")
    mid: float = Field(..., description="Mid price (average of bid and ask).")
    spread: float = Field(..., description="Spread = ask - bid.")
    digits: int = Field(..., description="Number of decimal digits for price formatting.")
    volume: Optional[int] = Field(None, description="Typical volume/tick size if available.")
    timestamp_utc: datetime = Field(..., description="Timestamp in ISO‑8601 UTC.")
    timestamp_ms: int = Field(..., description="Epoch milliseconds UTC integer.")
    source: str = Field(
        ...,
        description='"mt5_realtime", "mt5_scheduled", or "mock" depending on the active feed.',
    )


class MT5TickIngest(BaseModel):
    """Tick payload posted by the MT5 Expert Advisor in real-time mode."""

    symbol: str = Field(..., min_length=1, max_length=64)
    bid: float = Field(..., allow_inf_nan=False)
    ask: float = Field(..., allow_inf_nan=False)
    timestamp_ms: int = Field(..., ge=0, le=253402300799999)
    digits: int = Field(..., ge=0, le=12)
    volume: Optional[int] = Field(None, ge=0)

    @field_validator("symbol")
    @classmethod
    def _trim_symbol(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("symbol cannot be blank")
        return value.strip()


class StreamSubscribeMessage(BaseModel):
    """Message sent by a client to subscribe to a set of symbols.

    The server will start sending TickQuote objects on the same websocket/channel.
    """

    client_id: str = Field(..., description="Unique identifier for the client (e.g. UUID).")
    symbols: List[str] = Field(..., description="List of symbol strings the client wants.")
    action: Literal["subscribe"] = Field("subscribe", description="Action name – always 'subscribe'.")


class HeartbeatMessage(BaseModel):
    """Periodic heartbeat sent over streaming connections to keep them alive."""

    timestamp_utc: datetime = Field(..., description="Current UTC timestamp.")
    interval_seconds: float = Field(..., description="Heartbeat interval in seconds.")


class ErrorEnvelope(BaseModel):
    """Standard error response wrapper used by REST, WS and SSE APIs."""

    model_config = ConfigDict(extra="ignore")

    error: dict = Field(
        ...,
        description="Error details containing code, message, status, timestamp_utc, request_id.",
    )


class BatchQuotesResponse(BaseModel):
    """Response containing a batch of TickQuote objects.

    Used by the `/v1/quotes` snapshot endpoint.
    """

    quotes: List[TickQuote] = Field(..., description="List of tick quotes.")
    generated_at: datetime = Field(..., description="Timestamp when the batch was generated.")
