"""
mt5_stream — MT5 Live Price Stream API
=======================================

A FastAPI service that connects to a local MetaTrader 5 terminal on Windows,
polls live tick data every 5 seconds (configurable), and distributes prices via:

  - REST snapshot  : GET /v1/quotes, GET /v1/quotes/{symbol}
  - WebSocket      : WS  /v1/ws
  - Server-Sent Events: GET /v1/stream/sse
  - Export         : GET /v1/export?format=json|csv|ndjson

Supported assets (default):
  Forex : EURUSD, GBPUSD, USDJPY, USDCHF, USDCAD, AUDUSD, NZDUSD
  Metal : XAUUSD (Gold)
  Energy: WTI (USOIL), BRENT (UKOIL)
  Custom: Any MT5 broker symbol passed by the user at runtime.

Public re-exports (for downstream import convenience):
  from mt5_stream import TickQuote, BatchQuotesResponse, AssetClass, SymbolInfo
"""

__version__ = "1.0.0"
__all__ = [
    "__version__",
    "TickQuote",
    "BatchQuotesResponse",
    "AssetClass",
    "SymbolInfo",
    "StreamSubscribeMessage",
    "HeartbeatMessage",
    "ErrorEnvelope",
]

# ---------------------------------------------------------------------------
# Lazy imports — the models module is owned by @mt5-dev.
# These will be available once models.py is in place.
# ---------------------------------------------------------------------------
try:
    from mt5_stream.models import (  # noqa: F401
        AssetClass,
        BatchQuotesResponse,
        ErrorEnvelope,
        HeartbeatMessage,
        StreamSubscribeMessage,
        SymbolInfo,
        TickQuote,
    )
except ImportError:
    # models.py not yet implemented — package still importable for config/setup
    pass
