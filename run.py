"""
Uvicorn entry point for MT5 Live Price Stream API.

Usage:
    python run.py
    python run.py --host 0.0.0.0 --port 8000 --reload

Or directly with uvicorn:
    uvicorn mt5_stream.api.app:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)
os.environ.setdefault("PYTHONPATH", _SRC_DIR)


def main() -> None:
    parser = argparse.ArgumentParser(description="MT5 Live Price Stream API Server")
    parser.add_argument("--host", default=None, help="Bind host (overrides HOST env var)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (overrides PORT env var)")
    parser.add_argument(
        "--reload",
        action="store_true",
        default=False,
        help="Enable auto-reload for development",
    )
    parser.add_argument(
        "--log-level",
        default=None,
        help="Log level: debug|info|warning|error (overrides LOG_LEVEL env var)",
    )
    args = parser.parse_args()

    try:
        import uvicorn
    except ImportError:
        print("uvicorn is not installed. Run: pip install uvicorn", file=sys.stderr)
        sys.exit(1)

    from mt5_stream.config import settings

    host = args.host or settings.host
    port = args.port or settings.port
    log_level = args.log_level or settings.log_level

    has_keys = bool(settings.api_keys)

    print(f"Starting MT5 Live Price Stream API on http://{host}:{port}")
    print(f"  Mock mode:     {settings.mock_mt5}")
    if settings.stream_mode == "realtime":
        print("  Price feed:    MT5 tick push (attach the Expert Advisor to each chart)")
        print(f"  Ingest URL:    http://{host}:{port}/v1/ingest/tick")
    else:
        print("  Price feed:    Scheduled MT5 polling")
        print(f"  Poll interval: {settings.refresh_interval_seconds}s")
    print(f"  API Keys:      {'enabled' if has_keys else 'disabled (open)'}")
    print(f"  Docs:          http://{host}:{port}/docs")

    uvicorn.run(
        "mt5_stream.api.app:app",
        host=host,
        port=port,
        reload=args.reload,
        log_level=log_level.lower(),
    )


if __name__ == "__main__":
    main()
