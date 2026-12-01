# Market & Environment Research — MT5 Live Price Stream API

> **Owner:** `@researcher` | **Target Consumers:** `@architect`, `@mt5-dev`, `@api-dev`  
> **Scope:** Industry-standard market-data API patterns (5 providers) + local Python/MT5 environment audit + concrete schema & protocol recommendations for a 5-second local MT5 live price stream.

---

## 1. Local Environment Audit (`d:\MT\MQL5\2026\API-MT5 -Price`)

- **Workspace state:** Empty directory (greenfield project).
- **Python runtime:** `Python 3.13.12` (Windows)
- **Installed core packages:**
  - `metatrader5` `5.0.6090`
  - `fastapi` `0.139.1` / `starlette` `1.3.1`
  - `uvicorn` `0.51.0` (`uvicorn-worker` `0.4.0`)
  - `pydantic` `2.13.4` (`pydantic_core` `2.46.4`, `pydantic-settings` `2.14.2`)
  - `websockets` `15.0.1`
  - `httpx` `0.28.1` (`httpx-sse` `0.4.3`)
  - `pytest` `9.1.1` (`pytest-asyncio` `1.4.0`, `pytest-cov` `7.1.0`)
  - `anyio` `4.14.2`
- **Notable gap:** `sse-starlette` is **not** installed. Either add `sse-starlette` to `pyproject.toml` / `requirements.txt` or use Starlette/FastAPI `StreamingResponse` (`text/event-stream`).

---

## 2. Comparative Analysis of 5 Leading Market-Data APIs

### 2.1 Provider Comparison Matrix

| Feature | Twelve Data | Finnhub | Polygon.io (Massive) | TraderMade | MetaApi (MT5 Cloud) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Quote JSON Fields** | `event`, `symbol`, `price`, `day_volume`, `timestamp` (epoch s) | `type`, `data[].s` (symbol), `p` (price), `t` (ms), `v` (vol) | `ev` (`"C"`), `p` (`"EUR/USD"`), `bp` (bid), `ap` (ask), `t` (epoch ns/ms) | `symbol`, `bid`, `ask`, `mid`, `ts` (epoch s) / ISO-8601 | `symbol`, `bid`, `ask`, `time` (ISO-8601 UTC), `brokerTime`, `profitTickValue` |
| **Bid / Ask / Mid** | Mid/last `price` only on WS price event | Trade `p` only | `bp` (bid) & `ap` (ask) | Explicit `bid`, `ask`, `mid` | Explicit `bid`, `ask` |
| **Symbol Format** | `EUR/USD` | `OANDA:EUR_USD` | `C:EURUSD` (REST) / `C.EUR-USD` (WS) | `EURUSD` (compact 6-char) | Broker native (`AUDNZD`, `XAUUSD`, etc.) |
| **WS Subscribe** | `{"action":"subscribe","params":{"symbols":"EUR/USD"}}` | `{"type":"subscribe","symbol":"OANDA:EUR_USD"}` | `{"action":"subscribe","params":"C.EUR-USD"}` | JSON command with `symbol` list | Socket.IO / WS subscription per account/symbol |
| **WS Heartbeat** | `{"status":"heartbeat"}` | `{"type":"ping"}` | `{"ev":"status","status":"..."}` | Server ping / keepalive | Socket keepalive |
| **Auth Pattern** | `?apikey=...` (WS), header/query (REST) | `X-Finnhub-Token` header or `?token=...` | `Authorization: Bearer ...` or `?apiKey=...` or WS `{"action":"auth","params":"..."}` | `?api_key=...` (REST) / key in WS | `auth-token` header |
| **Rate-Limit / Errors** | WS billed per concurrent symbol; `status: "error"` | `401`/`403`/`429` (30 req/s free) | HTTP `429` / `401`, WS status messages | `401`/`429` JSON error | Standard HTTP status + JSON error |

### 2.2 Key Takeaways from Industry Leaders

1. **Bid + Ask + Mid + Spread (TraderMade & MetaApi):**
   - Forex, Gold (`XAUUSD`), and Oil CFDs are quoted two-way (`bid` / `ask`). Exposing `bid`, `ask`, `mid = (bid + ask) / 2`, and `spread = round(ask - bid, digits)` directly saves every downstream consumer from recomputing them.
2. **Dual Timestamps (MetaApi + Polygon + TraderMade):**
   - Provide **both** `timestamp_utc` (ISO-8601 UTC with `Z`, e.g. `2026-11-27T14:30:00.123Z`) for human/BI/CSV readability **and** `timestamp_ms` (64-bit integer Unix epoch milliseconds) for low-latency charting and deduplication.
3. **Flexible Symbol Resolution (Finnhub/MetaApi vs. TraderMade):**
   - MT5 brokers often append suffixes (e.g. `EURUSDm`, `EURUSD.raw`, `XAUUSD.a`) or use different Oil names (`USOIL` vs `WTI`, `UKOIL` vs `BRENT`, `USOUSD`).
   - Our API should accept **canonical** names (`EURUSD`, `XAUUSD`, `WTI`/`USOIL`, `BRENT`/`UKOIL`) **and** pass through any custom MT5 broker symbol transparently.
4. **WebSocket Control Protocol (Twelve Data + Polygon.io):**
   - Action-based JSON control frames (`subscribe`, `unsubscribe`, `ping`) with an explicit `subscribe-status` / `ack` response listing `subscribed` and `failed` symbols so clients know immediately if a custom symbol is invalid.
   - Periodic server `heartbeat` frames (e.g., every 15–30s) + standard WebSocket ping/pong.
5. **Multi-Transport Delivery:**
   - **WebSocket** for bi-directional dynamic per-user symbol subscriptions.
   - **SSE (Server-Sent Events)** for lightweight browser/HTTP-only clients (no WS upgrade needed, auto-reconnect via `id:` and `retry:`).
   - **REST Snapshot** for point-in-time polling & symbol discovery.
   - **Export (`json`, `csv`, `ndjson`)** for importable/exportable data feeds (Excel, Pandas, BI tools, log pipelines).
6. **Consistent Auth & Error Envelope:**
   - Support `X-API-Key` header (primary), `Authorization: Bearer <key>` (standard), and `?api_key=<key>` query param (required for browser WebSocket & `EventSource` clients that cannot set custom headers). Optional/disabled by default for local dev when `API_KEY` is unset.

---

## 3. Concrete Recommended Standards for Our MT5 5-Second API

### 3.1 Canonical `TickQuote` Payload Schema

```json
{
  "symbol": "EURUSD",
  "canonical_symbol": "EURUSD",
  "asset_class": "forex",
  "bid": 1.05824,
  "ask": 1.05838,
  "mid": 1.05831,
  "spread": 0.00014,
  "digits": 5,
  "volume": 12,
  "timestamp_utc": "2026-11-27T14:30:00.000Z",
  "timestamp_ms": 1795789800000,
  "source": "mt5_realtime"
}
```

- `symbol`: Actual MT5 terminal symbol (e.g. `EURUSD` or `EURUSDm`).
- `canonical_symbol`: Normalized symbol (`EURUSD`, `XAUUSD`, `WTI`, `BRENT`, or uppercase pass-through for custom symbols).
- `asset_class`: `"forex" | "metal" | "energy" | "custom"`.
- `mid`: `round((bid + ask) / 2, digits + 1)`.
- `spread`: `round(ask - bid, digits)`.
- `source`: `"mt5_realtime"`, `"mt5_scheduled"`, or `"mock"` depending on the active feed.

### 3.2 Symbol Registry & Alias Contract

| Canonical | Asset Class | Default Aliases |
| :--- | :--- | :--- |
| `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `USDCAD`, `AUDUSD`, `NZDUSD` | `forex` | `EUR/USD`, `EUR_USD`, `EUR-USD`, etc. |
| `XAUUSD` | `metal` | `GOLD`, `XAU/USD`, `XAU_USD` |
| `WTI` | `energy` | `USOIL`, `CL`, `XTIUSD`, `WTIUSD`, `USOUSD` |
| `BRENT` | `energy` | `UKOIL`, `BRN`, `XBRUSD`, `BRENTUSD` |
| *Any custom symbol* | `custom` | Direct MT5 symbol pass-through + optional broker suffix auto-matching |

### 3.3 Recommended Endpoints

| Transport | Endpoint | Purpose |
| :--- | :--- | :--- |
| **REST** | `GET /health` | Liveness, MT5 connection status, `mock_mode`, `refresh_interval_seconds`, active subscribers |
| **REST** | `GET /v1/symbols` | List supported canonical symbols, aliases, and available MT5 Market Watch symbols (`?query=...`) |
| **REST** | `GET /v1/quotes?symbols=EURUSD,XAUUSD,WTI` | Batch latest snapshot (`BatchQuotesResponse`) |
| **REST** | `GET /v1/quotes/{symbol}` | Single symbol latest `TickQuote` |
| **Export** | `GET /v1/export?symbols=EURUSD,XAUUSD&format=csv\|json\|ndjson` | Downloadable/importable feed (`Content-Disposition` attachment or inline) |
| **SSE** | `GET /v1/stream/sse?symbols=EURUSD,XAUUSD` | Event-driven or scheduled Server-Sent Events stream (`event: tick`, `event: heartbeat`, `id: <ms>`) |
| **WebSocket** | `WS /v1/stream/ws` | Bi-directional per-client dynamic subscription stream |

### 3.4 WebSocket JSON Message Contract

**Client -> Server:**
```json
{ "action": "subscribe", "symbols": ["EURUSD", "XAUUSD", "WTI"] }
{ "action": "unsubscribe", "symbols": ["WTI"] }
{ "action": "ping" }
```

**Server -> Client:**
- **Ack:** `{"event": "subscribed", "symbols": ["EURUSD", "XAUUSD", "WTI"], "failed": []}`
- **Tick:** `{"event": "tick", "data": { ...TickQuote... }}`
- **Heartbeat / Pong:** `{"event": "heartbeat", "timestamp_utc": "...", "timestamp_ms": 1795789800000}` / `{"event": "pong", "timestamp_ms": ...}`
- **Error:** `{"event": "error", "error": { "code": "SYMBOL_NOT_FOUND", "message": "...", "details": {...} }}`

### 3.5 Standard Error Envelope & Headers

**HTTP Error Envelope (`4xx` / `5xx`):**
```json
{
  "error": {
    "code": "SYMBOL_NOT_FOUND",
    "message": "Symbol 'FOOBAR' was not found in MT5 Market Watch.",
    "status": 404,
    "timestamp_utc": "2026-11-27T14:30:00.000Z",
    "request_id": "req_01J..."
  }
}
```

**Recommended Headers:**
- Auth: `X-API-Key: <key>` | `Authorization: Bearer <key>` | `?api_key=<key>` (for WS/SSE).
- Rate Limiting (if enabled): `X-RateLimit-Limit`, `X-RateLimit-Remaining`, `X-RateLimit-Reset`, `Retry-After`.
- Feed metadata: `X-Feed-Source: mt5|mock`, `X-Refresh-Interval: 5.0`.
