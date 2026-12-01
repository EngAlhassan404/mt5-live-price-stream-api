"""Live session telemetry, outage detection, and dual-format (JSON + Markdown) reporting."""

from __future__ import annotations

import json
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional

from .config import settings
from .models import TickQuote


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _utc_iso(dt: Optional[datetime] = None) -> str:
    d = dt or _utc_now()
    return d.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class SessionTelemetry:
    """Tracks live polling latency, MT5 connectivity, outages, and saves persistent reports."""

    _instance: Optional["SessionTelemetry"] = None

    def __new__(cls) -> "SessionTelemetry":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    def __init__(self) -> None:
        if getattr(self, "_initialized", False):
            return
        self._initialized = True
        self.reset()

    def reset(self) -> None:
        now = _utc_now()
        self.session_id: str = now.strftime("%Y%m%d_%H%M%S")
        self.started_at_utc: str = _utc_iso(now)
        self._start_mono: float = time.monotonic()
        self._last_poll_mono: Optional[float] = None
        self._last_report_save_mono: float = 0.0

        self.total_polls: int = 0
        self.successful_polls: int = 0
        self.failed_polls: int = 0
        self.total_ticks_fetched: int = 0
        self.total_ticks_received: int = 0
        self.total_errors: int = 0

        self.mt5_connected: bool = False
        self.mock_mode: bool = settings.mock_mt5

        self.latency_history: Deque[Dict[str, Any]] = deque(maxlen=180)
        self._min_latency_ms: Optional[float] = None
        self._max_latency_ms: Optional[float] = None
        self._sum_latency_ms: float = 0.0
        self._latency_samples: int = 0
        self.last_latency_ms: float = 0.0
        self.last_interval_sec: float = 0.0
        self._last_tick_mono: Optional[float] = None
        self._last_publisher_mono: Optional[float] = None
        self.last_publisher_seen_utc: Optional[str] = None

        self.outages: List[Dict[str, Any]] = []
        self.current_outage: Optional[Dict[str, Any]] = None
        self.recent_errors: Deque[Dict[str, Any]] = deque(maxlen=50)
        self.symbol_stats: Dict[str, Dict[str, Any]] = {}

    def record_poll(
        self,
        *,
        duration_ms: float,
        mt5_connected: bool,
        mock_mode: bool,
        ticks: List[TickQuote],
        errors: List[str],
    ) -> None:
        now_mono = time.monotonic()
        now_dt = _utc_now()
        now_iso = _utc_iso(now_dt)

        interval_sec = (
            round(now_mono - self._last_poll_mono, 3)
            if self._last_poll_mono is not None
            else 0.0
        )
        self._last_poll_mono = now_mono
        self.last_interval_sec = interval_sec

        self.total_polls += 1
        self.mt5_connected = mt5_connected
        self.mock_mode = mock_mode

        duration_ms = round(duration_ms, 2)
        self.last_latency_ms = duration_ms
        self._sum_latency_ms += duration_ms
        self._latency_samples += 1
        if self._min_latency_ms is None or duration_ms < self._min_latency_ms:
            self._min_latency_ms = duration_ms
        if self._max_latency_ms is None or duration_ms > self._max_latency_ms:
            self._max_latency_ms = duration_ms

        self.latency_history.append(
            {
                "timestamp_utc": now_iso,
                "latency_ms": duration_ms,
                "interval_sec": interval_sec,
                "ticks": len(ticks),
                "errors": len(errors),
            }
        )

        # Outage / disconnect detection
        is_disconnected = (not mock_mode and not mt5_connected) or (
            len(ticks) == 0 and len(errors) > 0
        )
        if is_disconnected:
            self.failed_polls += 1
            reason = errors[0] if errors else "MT5 terminal disconnected"
            if self.current_outage is None:
                self.current_outage = {
                    "started_at_utc": now_iso,
                    "_start_mono": now_mono,
                    "ended_at_utc": None,
                    "duration_seconds": 0.0,
                    "reason": reason,
                }
            else:
                self.current_outage["duration_seconds"] = round(
                    now_mono - self.current_outage["_start_mono"], 2
                )
        else:
            self.successful_polls += 1
            if self.current_outage is not None:
                closed = {
                    "started_at_utc": self.current_outage["started_at_utc"],
                    "ended_at_utc": now_iso,
                    "duration_seconds": round(
                        now_mono - self.current_outage["_start_mono"], 2
                    ),
                    "reason": self.current_outage["reason"],
                }
                self.outages.append(closed)
                self.current_outage = None

        # Detect abnormal interval gap (stall)
        threshold = max(settings.outage_threshold_seconds, settings.refresh_interval_seconds * 2.5)
        if interval_sec > threshold and self.total_polls > 1:
            self.outages.append(
                {
                    "started_at_utc": now_iso,
                    "ended_at_utc": now_iso,
                    "duration_seconds": round(interval_sec - settings.refresh_interval_seconds, 2),
                    "reason": f"Poll interval gap detected ({interval_sec}s > {threshold:.1f}s)",
                }
            )

        # Per-symbol stats
        self.total_ticks_fetched += len(ticks)
        for t in ticks:
            self._record_symbol_tick(t)

        # Errors
        self.total_errors += len(errors)
        for err in errors:
            self.recent_errors.append({"timestamp_utc": now_iso, "message": err})

    def record_realtime_tick(self, tick: TickQuote) -> None:
        """Record one event-driven quote received from the MT5 Expert Advisor."""
        now_mono = time.monotonic()
        now_dt = _utc_now()
        now_iso = _utc_iso(now_dt)
        age_ms = max(0.0, (now_dt - tick.timestamp_utc).total_seconds() * 1000)

        self.total_ticks_received += 1
        self.total_ticks_fetched += 1
        self.mt5_connected = True
        self._last_publisher_mono = now_mono
        self.last_publisher_seen_utc = now_iso
        self.last_interval_sec = (
            round(now_mono - self._last_tick_mono, 3)
            if self._last_tick_mono is not None
            else 0.0
        )
        self._last_tick_mono = now_mono

        self.last_latency_ms = round(age_ms, 2)
        self._sum_latency_ms += self.last_latency_ms
        self._latency_samples += 1
        if self._min_latency_ms is None or self.last_latency_ms < self._min_latency_ms:
            self._min_latency_ms = self.last_latency_ms
        if self._max_latency_ms is None or self.last_latency_ms > self._max_latency_ms:
            self._max_latency_ms = self.last_latency_ms
        self.latency_history.append(
            {
                "timestamp_utc": now_iso,
                "latency_ms": self.last_latency_ms,
                "interval_sec": self.last_interval_sec,
                "ticks": 1,
                "errors": 0,
            }
        )
        self._record_symbol_tick(tick)

    def record_publisher_heartbeat(self) -> None:
        """Refresh publisher connectivity when the market has no new tick events."""
        now_mono = time.monotonic()
        self.mt5_connected = True
        self._last_publisher_mono = now_mono
        self.last_publisher_seen_utc = _utc_iso()

    def _record_symbol_tick(self, tick: TickQuote) -> None:
        entry = self.symbol_stats.setdefault(
            tick.canonical_symbol,
            {
                "symbol": tick.symbol,
                "canonical_symbol": tick.canonical_symbol,
                "asset_class": tick.asset_class.value,
                "ticks_count": 0,
                "error_count": 0,
            },
        )
        entry["symbol"] = tick.symbol
        entry["ticks_count"] += 1
        entry["last_bid"] = tick.bid
        entry["last_ask"] = tick.ask
        entry["last_mid"] = tick.mid
        entry["last_spread"] = tick.spread
        entry["digits"] = tick.digits
        entry["source"] = tick.source
        entry["last_timestamp_utc"] = (
            tick.timestamp_utc.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
        )

    def get_snapshot(self) -> Dict[str, Any]:
        uptime = round(time.monotonic() - self._start_mono, 2)
        avg_latency = (
            round(self._sum_latency_ms / self._latency_samples, 2)
            if self._latency_samples > 0
            else 0.0
        )
        publisher_timeout = max(settings.heartbeat_interval_seconds * 2, 15.0)
        publisher_connected = (
            self._last_publisher_mono is not None
            and time.monotonic() - self._last_publisher_mono <= publisher_timeout
        )
        mt5_connected = (
            publisher_connected if settings.stream_mode == "realtime" else self.mt5_connected
        )
        total_downtime = sum(o["duration_seconds"] for o in self.outages)
        active_outage = None
        if self.current_outage is not None:
            dur = round(time.monotonic() - self.current_outage["_start_mono"], 2)
            total_downtime += dur
            active_outage = {
                "started_at_utc": self.current_outage["started_at_utc"],
                "ended_at_utc": None,
                "duration_seconds": dur,
                "reason": self.current_outage["reason"],
            }

        reports_dir = Path(settings.reports_dir)
        return {
            "session_id": self.session_id,
            "started_at_utc": self.started_at_utc,
            "generated_at_utc": _utc_iso(),
            "uptime_seconds": uptime,
            "mt5_connected": mt5_connected,
            "mock_mode": self.mock_mode,
            "stream_mode": settings.stream_mode,
            "refresh_interval_seconds": settings.refresh_interval_seconds,
            "total_ticks_received": self.total_ticks_received,
            "last_publisher_seen_utc": self.last_publisher_seen_utc,
            "feed_metrics": {
                "realtime": {
                    "ticks_received": self.total_ticks_received,
                    "publisher_connected": publisher_connected,
                    "last_publisher_seen_utc": self.last_publisher_seen_utc,
                    "latest_tick_age_ms": self.last_latency_ms,
                },
                "scheduled": {
                    "poll_cycles": self.total_polls,
                    "successful_polls": self.successful_polls,
                    "failed_polls": self.failed_polls,
                    "last_poll_interval_seconds": self.last_interval_sec,
                },
            },
            "total_polls": self.total_polls,
            "successful_polls": self.successful_polls,
            "failed_polls": self.failed_polls,
            "total_ticks_fetched": self.total_ticks_fetched,
            "total_errors": self.total_errors,
            "latency_ms": {
                "last": self.last_latency_ms,
                "avg": avg_latency,
                "min": self._min_latency_ms if self._min_latency_ms is not None else 0.0,
                "max": self._max_latency_ms if self._max_latency_ms is not None else 0.0,
            },
            "last_interval_sec": self.last_interval_sec,
            "outages_count": len(self.outages) + (1 if active_outage else 0),
            "total_downtime_seconds": round(total_downtime, 2),
            "current_outage": active_outage,
            "outages": self.outages,
            "recent_errors": list(self.recent_errors),
            "latency_history": list(self.latency_history),
            "symbols": self.symbol_stats,
            "report_files": {
                "latest_json": str(reports_dir / "latest_session_report.json"),
                "latest_md": str(reports_dir / "latest_session_report.md"),
                "session_json": str(reports_dir / f"session_{self.session_id}.json"),
                "session_md": str(reports_dir / f"session_{self.session_id}.md"),
            },
        }

    def maybe_save_report(self) -> None:
        now_mono = time.monotonic()
        if (now_mono - self._last_report_save_mono) >= settings.report_save_interval_seconds:
            self.save_report()

    def save_report(self) -> Dict[str, str]:
        self._last_report_save_mono = time.monotonic()
        snap = self.get_snapshot()
        reports_dir = Path(settings.reports_dir)
        reports_dir.mkdir(parents=True, exist_ok=True)

        # Write JSON (exclude full 180-point chart array from compact? Keep it — it's tiny and useful!)
        json_text = json.dumps(snap, ensure_ascii=False, indent=2)
        latest_json = reports_dir / "latest_session_report.json"
        session_json = reports_dir / f"session_{self.session_id}.json"
        latest_json.write_text(json_text, encoding="utf-8")
        session_json.write_text(json_text, encoding="utf-8")

        # Write human + AI readable Markdown report
        md_text = self._render_markdown(snap)
        latest_md = reports_dir / "latest_session_report.md"
        session_md = reports_dir / f"session_{self.session_id}.md"
        latest_md.write_text(md_text, encoding="utf-8")
        session_md.write_text(md_text, encoding="utf-8")

        return {
            "latest_json": str(latest_json.resolve()),
            "latest_md": str(latest_md.resolve()),
            "session_json": str(session_json.resolve()),
            "session_md": str(session_md.resolve()),
        }

    @staticmethod
    def _render_markdown(snap: Dict[str, Any]) -> str:
        lat = snap["latency_ms"]
        mode = "Mock (محاكاة)" if snap["mock_mode"] else ("MT5 Live (متصل)" if snap["mt5_connected"] else "MT5 Disconnected (منقطع)")
        lines = [
            f"# تقرير جلسة المراقبة الحية — `{snap['session_id']}`",
            "",
            f"- **بداية الجلسة (UTC):** `{snap['started_at_utc']}`",
            f"- **آخر تحديث للتقرير (UTC):** `{snap['generated_at_utc']}`",
            f"- **مدة التشغيل:** `{snap['uptime_seconds']} ثانية`",
            f"- **وضع الاتصال:** `{mode}`",
            f"- **نوع التدفق:** `{snap['stream_mode']}`",
            f"- **معدل التحديث المضبوط:** `{snap['refresh_interval_seconds']} ثانية`",
            "",
            "## 1. ملخص الأداء وزمن الوصول (Latency & Reliability)",
            "| المؤشر | القيمة |",
            "|---|---|",
            f"| إجمالي دورات السحب (`total_polls`) | {snap['total_polls']} |",
            f"| الدورات الناجحة (`successful_polls`) | {snap['successful_polls']} |",
            f"| الدورات الفاشلة (`failed_polls`) | {snap['failed_polls']} |",
            f"| إجمالي التيكات المسحوبة (`total_ticks_fetched`) | {snap['total_ticks_fetched']} |",
            f"| التيكات المستلمة عبر التدفق الفوري (`total_ticks_received`) | {snap['total_ticks_received']} |",
            f"| متوسط زمن الوصول (`avg_latency_ms`) | {lat['avg']} ms |",
            f"| أقل زمن وصول (`min_latency_ms`) | {lat['min']} ms |",
            f"| أعلى زمن وصول (`max_latency_ms`) | {lat['max']} ms |",
            f"| آخر زمن وصول (`last_latency_ms`) | {lat['last']} ms |",
            f"| عدد الانقطاعات (`outages_count`) | {snap['outages_count']} |",
            f"| إجمالي مدة الانقطاع (`total_downtime_seconds`) | {snap['total_downtime_seconds']} ثانية |",
            "",
            "## 2. حالة الأصول المراقبة",
            "| الرمز | الفئة | Bid | Ask | Spread | عدد التحديثات | المصدر | آخر توقيت (UTC) |",
            "|---|---|---:|---:|---:|---:|---|---|",
        ]
        for sym, st in sorted(snap["symbols"].items()):
            lines.append(
                f"| `{sym}` | `{st.get('asset_class', '')}` | {st.get('last_bid', '-')} | "
                f"{st.get('last_ask', '-')} | {st.get('last_spread', '-')} | "
                f"{st.get('ticks_count', 0)} | `{st.get('source', '-')}` | `{st.get('last_timestamp_utc', '-')}` |"
            )

        lines.extend(["", "## 3. سجل الانقطاعات (Outages)"])
        if not snap["outages"] and not snap["current_outage"]:
            lines.append("- لا توجد أي انقطاعات مسجلة حتى الآن.")
        else:
            lines.append("| البداية (UTC) | النهاية (UTC) | المدة (ثانية) | السبب |")
            lines.append("|---|---|---:|---|")
            for o in snap["outages"]:
                lines.append(
                    f"| `{o['started_at_utc']}` | `{o['ended_at_utc']}` | {o['duration_seconds']} | {o['reason']} |"
                )
            if snap["current_outage"]:
                o = snap["current_outage"]
                lines.append(
                    f"| `{o['started_at_utc']}` | *(مستمر الآن)* | {o['duration_seconds']} | {o['reason']} |"
                )

        if snap["recent_errors"]:
            lines.extend(["", "## 4. آخر الأخطاء المسجلة"])
            for e in snap["recent_errors"][-15:]:
                lines.append(f"- `{e['timestamp_utc']}` — {e['message']}")

        return "\n".join(lines) + "\n"


telemetry = SessionTelemetry()
