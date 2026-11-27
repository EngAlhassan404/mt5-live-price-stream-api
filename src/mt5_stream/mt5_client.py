"""MetaTrader5 client wrapper for the MT5 Live Price Stream API.

Provides a thin adapter over the official `MetaTrader5` Python package with a deterministic
mock implementation that is used when the environment variable ``MOCK_MT5`` is true or the
real MT5 terminal is not reachable. All public methods return Pydantic ``TickQuote``
instances matching the contract in ``ARCHITECTURE.md``.
"""

from __future__ import annotations

import datetime as _dt
import random
import time
from typing import Optional

try:
    import MetaTrader5 as mt5  # type: ignore[import]
except ImportError:  # pragma: no cover - allows mock mode without MT5 installed
    mt5 = None

from .config import settings
from .models import AssetClass, TickQuote
from .symbols import SymbolRegistry


class MT5Client:
    """Adapter for the local MetaTrader5 terminal.

    The client is a singleton used by the ``Poller``. It lazily connects on the first
    request and re‑uses the connection for the lifetime of the process. In mock mode a
    deterministic pseudo‑random generator produces realistic‑looking quotes without any
    external dependency.
    """

    _instance: Optional["MT5Client"] = None

    def __new__(cls) -> "MT5Client":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        # ``__init__`` may be called multiple times due to the singleton pattern – guard it.
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self._connected = False
        self._mock = settings.mock_mt5
        if not self._mock:
            self._connect()
        else:
            # Seed deterministic generator for reproducible mock data.
            self._rand = random.Random(42)

    # ---------------------------------------------------------------------
    # Connection handling
    # ---------------------------------------------------------------------
    def _connect(self) -> None:
        """Attempt to connect to the local MT5 terminal.

        The function respects ``settings.mt5_path`` (custom exe) and ``settings.mt5_login``
        if they are provided. Failure is logged via ``print`` – in production a proper
        logger would be used.
        """
        if mt5 is None:
            print("[MT5Client] MetaTrader5 package not available; switching to mock mode.")
            self._mock = True
            self._rand = random.Random(42)
            return
        init_kwargs = {}
        if settings.mt5_path:
            init_kwargs["path"] = settings.mt5_path
        if settings.mt5_login is not None:
            init_kwargs["login"] = settings.mt5_login
            init_kwargs["password"] = settings.mt5_password.get_secret_value() if settings.mt5_password else ""
            init_kwargs["server"] = settings.mt5_server or ""
        self._connected = mt5.initialize(**init_kwargs)
        if not self._connected:
            print("[MT5Client] Failed to connect to MetaTrader5: ", mt5.last_error())
            # Keep _mock=False when MetaTrader5 is installed and MOCK_MT5=false
            # so telemetry logs real outages and auto-reconnects on the next poll.
        else:
            print("[MT5Client] Connected to MetaTrader5 terminal.")

    def _ensure_connection(self) -> None:
        if self._mock:
            return
        if not self._connected:
            self._connect()
        elif mt5 is not None and mt5.terminal_info() is None:
            self._connected = False
            self._connect()

    def _resolve_mt5_symbol(self, symbol: str) -> str:
        """Resolve a canonical symbol (e.g. WTI, EURUSD) to the broker's MT5 Market Watch name."""
        if mt5.symbol_select(symbol, True):
            return symbol
        # Try known aliases for energy/metal
        alias_candidates = {
            "WTI": ["USOIL", "XTIUSD", "WTIUSD", "CL", "USOUSD"],
            "BRENT": ["UKOIL", "XBRUSD", "BRN", "BRENTUSD"],
            "XAUUSD": ["GOLD", "XAUUSDm", "XAUUSD.pro"],
        }
        for cand in alias_candidates.get(symbol.upper(), []):
            if mt5.symbol_select(cand, True):
                return cand
        # Fallback: match any broker symbol starting with the canonical name (e.g. EURUSDm, EURUSD.pro)
        all_syms = mt5.symbols_get() or []
        upper = symbol.upper()
        for s in all_syms:
            name_u = s.name.upper()
            if name_u == upper or (name_u.startswith(upper) and len(name_u) <= len(upper) + 5):
                if mt5.symbol_select(s.name, True):
                    return s.name
        raise ValueError(f"Symbol '{symbol}' not available in MT5 terminal.")

    # ---------------------------------------------------------------------
    # Public API – fetching a single tick
    # ---------------------------------------------------------------------
    def get_tick(self, symbol: str) -> TickQuote:
        """Return a ``TickQuote`` for *symbol*.

        In real mode the function queries ``mt5.symbol_info_tick`` and translates the
        fields. In mock mode a deterministic pseudo‑random price stream is generated.
        """
        self._ensure_connection()
        if self._mock:
            return self._mock_tick(symbol)
        if not self._connected:
            raise RuntimeError("MT5 terminal is not connected.")
        broker_symbol = self._resolve_mt5_symbol(symbol)
        tick = mt5.symbol_info_tick(broker_symbol)
        if tick is None:
            raise RuntimeError(f"Failed to retrieve tick for symbol '{broker_symbol}'.")
        # Resolve canonical info for asset classification and digit handling.
        info = SymbolRegistry.resolve(symbol)
        timestamp = _dt.datetime.fromtimestamp(tick.time, tz=_dt.timezone.utc)
        return TickQuote(
            symbol=broker_symbol,
            canonical_symbol=info.canonical_symbol,
            asset_class=info.asset_class,
            bid=tick.bid,
            ask=tick.ask,
            mid=(tick.bid + tick.ask) / 2,
            spread=tick.ask - tick.bid,
            digits=info.digits,
            volume=getattr(tick, "volume", None),
            timestamp_utc=timestamp,
            timestamp_ms=int(timestamp.timestamp() * 1000),
            source="mt5",
        )

    # ---------------------------------------------------------------------
    # Mock implementation
    # ---------------------------------------------------------------------
    def _mock_tick(self, symbol: str) -> TickQuote:
        """Generate a deterministic mock ``TickQuote``.

        The mock uses a per‑symbol seeded random generator to keep price evolution stable
        across calls within the same process.
        """
        # Derive a stable seed from the symbol name.
        seed = sum(ord(c) for c in symbol) + int(time.time() // settings.refresh_interval_seconds)
        rnd = random.Random(seed)
        base_price = rnd.uniform(1.0, 2.0) * 100  # rough range 100‑200 for forex, etc.
        # Simple spread simulation.
        spread = rnd.uniform(0.0001, 0.0010) * 100
        bid = round(base_price - spread / 2, 5)
        ask = round(base_price + spread / 2, 5)
        now = _dt.datetime.now(_dt.timezone.utc)
        info = SymbolRegistry.resolve(symbol)
        return TickQuote(
            symbol=symbol,
            canonical_symbol=info.canonical_symbol,
            asset_class=info.asset_class,
            bid=bid,
            ask=ask,
            mid=round((bid + ask) / 2, 5),
            spread=round(ask - bid, 5),
            digits=info.digits,
            volume=None,
            timestamp_utc=now,
            timestamp_ms=int(now.timestamp() * 1000),
            source="mock",
        )

    # ---------------------------------------------------------------------
    # Cleanup – not strictly required but nice for graceful shutdowns.
    # ---------------------------------------------------------------------
    def shutdown(self) -> None:
        if not self._mock and self._connected:
            mt5.shutdown()
            self._connected = False
            print("[MT5Client] Connection to MetaTrader5 terminated.")

# Export a singleton instance for the rest of the package.
mt5_client = MT5Client()
