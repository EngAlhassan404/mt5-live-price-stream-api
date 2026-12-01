# MT5 Live Price Stream API — System Architecture

> **Owner:** `@architect` | **Version:** 1.0.0 | **Last Updated:** 2026-11-27  
> **Consumers:** `@mt5-dev`, `@api-dev`, `@docs-writer`, `@verifier`

---

## 1. Overview

The **MT5 Live Price Stream API** defaults to event-driven tick delivery from an MT5 Expert Advisor. An optional scheduled mode polls the running terminal through the Windows MetaTrader5 Python package. Both mutually exclusive feeds use the same quote cache, REST snapshots, WebSocket/SSE streams, and export formats.

```
MT5 Expert Advisor (OnTick) ── HTTP POST /v1/ingest/tick ─┐
         │                                                 │
         └── scheduled mode: mt5_client.py polling ────────┤
                                                           ▼
                                                   ┌─────────────────┐
                                                   │   Poller        │
                                                   │ cache + pub-sub │
                                                   └────────┬────────┘
                                                            │
                                                   FastAPI REST/WS/SSE
```

---

## 2. Module Map & Ownership

| File | Owner | Responsibility |
|:-----|:------|:---------------|
| `src/mt5_stream/__init__.py` | @architect | Package version & public re-exports |
| `src/mt5_stream/config.py` | @mt5-dev | Pydantic-settings env config |
| `src/mt5_stream/models.py` | @mt5-dev | Canonical Pydantic v2 data models |
| `src/mt5_stream/symbols.py` | @mt5-dev | Symbol registry & alias resolver |
| `src/mt5_stream/mt5_client.py` | @mt5-dev | MT5 terminal adapter + mock mode |
| `src/mt5_stream/poller.py` | @mt5-dev | Async polling loop + pub-sub hub |
| `src/mt5_stream/api/__init__.py` | @api-dev | API sub-package marker |
| `src/mt5_stream/api/auth.py` | @api-dev | X-API-Key / Bearer auth |
| `src/mt5_stream/api/exporters.py` | @api-dev | JSON / CSV / NDJSON formatters |
| `src/mt5_stream/api/routes_rest.py` | @api-dev | REST endpoint handlers |
| `src/mt5_stream/api/routes_stream.py` | @api-dev | WebSocket & SSE handlers |
| `src/mt5_stream/api/app.py` | @api-dev | FastAPI app factory & lifespan |
| `run.py` | @api-dev | Uvicorn entry point |
| `docs/ARCHITECTURE.md` | @architect | This document |
| `docs/MARKET_RESEARCH.md` | @researcher | Market & env research |
| `docs/API_REFERENCE.md` | @docs-writer | Full API docs |
| `docs/MT5_SETUP_AND_DEPLOYMENT.md` | @docs-writer | Setup guide |
| `docs/CLIENT_EXAMPLES.md` | @docs-writer | Client code samples |
| `README.md` | @docs-writer | Project overview |
| `tests/` | @verifier | pytest test suite |
| `pyproject.toml` | @architect | Project metadata & tool config |
| `requirements.txt` | @architect | Pinned dependencies |
| `.env.example` | @architect | Environment variable template |

---

## 3. Canonical Data Models (Pydantic v2)

### 3.1 `TickQuote` — Core price payload

```python
class TickQuote(BaseModel):
    symbol: str                  # Actual MT5 terminal symbol (e.g. "EURUSDm")
    canonical_symbol: str        # Normalized canonical name (e.g. "EURUSD")
    asset_class: AssetClass      # Literal["forex","metal","energy","custom"]
    bid: float
    ask: float
    mid: float                   # round((bid + ask) / 2, digits + 1)
    spread: float                # round(ask - bid, digits)
    digits: int                  # Decimal precision from MT5
    volume: int                  # Last tick volume
    timestamp_utc: str           # ISO-8601 UTC with Z, e.g. "2026-11-27T14:30:00.123Z"
    timestamp_ms: int            # Unix epoch milliseconds (int64)
    source: Literal["mt5_realtime", "mt5_scheduled", "mock"]
```

**Example JSON:**
```json
{
  "symbol": "EURUSD",
  "canonical_symbol": "EURUSD",
  "asset_class": "forex",
  "bid": 1.05824,
  "ask": 1.05838,
  "mid": 1.058310,
  "spread": 0.00014,
  "digits": 5,
  "volume": 12,
  "timestamp_utc": "2026-11-27T14:30:00.000Z",
  "timestamp_ms": 1795789800000,
  "source": "mt5_realtime"
}
```

### 3.2 `SymbolInfo`

```python
class SymbolInfo(BaseModel):
    canonical_symbol: str
    asset_class: AssetClass
    aliases: list[str]           # All recognized aliases
    mt5_symbol: str | None       # Resolved broker symbol (None if unavailable)
    available: bool              # Is symbol active in MT5 Market Watch?
```

### 3.3 `BatchQuotesResponse`

```python
class BatchQuotesResponse(BaseModel):
    quotes: list[TickQuote]
    timestamp_utc: str           # Batch response timestamp
    timestamp_ms: int
    source: Literal["mt5_realtime", "mt5_scheduled", "mock"]
    refresh_interval_seconds: float
```

### 3.4 `StreamSubscribeMessage` (Client → Server, WebSocket)

```python
class StreamSubscribeMessage(BaseModel):
    action: Literal["subscribe", "unsubscribe", "set_symbols", "ping"]
    symbols: list[str] = []      # Required for subscribe/unsubscribe/set_symbols
```

### 3.5 `HeartbeatMessage` (Server → Client)

```python
class HeartbeatMessage(BaseModel):
    event: Literal["heartbeat"] = "heartbeat"
    timestamp_utc: str
    timestamp_ms: int
```

### 3.6 `ErrorEnvelope` (HTTP 4xx/5xx)

```python
class ErrorDetail(BaseModel):
    code: str                    # e.g. "SYMBOL_NOT_FOUND", "UNAUTHORIZED"
    message: str
    status: int                  # HTTP status code
    timestamp_utc: str
    request_id: str              # UUID4 generated per request

class ErrorEnvelope(BaseModel):
    error: ErrorDetail
```

### 3.7 `AssetClass` Enum

```python
class AssetClass(str, Enum):
    forex = "forex"
    metal = "metal"
    energy = "energy"
    custom = "custom"
```

---

## 4. Symbol Registry & Alias Contract

### 4.1 Default Symbol Table

| Canonical | Asset Class | Recognized Aliases |
|:----------|:------------|:-------------------|
| `EURUSD` | `forex` | `EUR/USD`, `EUR_USD`, `EUR-USD` |
| `GBPUSD` | `forex` | `GBP/USD`, `GBP_USD`, `GBP-USD` |
| `USDJPY` | `forex` | `USD/JPY`, `USD_JPY`, `USD-JPY` |
| `USDCHF` | `forex` | `USD/CHF`, `USD_CHF`, `USD-CHF` |
| `USDCAD` | `forex` | `USD/CAD`, `USD_CAD`, `USD-CAD` |
| `AUDUSD` | `forex` | `AUD/USD`, `AUD_USD`, `AUD-USD` |
| `NZDUSD` | `forex` | `NZD/USD`, `NZD_USD`, `NZD-USD` |
| `XAUUSD` | `metal` | `GOLD`, `XAU/USD`, `XAU_USD`, `XAU-USD` |
| `WTI` | `energy` | `USOIL`, `CL`, `XTIUSD`, `WTIUSD`, `USOUSD` |
| `BRENT` | `energy` | `UKOIL`, `BRN`, `XBRUSD`, `BRENTUSD` |

### 4.2 Resolution Rules (`symbols.py`)

1. **Normalize input:** strip whitespace, uppercase, remove `/`, `_`, `-` separators.
2. **Alias lookup:** check the alias table → return canonical symbol + asset class.
3. **Passthrough:** if no alias match, treat as custom symbol with `asset_class="custom"`.
4. **MT5 resolution:** try the exact requested name; if it is unavailable, compare normalized canonical names with the symbols reported by MT5 Market Watch, including broker aliases and suffixes.
5. **Return `SymbolInfo`** with resolved `mt5_symbol` and `available` flag.

### 4.3 `SymbolRegistry` Interface (for @mt5-dev)

```python
class SymbolRegistry:
    def resolve(self, user_input: str) -> SymbolInfo: ...
    def list_defaults(self, asset_class: AssetClass | None = None) -> list[SymbolInfo]: ...
    def list_all_mt5(self) -> list[str]: ...    # Raw MT5 Market Watch symbols
```

---

## 5. Feed Selection & Pub-Sub Architecture (`poller.py`)

### 5.1 Design

- `STREAM_MODE=realtime` (default) accepts ticks pushed by the Expert Advisor and does not poll from Python.
- `STREAM_MODE=scheduled` runs a background task and polls MT5 at `REFRESH_INTERVAL_SECONDS` (default `5.0`).
- Only one feed mode is active at a time; switching modes clears stale quotes and wakes the scheduler.
- Updates `_cache: dict[str, TickQuote]` (keyed by canonical symbol).
- For each subscriber queue, pushes only the symbols the subscriber requested.

The realtime EA captures each chart's `OnTick` event, flushes its latest quote on a short timer,
and posts `POST /v1/ingest/heartbeat` while the market is idle. HTTP and network scheduling
prevent a zero-latency guarantee; the feed is event-driven rather than Python interval-polled.

### 5.2 `Poller` Interface (for @mt5-dev)

```python
class Poller:
    async def start(self) -> None: ...          # Begin polling loop
    async def stop(self) -> None: ...           # Cancel and cleanup
    async def subscribe(
        self,
        symbols: list[str],
        queue: asyncio.Queue[TickQuote]
    ) -> str: ...                               # Returns subscriber_id (UUID)
    async def unsubscribe(self, subscriber_id: str) -> None: ...
    async def update_subscription(
        self,
        subscriber_id: str,
        symbols: list[str]
    ) -> None: ...
    def get_latest(self, symbol: str) -> TickQuote | None: ...
    def get_batch(self, symbols: list[str]) -> list[TickQuote]: ...
    @property
    def active_subscribers(self) -> int: ...
    @property
    def is_running(self) -> bool: ...
```

### 5.3 Per-Subscriber Queue Contract

- Each WebSocket/SSE connection calls `poller.subscribe(symbols, queue)` → gets `subscriber_id`.
- On disconnect, calls `poller.unsubscribe(subscriber_id)`.
- WebSocket clients can call `poller.update_subscription(subscriber_id, new_symbols)` dynamically.
- Queue items are always `TickQuote` instances (never raw dicts).

---

## 6. REST API Specification

**Base URL:** `http://localhost:8000`  
**API Version prefix:** `/v1`

### 6.1 `GET /health`

No auth required. Always returns 200 (even if MT5 is disconnected).

**Response:**
```json
{
  "status": "ok",
  "mt5_connected": true,
  "mock_mode": false,
  "refresh_interval_seconds": 5.0,
  "active_subscribers": 3,
  "uptime_seconds": 12345.67,
  "version": "1.0.0"
}
```

### 6.2 `GET /v1/symbols`

**Query params:** `?asset_class=forex|metal|energy|custom&query=EUR`  
**Auth:** Optional (open if no API keys configured).

**Response:**
```json
{
  "symbols": [
    {
      "canonical_symbol": "EURUSD",
      "asset_class": "forex",
      "aliases": ["EUR/USD", "EUR_USD", "EUR-USD"],
      "mt5_symbol": "EURUSD",
      "available": true
    }
  ],
  "total": 10
}
```

### 6.3 `GET /v1/quotes`

**Query params:** `?symbols=EURUSD,XAUUSD,WTI` (comma-separated canonical or alias names)  
**Auth:** Optional.

**Response:** `BatchQuotesResponse`
```json
{
  "quotes": [ { ...TickQuote... } ],
  "timestamp_utc": "2026-11-27T14:30:00.000Z",
  "timestamp_ms": 1795789800000,
  "source": "mt5_realtime",
  "refresh_interval_seconds": 5.0
}
```

### 6.4 `GET /v1/quotes/{symbol}`

**Path param:** `symbol` — canonical name or any recognized alias.  
**Response:** Single `TickQuote` JSON object.  
**404** if symbol not found or no data yet.

### 6.5 `GET /v1/export`

**Query params:** `?symbols=EURUSD,XAUUSD&format=json|csv|ndjson`  
**Default format:** `json`

| format | Content-Type | Content-Disposition |
|:-------|:-------------|:--------------------|
| `json` | `application/json` | `attachment; filename="quotes_YYYYMMDD_HHMMSS.json"` |
| `csv` | `text/csv` | `attachment; filename="quotes_YYYYMMDD_HHMMSS.csv"` |
| `ndjson` | `application/x-ndjson` | `attachment; filename="quotes_YYYYMMDD_HHMMSS.ndjson"` |

**CSV columns** (in order): `symbol,canonical_symbol,asset_class,bid,ask,mid,spread,digits,volume,timestamp_utc,timestamp_ms,source`

---

## 7. WebSocket Specification — `WS /v1/ws`

**Auth:** `?api_key=<key>` query param (when API keys configured).

### 7.1 Client → Server frames

```jsonc
// Subscribe to symbols
{ "action": "subscribe", "symbols": ["EURUSD", "XAUUSD", "WTI"] }

// Remove symbols from subscription
{ "action": "unsubscribe", "symbols": ["WTI"] }

// Replace entire subscription list
{ "action": "set_symbols", "symbols": ["GBPUSD", "BRENT"] }

// Keepalive ping
{ "action": "ping" }
```

### 7.2 Server → Client frames

```jsonc
// Subscription acknowledgment
{
  "event": "subscribed",
  "symbols": ["EURUSD", "XAUUSD"],
  "failed": ["FOOBAR"],
  "timestamp_utc": "2026-11-27T14:30:00.000Z"
}

// Tick update (fires for each subscribed symbol on poll cycle)
{
  "event": "tick",
  "data": { ...TickQuote... }
}

// Server heartbeat (every HEARTBEAT_INTERVAL_SECONDS, default 15)
{
  "event": "heartbeat",
  "timestamp_utc": "2026-11-27T14:30:15.000Z",
  "timestamp_ms": 1795789815000
}

// Pong response
{
  "event": "pong",
  "timestamp_ms": 1795789800000
}

// Error frame
{
  "event": "error",
  "error": {
    "code": "SYMBOL_NOT_FOUND",
    "message": "Symbol 'FOOBAR' was not found in MT5 Market Watch.",
    "details": {}
  }
}
```

---

## 8. SSE Specification — `GET /v1/stream/sse`

**Query params:** `?symbols=EURUSD,XAUUSD&api_key=<key>`  
**Content-Type:** `text/event-stream`  
**Cache-Control:** `no-cache`  
**Connection:** `keep-alive`

### 8.1 SSE Event Stream Format

```
id: 1795789800000
event: tick
data: {"symbol":"EURUSD","canonical_symbol":"EURUSD","asset_class":"forex","bid":1.05824,...}

id: 1795789800000
event: tick
data: {"symbol":"XAUUSD","canonical_symbol":"XAUUSD","asset_class":"metal","bid":2652.10,...}

id: 1795789815000
event: heartbeat
data: {"timestamp_utc":"2026-11-27T14:30:15.000Z","timestamp_ms":1795789815000}

```

**Notes:**
- `id:` = `timestamp_ms` of the tick (enables browser `EventSource` auto-reconnect with `Last-Event-ID`).
- `retry: 6000` sent in the first message (reconnect after 6s if connection drops).
- Each event block ends with **two** newlines.

### 8.2 Implementation Note

Use `fastapi.responses.StreamingResponse` with an `async def generate()` that:
1. Sends `retry: 6000\n\n` once on connect.
2. Calls `await poller.subscribe(symbols, queue)`.
3. Loops: `tick = await asyncio.wait_for(queue.get(), timeout=REFRESH_INTERVAL+2)`, formats SSE, yields.
4. On disconnect (generator cleanup / `asyncio.CancelledError`), calls `await poller.unsubscribe(subscriber_id)`.

> **Note:** `sse-starlette` is NOT installed in the local environment (see MARKET_RESEARCH.md §1). Use `StreamingResponse` with `media_type="text/event-stream"` directly.

---

## 9. Authentication

**Mode:** Optional. Disabled by default for local dev.

| Scenario | Behavior |
|:---------|:---------|
| `API_KEYS` env var is empty / unset | All endpoints open (no auth check) |
| `API_KEYS` is set (comma-separated list) | All endpoints require a valid key |

**Accepted auth methods (checked in this order):**
1. `X-API-Key: <key>` header
2. `Authorization: Bearer <key>` header
3. `?api_key=<key>` query parameter (required for browser WS/SSE clients)

**Error response (401):**
```json
{
  "error": {
    "code": "UNAUTHORIZED",
    "message": "Valid API key required.",
    "status": 401,
    "timestamp_utc": "...",
    "request_id": "..."
  }
}
```

---

## 10. Configuration (`config.py`)

All configuration via environment variables (`.env` file or OS env). Pydantic-settings v2.

| Variable | Type | Default | Description |
|:---------|:-----|:--------|:------------|
| `STREAM_MODE` | `str` | `realtime` | `realtime` for EA events, `scheduled` for Python polling |
| `REFRESH_INTERVAL_SECONDS` | `float` | `5.0` | Poll interval, used only in scheduled mode |
| `HEARTBEAT_INTERVAL_SECONDS` | `float` | `15.0` | WS/SSE heartbeat interval |
| `API_KEYS` | `str` | `""` | Comma-separated valid API keys (empty = open) |
| `MOCK_MT5` | `bool` | `false` | Use simulated prices instead of live MT5 |
| `MT5_PATH` | `str \| None` | `None` | Optional path to MT5 terminal executable |
| `MT5_LOGIN` | `int \| None` | `None` | MT5 account login (optional) |
| `MT5_PASSWORD` | `str \| None` | `None` | MT5 account password (optional) |
| `MT5_SERVER` | `str \| None` | `None` | MT5 broker server name (optional) |
| `DEFAULT_SYMBOLS` | `str` | `"EURUSD,GBPUSD,USDJPY,USDCHF,USDCAD,AUDUSD,NZDUSD,XAUUSD,WTI,BRENT"` | Default polled symbols |
| `HOST` | `str` | `"0.0.0.0"` | Uvicorn bind host |
| `PORT` | `int` | `8000` | Uvicorn bind port |
| `LOG_LEVEL` | `str` | `"info"` | Uvicorn / Python log level |

---

## 11. Error Codes Reference

| Code | HTTP Status | Description |
|:-----|:------------|:------------|
| `UNAUTHORIZED` | 401 | Missing or invalid API key |
| `FORBIDDEN` | 403 | Valid key but insufficient permissions (future) |
| `SYMBOL_NOT_FOUND` | 404 | Symbol not in MT5 Market Watch |
| `NO_DATA` | 404 | Symbol valid but no tick received yet |
| `INVALID_FORMAT` | 400 | Unsupported export format |
| `INVALID_SYMBOLS` | 400 | No valid symbols provided |
| `MT5_UNAVAILABLE` | 503 | MT5 terminal not running and mock mode off |
| `INTERNAL_ERROR` | 500 | Unhandled server error |

---

## 12. Project Layout

```
API-MT5 -Price/
├── .env.example
├── pyproject.toml
├── requirements.txt
├── run.py                              # @api-dev
├── src/
│   └── mt5_stream/
│       ├── __init__.py                 # @architect — version + re-exports
│       ├── config.py                   # @mt5-dev
│       ├── models.py                   # @mt5-dev
│       ├── symbols.py                  # @mt5-dev
│       ├── mt5_client.py               # @mt5-dev
│       ├── poller.py                   # @mt5-dev
│       └── api/
│           ├── __init__.py             # @api-dev
│           ├── auth.py                 # @api-dev
│           ├── exporters.py            # @api-dev
│           ├── routes_rest.py          # @api-dev
│           ├── routes_stream.py        # @api-dev
│           └── app.py                  # @api-dev
├── tests/                              # @verifier
│   ├── __init__.py
│   ├── test_symbols_and_models.py
│   ├── test_poller.py
│   ├── test_api_rest_and_export.py
│   └── test_api_streaming.py
└── docs/
    ├── ARCHITECTURE.md                 # @architect (this file)
    ├── MARKET_RESEARCH.md              # @researcher
    ├── API_REFERENCE.md                # @docs-writer
    ├── MT5_SETUP_AND_DEPLOYMENT.md     # @docs-writer
    └── CLIENT_EXAMPLES.md              # @docs-writer
```

---

## 13. Install Command

The project has all dependencies already installed in the system Python environment. To install the package itself in editable mode:

```bash
pip install -e "d:\MT\MQL5\2026\API-MT5 -Price"
```

If `sse-starlette` is desired (not strictly required — using `StreamingResponse` instead):
```bash
# DO NOT install — use StreamingResponse with media_type="text/event-stream" instead
```

---

## 14. Startup Sequence

1. `run.py` → `uvicorn` → `app.py` creates `FastAPI` app.
2. Lifespan `startup`: instantiate `Settings`, `SymbolRegistry`, `MT5Client`, `Poller`; start poller background task.
3. Lifespan `shutdown`: call `poller.stop()`, shutdown MT5 connection.
4. Each incoming WebSocket/SSE connection → `poller.subscribe()` → push ticks to per-connection queue.
5. On disconnect → `poller.unsubscribe()`.
