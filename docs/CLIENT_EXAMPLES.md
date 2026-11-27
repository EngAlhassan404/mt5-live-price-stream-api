# Client Examples

Ready-to-run examples for consuming the **MT5 Live Price Stream API** across REST, Export, WebSocket, and SSE.

> If `API_KEYS` is enabled on the server, pass your key via `X-API-Key` header, `Authorization: Bearer <key>`, or `?api_key=<key>`.

---

## 1. `curl` Examples

### Health Check
```bash
curl http://localhost:8000/health
```

### List Supported Symbols (Filter by Asset Class)
```bash
curl "http://localhost:8000/v1/symbols?asset_class=forex"
```

### Get Latest Snapshot for Selected Symbols
```bash
curl -H "X-API-Key: my-secret-key" \
  "http://localhost:8000/v1/quotes?symbols=EURUSD,XAUUSD,USOIL"
```

### Export Quotes to CSV / JSON / NDJSON
```bash
# Download CSV
curl -o quotes.csv "http://localhost:8000/v1/export?symbols=EURUSD,GBPUSD,XAUUSD,USOIL&format=csv"

# Download NDJSON
curl -o quotes.ndjson "http://localhost:8000/v1/export?symbols=EURUSD,XAUUSD&format=ndjson"
```

### Stream via SSE (`curl -N`)
```bash
curl -N "http://localhost:8000/v1/stream/sse?symbols=EURUSD,XAUUSD"
```

---

## 2. Python — WebSocket Client (`websockets`)

Subscribes to `EURUSD` and `XAUUSD`, prints live 5-second ticks, and demonstrates dynamic symbol updates.

```python
import asyncio
import json
import websockets


async def main():
    uri = "ws://localhost:8000/v1/ws"
    # If auth is enabled: uri = "ws://localhost:8000/v1/ws?api_key=my-secret-key"

    async with websockets.connect(uri) as ws:
        # Subscribe to user-selected symbols
        await ws.send(json.dumps({
            "action": "subscribe",
            "symbols": ["EURUSD", "XAUUSD", "USOIL"],
        }))

        async for raw in ws:
            msg = json.loads(raw)
            event = msg.get("event")

            if event == "subscribed":
                print("Subscribed to:", msg["symbols"])
            elif event == "tick":
                q = msg["data"]
                print(
                    f"[{q['timestamp_utc']}] {q['canonical_symbol']}: "
                    f"bid={q['bid']} ask={q['ask']} spread={q['spread']} ({q['source']})"
                )
            elif event == "heartbeat":
                print("Heartbeat:", msg["timestamp_utc"])
            elif event == "error":
                print("Error:", msg["error"])


if __name__ == "__main__":
    asyncio.run(main())
```

---

## 3. Python — SSE Client (`httpx`)

Consumes the `/v1/stream/sse` endpoint using `httpx`.

```python
import json
import httpx


def stream_sse(symbols: str = "EURUSD,XAUUSD,USOIL", api_key: str | None = None):
    url = "http://localhost:8000/v1/stream/sse"
    params = {"symbols": symbols}
    headers = {"X-API-Key": api_key} if api_key else {}

    with httpx.stream("GET", url, params=params, headers=headers, timeout=None) as resp:
        resp.raise_for_status()
        event_type = None
        for line in resp.iter_lines():
            if line.startswith("event:"):
                event_type = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                payload = json.loads(line.split(":", 1)[1].strip())
                if event_type == "tick":
                    print(
                        f"{payload['canonical_symbol']} | "
                        f"bid={payload['bid']} ask={payload['ask']} @ {payload['timestamp_utc']}"
                    )
                elif event_type == "heartbeat":
                    print("Heartbeat:", payload["timestamp_utc"])


if __name__ == "__main__":
    stream_sse()
```

---

## 4. Python — REST Snapshot & CSV Import (`httpx` + `csv`)

Fetches the latest quotes and imports the CSV export into Python dicts.

```python
import csv
import io
import httpx

BASE_URL = "http://localhost:8000"
SYMBOLS = "EURUSD,GBPUSD,XAUUSD,USOIL,UKOIL"

# 1. JSON snapshot
resp = httpx.get(f"{BASE_URL}/v1/quotes", params={"symbols": SYMBOLS})
resp.raise_for_status()
snapshot = resp.json()
for q in snapshot["quotes"]:
    print(f"{q['canonical_symbol']}: mid={q['mid']} ({q['timestamp_utc']})")

# 2. CSV export -> import into Python
csv_resp = httpx.get(
    f"{BASE_URL}/v1/export",
    params={"symbols": SYMBOLS, "format": "csv"},
)
csv_resp.raise_for_status()

reader = csv.DictReader(io.StringIO(csv_resp.text))
rows = list(reader)
print(f"Imported {len(rows)} rows from CSV export.")
```

---

## 5. JavaScript / Browser — WebSocket & `EventSource`

### Browser WebSocket
```javascript
const ws = new WebSocket("ws://localhost:8000/v1/ws");
// With auth: new WebSocket("ws://localhost:8000/v1/ws?api_key=my-secret-key")

ws.onopen = () => {
  ws.send(JSON.stringify({
    action: "subscribe",
    symbols: ["EURUSD", "XAUUSD", "USOIL"]
  }));
};

ws.onmessage = (event) => {
  const msg = JSON.parse(event.data);
  if (msg.event === "tick") {
    const q = msg.data;
    console.log(`${q.canonical_symbol}: bid=${q.bid}, ask=${q.ask} (${q.timestamp_utc})`);
  } else if (msg.event === "subscribed") {
    console.log("Active symbols:", msg.symbols);
  }
};
```

### Browser `EventSource` (SSE)
```javascript
const url = "http://localhost:8000/v1/stream/sse?symbols=EURUSD,XAUUSD";
const sse = new EventSource(url);

sse.addEventListener("tick", (event) => {
  const quote = JSON.parse(event.data);
  console.log(`${quote.canonical_symbol}: mid=${quote.mid}`);
});

sse.addEventListener("heartbeat", (event) => {
  console.debug("SSE heartbeat:", JSON.parse(event.data));
});

sse.onerror = (err) => {
  console.error("SSE connection error:", err);
};
```
