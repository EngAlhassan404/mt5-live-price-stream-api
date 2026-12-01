"""Async poller for the MT5 Live Price Stream API.

Implements a background task that fetches tick data every ``settings.refresh_interval_seconds``
using :class:`~mt5_stream.mt5_client.MT5Client`. The poller maintains an in‑memory cache of the
latest ``TickQuote`` per symbol and provides a simple pub‑sub hub where each subscriber gets
its own ``asyncio.Queue`` of updates only for the symbols it requested.

The public interface matches the contract described in ``docs/ARCHITECTURE.md`` and is used
by the FastAPI ``app`` lifecycle hooks.
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Dict, List, Set

from .config import settings
from .models import TickQuote
from .mt5_client import mt5_client
from .symbols import SymbolRegistry
from .telemetry import telemetry

log = logging.getLogger(__name__)


class Poller:
    """Singleton poller that runs a periodic fetch loop.

    Usage pattern:
    ```
    poller = Poller()
    await poller.start()
    subscriber_id = await poller.subscribe(["EURUSD", "XAUUSD"])
    queue = poller.get_queue(subscriber_id)
    # consumer reads from ``queue``
    await poller.unsubscribe(subscriber_id)
    await poller.stop()
    ```
    """

    _instance: "Poller | None" = None

    def __new__(cls) -> "Poller":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        # Guard against repeated __init__ calls due to singleton pattern.
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self._task: asyncio.Task | None = None
        self._running = asyncio.Event()
        self._configuration_changed = asyncio.Event()
        # latest tick per canonical symbol
        self._cache: Dict[str, TickQuote] = {}
        # subscriber_id -> set of canonical symbols they're interested in
        self._subscriptions: Dict[int, Set[str]] = {}
        # subscriber_id -> asyncio.Queue of TickQuote objects
        self._queues: Dict[int, asyncio.Queue[TickQuote]] = {}
        self._next_sub_id = 1

    # ---------------------------------------------------------------------
    # Lifecycle management
    # ---------------------------------------------------------------------
    async def start(self) -> None:
        """Start the background polling loop.

        The method is idempotent – calling it multiple times has no effect.
        """
        if self._task and not self._task.done():
            return
        self._configuration_changed = asyncio.Event()
        self._running.set()
        self._task = asyncio.create_task(self._run_loop(), name="mt5-poller")
        log.info(
            "Price feed started in %s mode (scheduled interval: %s seconds)",
            settings.stream_mode,
            settings.refresh_interval_seconds,
        )

    async def stop(self) -> None:
        """Signal the loop to stop and wait for it to finish."""
        self._running.clear()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        try:
            telemetry.save_report()
        except Exception as exc:  # pragma: no cover
            log.warning("Failed to save final session report: %s", exc)
        log.info("Poller stopped")

    # ---------------------------------------------------------------------
    # Subscription API
    # ---------------------------------------------------------------------
    async def subscribe(self, symbols: List[str]) -> int:
        """Register a new subscriber for *symbols* and return a unique subscriber ID.

        ``symbols`` may contain any user‑provided strings; they are resolved via
        :meth:`SymbolRegistry.resolve`. The subscriber will receive ``TickQuote`` objects
        only for the canonical symbols returned.
        """
        sub_id = self._next_sub_id
        self._next_sub_id += 1
        resolved = {SymbolRegistry.resolve(s).canonical_symbol for s in symbols}
        self._subscriptions[sub_id] = resolved
        self._queues[sub_id] = asyncio.Queue(maxsize=100)
        log.debug("Subscriber %s added for symbols %s", sub_id, resolved)
        return sub_id

    async def unsubscribe(self, subscriber_id: int) -> None:
        """Remove a subscriber and discard its queue."""
        self._subscriptions.pop(subscriber_id, None)
        q = self._queues.pop(subscriber_id, None)
        if q:
            # Drain the queue to let awaiting consumers finish.
            while not q.empty():
                q.get_nowait()
        log.debug("Subscriber %s removed", subscriber_id)

    def get_queue(self, subscriber_id: int) -> asyncio.Queue[TickQuote]:
        """Return the ``asyncio.Queue`` associated with *subscriber_id*.

        The caller is responsible for awaiting ``queue.get()``.
        """
        return self._queues[subscriber_id]

    # ---------------------------------------------------------------------
    # Cache access helpers
    # ---------------------------------------------------------------------
    def get_latest(self, symbol: str) -> TickQuote | None:
        """Return the most recent cached ``TickQuote`` for *symbol* (canonical).

        Returns ``None`` if the symbol has never been fetched.
        """
        key = SymbolRegistry.resolve(symbol).canonical_symbol
        return self._cache.get(key)

    def get_batch(self, symbols: List[str]) -> List[TickQuote]:
        """Return a list of the latest cached quotes for the provided *symbols*.

        Missing symbols are omitted from the result.
        """
        result: List[TickQuote] = []
        for s in symbols:
            q = self.get_latest(s)
            if q:
                result.append(q)
        return result

    async def publish_tick(self, tick: TickQuote) -> bool:
        """Cache and dispatch a pushed tick, rejecting older data for the same symbol."""
        key = tick.canonical_symbol
        previous = self._cache.get(key)
        if previous is not None and tick.timestamp_ms < previous.timestamp_ms:
            return False

        self._cache[key] = tick
        for subscriber_id, symbols in self._subscriptions.items():
            if key not in symbols:
                continue
            queue = self._queues[subscriber_id]
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(tick)
        return True

    def notify_configuration_changed(self, *, clear_cache: bool = False) -> None:
        """Wake the scheduler after live settings or feed-mode changes."""
        if clear_cache:
            self._cache.clear()
            for queue in self._queues.values():
                while not queue.empty():
                    queue.get_nowait()
        self._configuration_changed.set()

    # ---------------------------------------------------------------------
    # Internal polling loop
    # ---------------------------------------------------------------------
    async def _run_loop(self) -> None:
        """Background task that fetches ticks and dispatches them to subscribers.

        Scheduled mode reads live settings each cycle. Realtime mode sleeps until a
        configuration change because ticks arrive through the authenticated ingest API.
        """
        while self._running.is_set():
            if settings.stream_mode != "scheduled":
                self._configuration_changed.clear()
                if settings.stream_mode == "scheduled":
                    continue
                await self._configuration_changed.wait()
                continue

            poll_start = time.perf_counter()
            interval = settings.refresh_interval_seconds
            default_syms = {
                SymbolRegistry.resolve(s).canonical_symbol for s in settings.default_symbols
            }
            # Determine the union of default symbols and all subscribed symbols.
            all_symbols = set(default_syms)
            for subs in self._subscriptions.values():
                all_symbols.update(subs)

            fetched_ticks: List[TickQuote] = []
            poll_errors: List[str] = []

            # Fetch ticks one-by-one – MT5Client internally handles mock mode.
            for sym in sorted(all_symbols):
                try:
                    tick = mt5_client.get_tick(sym)
                    self._cache[sym] = tick
                    fetched_ticks.append(tick)
                    # Push to each interested subscriber.
                    for sub_id, sub_symbols in self._subscriptions.items():
                        if sym in sub_symbols:
                            try:
                                self._queues[sub_id].put_nowait(tick)
                            except asyncio.QueueFull:
                                # Drop oldest entry to keep queue fresh.
                                _ = self._queues[sub_id].get_nowait()
                                self._queues[sub_id].put_nowait(tick)
                except Exception as exc:  # pragma: no cover – defensive
                    msg = f"{sym}: {exc}"
                    poll_errors.append(msg)
                    log.error("Failed to fetch tick for %s: %s", sym, exc)

            duration_ms = (time.perf_counter() - poll_start) * 1000.0
            telemetry.record_poll(
                duration_ms=duration_ms,
                mt5_connected=bool(getattr(mt5_client, "_connected", False)),
                mock_mode=bool(getattr(mt5_client, "_mock", False)),
                ticks=fetched_ticks,
                errors=poll_errors,
            )
            telemetry.maybe_save_report()
            try:
                await asyncio.wait_for(self._configuration_changed.wait(), timeout=interval)
            except asyncio.TimeoutError:
                pass
            finally:
                self._configuration_changed.clear()

# Export a ready‑to‑use singleton for the FastAPI lifespan.
poller = Poller()
