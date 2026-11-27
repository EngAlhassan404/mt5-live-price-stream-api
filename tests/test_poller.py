"""Tests for the async Poller implementation and per-user subscription isolation."""

from __future__ import annotations

import asyncio
import pytest

from mt5_stream.config import settings
from mt5_stream.models import AssetClass, TickQuote
from mt5_stream.poller import Poller


@pytest.mark.asyncio
async def test_poller_refresh_and_subscription_isolation(monkeypatch):
    monkeypatch.setattr(settings, "mock_mt5", True)
    monkeypatch.setattr(settings, "refresh_interval_seconds", 0.5)

    poller = Poller()
    # Ensure clean state if singleton was used previously
    poller._subscriptions.clear()
    poller._queues.clear()
    poller._cache.clear()

    await poller.start()
    try:
        sub1 = await poller.subscribe(["EURUSD", "XAUUSD"])
        sub2 = await poller.subscribe(["USOIL", "MY_CUSTOM"])
        assert isinstance(sub1, int)
        assert isinstance(sub2, int)
        assert sub1 != sub2

        q1 = poller.get_queue(sub1)
        q2 = poller.get_queue(sub2)

        # Wait for ticks from the background loop
        received1 = set()
        for _ in range(2):
            tick = await asyncio.wait_for(q1.get(), timeout=2.0)
            assert isinstance(tick, TickQuote)
            assert tick.canonical_symbol in {"EURUSD", "XAUUSD"}
            received1.add(tick.canonical_symbol)
        assert received1 == {"EURUSD", "XAUUSD"}

        received2 = set()
        for _ in range(2):
            tick = await asyncio.wait_for(q2.get(), timeout=2.0)
            assert isinstance(tick, TickQuote)
            assert tick.canonical_symbol in {"WTI", "MY_CUSTOM"}
            received2.add(tick.canonical_symbol)
        assert received2 == {"WTI", "MY_CUSTOM"}

        # Cache helpers
        latest_eur = poller.get_latest("eurusd")
        assert latest_eur is not None
        assert latest_eur.canonical_symbol == "EURUSD"
        assert latest_eur.asset_class == AssetClass.forex

        batch = poller.get_batch(["EURUSD", "USOIL", "UNKNOWN_MISSING"])
        assert {q.canonical_symbol for q in batch} == {"EURUSD", "WTI"}

        await poller.unsubscribe(sub1)
        await poller.unsubscribe(sub2)
        with pytest.raises(KeyError):
            poller.get_queue(sub1)
    finally:
        await poller.stop()
