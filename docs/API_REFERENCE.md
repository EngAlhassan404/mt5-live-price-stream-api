# API Reference

Base URL (local default): `http://localhost:8000`  
Interactive OpenAPI docs: `GET /docs` (Swagger UI) and `GET /redoc` (ReDoc).

---

## 1. Authentication

The API supports three ways to pass an API key (checked in order):
1. `X-API-Key: <your-key>` request header
2. `Authorization: Bearer <your-key>` request header
3. `?api_key=<your-key>` query parameter (useful for browser `WebSocket` and `EventSource`)

- **Open mode (default):** When `API_KEYS` is unset or empty, all endpoints are accessible without a key.
- **Enforced mode:** When `API_KEYS` is configured, all `/v1/*` endpoints require a valid key. `GET /health` always remains public.
- On REST failure: HTTP `401` with `ErrorEnvelope` (`code: "UNAUTHORIZED"`).
- On WebSocket failure: connection closed with WebSocket close code `4001`.
- On SSE failure: HTTP `401` with `event: error` payload.

---

## 2. Standard Error Envelope

All REST error responses return a JSON object wrapped in `error`:

```json
{
  "error": {
    "code": "NO_DATA",
    "message": "No data available for symbol: 'INVALID'",
    "status": 404,
    "timestamp_utc": "2026-11-27T20:10:00.123Z",
    "request_id": "550e8400-e29b-41d4-a716-446655440000"
  }
}
```

### Common Error Codes
| HTTP Status | `code` | Description |
|---|---|---|
| `400` | `INVALID_SYMBOLS` | `symbols` query parameter is empty or contains no valid symbols |
| `400` | `INVALID_FORMAT` | Unsupported `format` or `asset_class`, or invalid WebSocket JSON/action |
| `401` | `UNAUTHORIZED` | Missing or invalid API key |
| `409` | `CONFLICT` | Ingestion is disabled in scheduled mode, or a stale tick was rejected |
| `404` | `NO_DATA` / `NOT_FOUND` | Requested symbol has no cached tick or route does not exist |
| `500` | `INTERNAL_ERROR` | Unexpected server error |

---

## 3. Data Models

### `AssetClass`
`"forex" | "metal" | "energy" | "custom"`

### `TickQuote`
| Field | Type | Description |
|---|---|---|
| `symbol` | `string` | Exact symbol identifier as requested (e.g. `EURUSD` or `EURUSD.pro`) |
| `canonical_symbol` | `string` | Normalized symbol name without broker suffix |
| `asset_class` | `AssetClass` | `forex`, `metal`, `energy`, or `custom` |
| `bid` | `number` | Current bid price |
| `ask` | `number` | Current ask price |
| `mid` | `number` | Mid price `(bid + ask) / 2` |
| `spread` | `number` | Spread `ask - bid` |
| `digits` | `integer` | Decimal precision (e.g. `5` for EURUSD, `3` for XAUUSD, `2` for USOIL) |
| `volume` | `integer \| null` | Tick volume if available |
| `timestamp_utc` | `string` | ISO-8601 UTC timestamp (`YYYY-MM-DDTHH:MM:SS.mmmZ`) |
| `timestamp_ms` | `integer` | Unix epoch milliseconds (UTC) |
| `source` | `"mt5_realtime" \| "mt5_scheduled" \| "mock"` | Feed that produced the quote |

### `SymbolInfo`
| Field | Type | Description |
|---|---|---|
| `symbol` | `string` | Exact MT5 symbol name |
| `canonical_symbol` | `string` | Canonical symbol name |
| `asset_class` | `AssetClass` | Asset classification |
| `description` | `string \| null` | Human-readable description |
| `digits` | `integer` | Price decimal places |
| `contract_size` | `number \| null` | Optional contract size |

---

## 4. REST Endpoints

The active feed is selected by `stream_mode`: `realtime` (default) accepts ticks pushed by the
MT5 Expert Advisor; `scheduled` polls MT5 from Python at `refresh_interval_seconds`. Only one
feed runs at a time. Both modes use the same quote cache and downstream REST/WS/SSE contracts.

### `POST /v1/ingest/tick`
Authenticated endpoint used by `mt5_ea/MT5RealtimePublisher.mq5`. Available only in realtime
mode. Returns `202 Accepted`, `409 Conflict` for scheduled mode or older-than-cache ticks, and
`401 Unauthorized` when API key authentication is enabled but the key is missing or invalid.

```json
{
  "symbol": "EURUSD.pro",
  "bid": 1.08421,
  "ask": 1.08435,
  "timestamp_ms": 1795810320000,
  "digits": 5,
  "volume": 120
}
```

### `POST /v1/ingest/heartbeat`
Authenticated EA health signal. Available only in realtime mode; it lets `/health` and the
dashboard distinguish a connected publisher from an idle market with no new ticks.

### `GET /health`
Health check endpoint (no authentication required).

**Response (`200 OK`):**
```json
{
  "status": "ok",
  "mt5_connected": false,
  "mock_mode": true,
  "stream_mode": "scheduled",
  "refresh_interval_seconds": 5.0,
  "active_subscribers": 2,
  "uptime_seconds": 142.85,
  "version": "1.0.0"
}
```

### `GET /v1/symbols`
List built-in default symbols, optionally filtered.

**Query Parameters:**
- `asset_class` *(optional)*: `forex` | `metal` | `energy` | `custom`
- `query` *(optional)*: Case-insensitive substring filter on `canonical_symbol`

**Response (`200 OK`):**
```json
{
  "symbols": [
    {
      "symbol": "EURUSD",
      "canonical_symbol": "EURUSD",
      "asset_class": "forex",
      "description": "Euro / US Dollar",
      "digits": 5,
      "contract_size": null
    }
  ],
  "total": 1
}
```

### `GET /v1/quotes`
Return the latest cached tick snapshot for user-selected symbols.

**Query Parameters:**
- `symbols` *(required)*: Comma-separated list of canonical, alias, or custom MT5 symbols (e.g. `EURUSD,XAUUSD,USOIL`).

**Response (`200 OK`):**
```json
{
  "quotes": [
    {
      "symbol": "EURUSD",
      "canonical_symbol": "EURUSD",
      "asset_class": "forex",
      "bid": 1.08421,
      "ask": 1.08435,
      "mid": 1.08428,
      "spread": 0.00014,
      "digits": 5,
      "volume": 120,
      "timestamp_utc": "2026-11-27T20:12:00.000Z",
      "timestamp_ms": 1795810320000,
      "source": "mock"
    }
  ],
  "timestamp_utc": "2026-11-27T20:12:00.120Z",
  "timestamp_ms": 1795810320120,
  "source": "mock",
  "refresh_interval_seconds": 5.0
}
```

### `GET /v1/quotes/{symbol}`
Return the latest cached `TickQuote` for a single symbol.

**Response (`200 OK`):** Single `TickQuote` JSON object. Returns `404` (`NO_DATA`) if no tick is cached for the symbol.

---

## 5. Export Endpoint

### `GET /v1/export`
Download the latest price snapshot as an importable/exportable file attachment.

**Query Parameters:**
- `symbols` *(required)*: Comma-separated symbol names (e.g. `EURUSD,XAUUSD,USOIL`)
- `format` *(optional, default `json`)*: `json` | `csv` | `ndjson`

**Response Headers:**
- `Content-Disposition: attachment; filename="quotes_YYYYMMDD_HHMMSS.<ext>"`
- `Content-Type`:
  - `json`: `application/json` (pretty-printed JSON array of `TickQuote` objects)
  - `csv`: `text/csv` (canonical column order: `symbol,canonical_symbol,asset_class,bid,ask,mid,spread,digits,volume,timestamp_utc,timestamp_ms,source`)
  - `ndjson`: `application/x-ndjson` (one compact JSON `TickQuote` per line)

---

## 6. WebSocket Protocol (`WS /v1/ws`)

Connect to `ws://localhost:8000/v1/ws` (or `wss://...` in production). If API keys are enabled, pass `?api_key=<key>` or `X-API-Key` / `Authorization: Bearer` headers.

Each WebSocket connection is stateful and receives `tick` updates **only** for its currently subscribed symbols.

### Client → Server Actions (JSON)
| `action` | Payload | Description |
|---|---|---|
| `subscribe` | `{"action": "subscribe", "symbols": ["EURUSD", "XAUUSD"]}` | Add symbols to the connection's subscription set |
| `unsubscribe` | `{"action": "unsubscribe", "symbols": ["EURUSD"]}` | Remove symbols from the subscription set |
| `set_symbols` | `{"action": "set_symbols", "symbols": ["GBPUSD", "USOIL"]}` | Replace the entire subscription set |
| `ping` | `{"action": "ping"}` | Keep-alive ping |

### Server → Client Events (JSON)
| `event` | Example Payload |
|---|---|
| `subscribed` | `{"event": "subscribed", "symbols": ["EURUSD", "XAUUSD"], "failed": [], "timestamp_utc": "..."}` |
| `tick` | `{"event": "tick", "data": { ...TickQuote... }}` |
| `heartbeat` | `{"event": "heartbeat", "timestamp_utc": "...", "timestamp_ms": 1795810320000}` |
| `pong` | `{"event": "pong", "timestamp_ms": 1795810320000}` |
| `error` | `{"event": "error", "error": {"code": "INVALID_FORMAT", "message": "...", "details": {}}}` |

---

## 7. Server-Sent Events (`GET /v1/stream/sse`)

Unidirectional HTTP stream (`text/event-stream`) emitting each available update for the requested symbols. In realtime mode updates follow EA ticks; in scheduled mode they follow completed polling cycles.

**Query Parameters:**
- `symbols` *(required)*: Comma-separated symbol names (e.g. `EURUSD,XAUUSD`)
- `api_key` *(optional)*: API key when auth is enabled

**Wire Format:**
```text
retry: 6000

id: 1795810320000
event: tick
data: {"symbol":"EURUSD","canonical_symbol":"EURUSD","asset_class":"forex","bid":1.08421,"ask":1.08435,"mid":1.08428,"spread":0.00014,"digits":5,"volume":120,"timestamp_utc":"2026-11-27T20:12:00.000Z","timestamp_ms":1795810320000,"source":"mock"}

id: 1795810335000
event: heartbeat
data: {"timestamp_utc":"2026-11-27T20:12:15.000Z","timestamp_ms":1795810335000}
```
