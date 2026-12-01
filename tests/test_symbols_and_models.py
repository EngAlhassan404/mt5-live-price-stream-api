"""Tests for symbol resolution and Pydantic v2 data models."""

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

from mt5_stream.config import Settings
from mt5_stream.models import (
    AssetClass,
    BatchQuotesResponse,
    ErrorEnvelope,
    HeartbeatMessage,
    StreamSubscribeMessage,
    TickQuote,
)
from mt5_stream.mt5_client import MT5Client
from mt5_stream.symbols import SymbolRegistry


def test_default_symbol_resolution():
    # Major Forex pairs
    for pair in ("EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD"):
        info = SymbolRegistry.resolve(pair)
        assert info.symbol == pair
        assert info.canonical_symbol == pair
        assert info.asset_class == AssetClass.forex

    # Gold
    gold = SymbolRegistry.resolve("XAUUSD")
    assert gold.canonical_symbol == "XAUUSD"
    assert gold.asset_class == AssetClass.metal

    # Oil (aliases USOIL -> WTI, UKOIL -> BRENT)
    wti = SymbolRegistry.resolve("USOIL")
    brent = SymbolRegistry.resolve("UKOIL")
    assert wti.canonical_symbol == "WTI"
    assert brent.canonical_symbol == "BRENT"
    assert wti.asset_class == AssetClass.energy
    assert brent.asset_class == AssetClass.energy


def test_symbol_normalization_suffix_and_custom():
    # Case & whitespace normalization
    norm = SymbolRegistry.resolve("  eurusd  ")
    assert norm.canonical_symbol == "EURUSD"
    assert norm.asset_class == AssetClass.forex

    # Broker suffix matching
    suffixed = SymbolRegistry.resolve("EURUSD.pro")
    assert suffixed.symbol == "EURUSD.PRO"
    assert suffixed.canonical_symbol == "EURUSD"
    assert suffixed.asset_class == AssetClass.forex

    # Custom pass-through symbol
    custom = SymbolRegistry.resolve("MY_CUSTOM_PAIR")
    assert custom.symbol == "MY_CUSTOM_PAIR"
    assert custom.canonical_symbol == "MY_CUSTOM_PAIR"
    assert custom.asset_class == AssetClass.custom


def test_symbol_resolution_supports_broker_suffix_variants():
    for symbol in ("EURUSDm", "EURUSD.pro", "EURUSD_ecn", "XAUUSD.raw", "GOLD.a", "USOIL.cash"):
        info = SymbolRegistry.resolve(symbol)
        assert info.canonical_symbol in {"EURUSD", "XAUUSD", "WTI"}
    assert SymbolRegistry.matches_broker_symbol("BTCUSD", "BTCUSDm")


def test_mock_setting_trims_whitespace():
    assert Settings(_env_file=None, mock_mt5="false ").mock_mt5 is False
    assert Settings(_env_file=None, mock_mt5=" true ").mock_mt5 is True


def test_mt5_symbol_resolution_uses_available_broker_symbols(monkeypatch):
    class FakeMT5:
        symbols = [
            SimpleNamespace(name="EURUSD.pro"),
            SimpleNamespace(name="EURUSDm"),
            SimpleNamespace(name="BTCUSDm"),
            SimpleNamespace(name="GBPUSD.raw"),
        ]

        @staticmethod
        def symbol_select(name, _enable):
            return name in {"EURUSDm", "BTCUSDm"}

        @classmethod
        def symbols_get(cls):
            return cls.symbols

    monkeypatch.setattr("mt5_stream.mt5_client.mt5", FakeMT5)
    client = object.__new__(MT5Client)
    assert client._resolve_mt5_symbol("EURUSD") == "EURUSDm"
    assert client._resolve_mt5_symbol("BTCUSD") == "BTCUSDm"


def test_list_defaults_contains_all_ten():
    defaults = SymbolRegistry.list_defaults()
    names = {s.canonical_symbol for s in defaults}
    assert len(defaults) == 10
    assert {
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
    }.issubset(names)


def test_models_validation_and_serialization():
    now = datetime.now(timezone.utc)
    tq = TickQuote(
        symbol="EURUSD",
        canonical_symbol="EURUSD",
        asset_class=AssetClass.forex,
        bid=1.1000,
        ask=1.1002,
        mid=1.1001,
        spread=0.0002,
        digits=5,
        volume=100,
        timestamp_utc=now,
        timestamp_ms=1701086400000,
        source="mock",
    )
    dumped = tq.model_dump()
    assert dumped["symbol"] == "EURUSD"
    assert dumped["asset_class"] == AssetClass.forex
    assert dumped["source"] == "mock"

    sub = StreamSubscribeMessage(client_id="client-1", symbols=["EURUSD", "XAUUSD"])
    assert sub.action == "subscribe"

    hb = HeartbeatMessage(timestamp_utc=now, interval_seconds=15.0)
    assert hb.interval_seconds == 15.0

    err = ErrorEnvelope(error={"code": "UNAUTHORIZED", "message": "Invalid key", "status": 401})
    assert err.error["code"] == "UNAUTHORIZED"

    batch = BatchQuotesResponse(quotes=[tq], generated_at=now)
    assert len(batch.quotes) == 1
