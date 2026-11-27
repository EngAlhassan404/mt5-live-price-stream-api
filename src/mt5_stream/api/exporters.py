"""
Export formatters for MT5 Live Price Stream API.

Supports JSON, CSV, and NDJSON export of TickQuote lists.
Each format returns (content_bytes, media_type, filename).
"""

from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from typing import List, Literal, Tuple

# Column order per ARCHITECTURE.md §6.5
CSV_COLUMNS = [
    "symbol",
    "canonical_symbol",
    "asset_class",
    "bid",
    "ask",
    "mid",
    "spread",
    "digits",
    "volume",
    "timestamp_utc",
    "timestamp_ms",
    "source",
]

ExportFormat = Literal["json", "csv", "ndjson"]


def _timestamp_suffix() -> str:
    """Return YYYYMMDD_HHMMSS for use in export filenames."""
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _to_dict(q) -> dict:
    """Normalize a quote item to a plain dict (handles Pydantic model, dict, or already-serialized dict)."""
    if isinstance(q, dict):
        return q
    if hasattr(q, "model_dump"):
        d = q.model_dump()
        # Normalize datetime to ISO-8601 string
        if hasattr(d.get("timestamp_utc"), "strftime"):
            d["timestamp_utc"] = d["timestamp_utc"].strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        # Normalize enum to string
        if hasattr(d.get("asset_class"), "value"):
            d["asset_class"] = d["asset_class"].value
        return d
    return dict(q)


def export_json(quotes: list) -> Tuple[bytes, str, str]:
    """
    Serialize a list of quotes (TickQuote or plain dicts) to a compact JSON array.
    Returns (bytes, media_type, filename).
    """
    data = [_to_dict(q) for q in quotes]
    content = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    filename = f"quotes_{_timestamp_suffix()}.json"
    return content, "application/json", filename


def export_csv(quotes: list) -> Tuple[bytes, str, str]:
    """
    Serialize a list of quotes to CSV with canonical column order.
    Returns (bytes, media_type, filename).
    """
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for q in quotes:
        writer.writerow(_to_dict(q))
    content = buf.getvalue().encode("utf-8")
    filename = f"quotes_{_timestamp_suffix()}.csv"
    return content, "text/csv", filename


def export_ndjson(quotes: list) -> Tuple[bytes, str, str]:
    """
    Serialize a list of quotes to newline-delimited JSON (one object per line).
    Returns (bytes, media_type, filename).
    """
    lines = [json.dumps(_to_dict(q), ensure_ascii=False) for q in quotes]
    content = ("\n".join(lines) + "\n").encode("utf-8")
    filename = f"quotes_{_timestamp_suffix()}.ndjson"
    return content, "application/x-ndjson", filename


def build_export_response(
    quotes: list,
    fmt: ExportFormat,
) -> Tuple[bytes, str, str]:
    """
    Dispatch to the correct exporter and return (content, media_type, filename).
    Raises ValueError for unsupported formats.
    """
    if fmt == "json":
        return export_json(quotes)
    elif fmt == "csv":
        return export_csv(quotes)
    elif fmt == "ndjson":
        return export_ndjson(quotes)
    else:
        raise ValueError(f"Unsupported export format: {fmt!r}")
