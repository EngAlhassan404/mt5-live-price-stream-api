# MT5 Setup & Deployment Guide

This guide covers connecting the API to a local **MetaTrader 5** terminal on Windows, configuring environment variables, and deploying the service.

---

## 1. Preparing MetaTrader 5 on Windows

1. **Install MetaTrader 5** from your broker or MetaQuotes and launch `terminal64.exe`.
2. **Log in to an account** (Demo or Live) inside MT5 and ensure you have a live market connection (check the connection status bar in the bottom-right corner of MT5).
3. **Enable symbols in Market Watch:**
   - Open **View → Market Watch** (`Ctrl+M`).
   - Right-click in Market Watch → **Show All** (or add specific symbols like `EURUSD`, `XAUUSD`, `USOIL`, `UKOIL`, or any custom symbol).
   - If your broker appends a suffix (e.g. `EURUSD.pro`, `EURUSDm`, or `XAUUSD.raw`), request the canonical symbol; the API matches it against the symbols available in MT5. Exact broker names are also accepted.
4. Keep MT5 running and logged in while the API is active.

### Default: scheduled MT5 polling

The API uses the existing Python MetaTrader5 connection to request prices for configured and subscribed symbols. No Expert Advisor, chart attachment, or MT5 WebRequest permission is required. Polling begins automatically when the API starts and repeats at `REFRESH_INTERVAL_SECONDS` (5 seconds by default).

---

## 2. Environment Configuration

`src/mt5_stream/config.py` reads configuration from environment variables or a `.env` file (see `.env.example` for the full template).

| Environment Variable | Default | Description |
|---|---|---|
| `REFRESH_INTERVAL_SECONDS` | `5.0` | MT5 polling interval in seconds (minimum `0.5`) |
| `HEARTBEAT_INTERVAL_SECONDS` | `15.0` | Heartbeat interval in seconds for WS/SSE streams |
| `MOCK_MT5` | `false` | Set `true` to simulate prices instead of connecting to MT5 |
| `API_KEYS` | `[]` (empty) | Comma-separated or JSON list of valid API keys; empty = open local dev mode |
| `MT5_PATH` | `None` | Optional full path to `terminal64.exe` (e.g. `C:\Program Files\MetaTrader 5\terminal64.exe`) |
| `MT5_LOGIN` | `None` | Optional MT5 account number (integer) for programmatic login |
| `MT5_PASSWORD` | `None` | Optional MT5 account password |
| `MT5_SERVER` | `None` | Optional MT5 broker server name |
| `DEFAULT_SYMBOLS` | 10 built-in symbols | Comma-separated or JSON list of symbols polled on startup |
| `HOST` | `0.0.0.0` | Server bind host |
| `PORT` | `8000` | Server bind port |
| `LOG_LEVEL` | `info` | Uvicorn log level |

### PowerShell Example (Live MT5 + API Key Auth)
```powershell
$env:MOCK_MT5="false"
$env:API_KEYS="my-secret-key-1,my-secret-key-2"
python run.py --host 0.0.0.0 --port 8000
```

### PowerShell Example (Mock Mode)
```powershell
$env:MOCK_MT5="true"
python run.py --host 127.0.0.1 --port 8000 --reload
```

---

## 3. Running with Uvicorn

You can run the server using the provided entry point:
```powershell
python run.py --host 0.0.0.0 --port 8000 --log-level info
```

Or invoke `uvicorn` directly:
```powershell
uvicorn mt5_stream.api.app:app --app-dir src --host 0.0.0.0 --port 8000
```

> **Note:** Keep `--workers 1` when running with the in-memory quote cache so all WebSocket/SSE clients share the same feed and cache.

---

## 4. Running with Docker (Mock / Linux or Windows)

The official `MetaTrader5` Python package is **Windows-only** (`sys_platform == 'win32'` in `pyproject.toml`), so live polling needs Windows. Mock mode is useful for staging and integration tests.

Example `Dockerfile`:
```dockerfile
FROM python:3.13-slim

WORKDIR /app
COPY pyproject.toml requirements.txt run.py ./
COPY src/ ./src/

RUN pip install --no-cache-dir fastapi uvicorn pydantic pydantic-settings websockets httpx anyio \
    && pip install --no-cache-dir --no-deps -e .

ENV MOCK_MT5=true
ENV REFRESH_INTERVAL_SECONDS=5.0

EXPOSE 8000
CMD ["python", "run.py", "--host", "0.0.0.0", "--port", "8000"]
```

Build and run:
```bash
docker build -t mt5-price-stream .
docker run -d -p 8000:8000 -e MOCK_MT5=true mt5-price-stream
```

---

## 5. Running as a Windows Background Service (NSSM)

For production on Windows alongside MetaTrader 5, use **NSSM (Non-Sucking Service Manager)**:

1. Download NSSM and place `nssm.exe` in `C:\tools\nssm\`.
2. Install the service from an elevated PowerShell prompt:
   ```powershell
   nssm install MT5PriceStream "D:\MT\MQL5\2026\API-MT5 -Price\.venv\Scripts\python.exe" "run.py --host 0.0.0.0 --port 8000"
   nssm set MT5PriceStream AppDirectory "D:\MT\MQL5\2026\API-MT5 -Price"
   nssm set MT5PriceStream AppEnvironmentExtra "MOCK_MT5=false"
   nssm set MT5PriceStream AppStdout "D:\MT\MQL5\2026\API-MT5 -Price\logs\service.log"
   nssm set MT5PriceStream AppStderr "D:\MT\MQL5\2026\API-MT5 -Price\logs\service_err.log"
   ```
3. Configure the service's **Log On** tab to use the same Windows user account that runs MetaTrader 5 (not `LocalSystem`), so MT5 IPC is accessible.
4. Start the service:
   ```powershell
   nssm start MT5PriceStream
   ```
