"""Dynamic web dashboard, live telemetry, runtime settings, and report export endpoints."""

from __future__ import annotations

from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import BaseModel, Field

from mt5_stream.api.auth import require_api_key
from mt5_stream.config import save_runtime_overrides, settings
from mt5_stream.symbols import SymbolRegistry
from mt5_stream.telemetry import telemetry

router = APIRouter(tags=["Dashboard & Telemetry"])


class RuntimeSettingsUpdate(BaseModel):
    """Payload for updating live runtime settings."""

    stream_mode: Optional[Literal["realtime", "scheduled"]] = None
    refresh_interval_seconds: Optional[float] = Field(None, ge=0.5, le=3600.0)
    heartbeat_interval_seconds: Optional[float] = Field(None, ge=1.0, le=3600.0)
    outage_threshold_seconds: Optional[float] = Field(None, ge=2.0, le=3600.0)
    report_save_interval_seconds: Optional[float] = Field(None, ge=5.0, le=3600.0)
    default_symbols: Optional[List[str]] = None


@router.get("/", include_in_schema=False)
async def root_redirect() -> RedirectResponse:
    return RedirectResponse(url="/dashboard")


@router.get("/v1/telemetry", dependencies=[Depends(require_api_key)])
async def get_telemetry() -> dict:
    """Return live session telemetry, latency stats, outages, and symbol counts."""
    return telemetry.get_snapshot()


@router.get("/v1/settings", dependencies=[Depends(require_api_key)])
async def get_runtime_settings() -> dict:
    """Return current runtime settings."""
    return {
        "refresh_interval_seconds": settings.refresh_interval_seconds,
        "stream_mode": settings.stream_mode,
        "heartbeat_interval_seconds": settings.heartbeat_interval_seconds,
        "outage_threshold_seconds": settings.outage_threshold_seconds,
        "report_save_interval_seconds": settings.report_save_interval_seconds,
        "default_symbols": list(settings.default_symbols),
        "mock_mt5": settings.mock_mt5,
        "api_keys_enabled": len(settings.api_keys) > 0,
    }


@router.patch("/v1/settings", dependencies=[Depends(require_api_key)])
async def update_runtime_settings(payload: RuntimeSettingsUpdate, request: Request) -> dict:
    """Update mutable settings live and persist them to runtime_settings.json."""
    previous_mode = settings.stream_mode
    if payload.stream_mode is not None:
        settings.stream_mode = payload.stream_mode
    if payload.refresh_interval_seconds is not None:
        settings.refresh_interval_seconds = payload.refresh_interval_seconds
    if payload.heartbeat_interval_seconds is not None:
        settings.heartbeat_interval_seconds = payload.heartbeat_interval_seconds
    if payload.outage_threshold_seconds is not None:
        settings.outage_threshold_seconds = payload.outage_threshold_seconds
    if payload.report_save_interval_seconds is not None:
        settings.report_save_interval_seconds = payload.report_save_interval_seconds
    if payload.default_symbols is not None:
        cleaned = [s.strip().upper() for s in payload.default_symbols if s and s.strip()]
        if not cleaned:
            raise HTTPException(status_code=400, detail="default_symbols cannot be empty")
        # Resolve canonical names while keeping custom symbols
        settings.default_symbols = [
            SymbolRegistry.resolve(s).canonical_symbol for s in cleaned
        ]

    request.app.state.poller.notify_configuration_changed(
        clear_cache=previous_mode != settings.stream_mode
    )
    save_runtime_overrides(settings)
    return await get_runtime_settings()


@router.post("/v1/reports/save", dependencies=[Depends(require_api_key)])
async def save_report_now() -> dict:
    """Force-save the current session report (JSON + Markdown) to disk."""
    paths = telemetry.save_report()
    return {"status": "saved", "files": paths}


@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
async def dashboard_page() -> HTMLResponse:
    """Serve the live Arabic RTL monitoring & settings dashboard."""
    return HTMLResponse(content=_DASHBOARD_HTML)


_DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>لوحة مراقبة MT5 Live Price Stream API</title>
  <style>
    :root {
      --bg: #0b1120;
      --card: #111827;
      --border: #1f2937;
      --text: #f3f4f6;
      --muted: #9ca3af;
      --accent: #38bdf8;
      --green: #22c55e;
      --red: #ef4444;
      --amber: #f59e0b;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: "Segoe UI", Tahoma, Arial, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.5;
    }
    .container {
      max-width: 1320px;
      margin: 0 auto;
      padding: 20px;
    }
    header {
      display: flex;
      flex-wrap: wrap;
      justify-content: space-between;
      align-items: center;
      gap: 12px;
      margin-bottom: 20px;
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }
    h1 { margin: 0; font-size: 1.45rem; }
    .subtitle { color: var(--muted); font-size: 0.9rem; margin-top: 2px; }
    .badges { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .badge {
      padding: 6px 12px;
      border-radius: 999px;
      font-size: 0.85rem;
      font-weight: 600;
      background: #1e293b;
      border: 1px solid var(--border);
    }
    .badge.ok { color: var(--green); border-color: rgba(34,197,94,0.4); background: rgba(34,197,94,0.1); }
    .badge.warn { color: var(--amber); border-color: rgba(245,158,11,0.4); background: rgba(245,158,11,0.1); }
    .badge.err { color: var(--red); border-color: rgba(239,68,68,0.4); background: rgba(239,68,68,0.1); }

    .kpis {
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(185px, 1fr));
      gap: 12px;
      margin-bottom: 20px;
    }
    .kpi {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 14px 16px;
    }
    .kpi-label { color: var(--muted); font-size: 0.82rem; }
    .kpi-val { font-size: 1.45rem; font-weight: 700; margin-top: 4px; direction: ltr; text-align: right; }

    .grid-2 {
      display: grid;
      grid-template-columns: 2fr 1fr;
      gap: 16px;
      margin-bottom: 20px;
    }
    @media (max-width: 980px) {
      .grid-2 { grid-template-columns: 1fr; }
    }
    .card {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
    }
    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: center;
      margin-bottom: 12px;
      gap: 10px;
      flex-wrap: wrap;
    }
    .card-title { font-size: 1.05rem; font-weight: 600; margin: 0; }

    table { width: 100%; border-collapse: collapse; font-size: 0.9rem; }
    th, td {
      padding: 9px 10px;
      border-bottom: 1px solid var(--border);
      text-align: right;
    }
    th { color: var(--muted); font-weight: 600; font-size: 0.82rem; }
    td.num { direction: ltr; text-align: left; font-family: Consolas, monospace; }
    tr.flash { background: rgba(56, 189, 248, 0.14); transition: background 0.6s ease; }

    .btn {
      background: #1e293b;
      color: var(--text);
      border: 1px solid var(--border);
      padding: 7px 12px;
      border-radius: 8px;
      cursor: pointer;
      font-size: 0.85rem;
      text-decoration: none;
      display: inline-block;
    }
    .btn:hover { border-color: var(--accent); color: var(--accent); }
    .btn.primary {
      background: #0284c7;
      border-color: #0284c7;
      color: #fff;
      font-weight: 600;
    }
    .btn.primary:hover { background: #0369a1; color: #fff; }

    .form-group { margin-bottom: 12px; }
    label { display: block; font-size: 0.84rem; color: var(--muted); margin-bottom: 4px; }
    input[type="number"], input[type="text"], textarea {
      width: 100%;
      background: #0f172a;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 0.9rem;
      direction: ltr;
    }
    select {
      width: 100%;
      background: #0f172a;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 10px;
      font-size: 0.9rem;
    }
    textarea { min-height: 70px; resize: vertical; font-family: Consolas, monospace; }

    .chart-box {
      width: 100%;
      height: 150px;
      background: #0f172a;
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px;
    }
    .status-msg { font-size: 0.85rem; margin-top: 8px; min-height: 20px; }
    .links-row { display: flex; gap: 8px; flex-wrap: wrap; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <div>
        <h1>لوحة مراقبة وبث أسعار MT5 المباشرة</h1>
        <div class="subtitle"><span id="modeDescription">تدفق ticks فوري من MT5 عبر EA</span> • تقرير الجلسة يُحفظ تلقائياً في <code>reports/latest_session_report.md</code></div>
      </div>
      <div class="badges">
        <span id="modeBadge" class="badge warn">تدفق ticks</span>
        <span id="mt5Badge" class="badge warn">جارٍ الفحص...</span>
        <span id="wsBadge" class="badge warn">WebSocket: جارٍ الاتصال...</span>
        <a class="btn" href="/docs" target="_blank">Swagger Docs</a>
      </div>
    </header>

    <section class="kpis">
      <div class="kpi">
        <div class="kpi-label">متوسط زمن الوصول (Avg Latency)</div>
        <div class="kpi-val" id="kpiAvgLat">-- ms</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">آخر زمن وصول (Last / Min / Max)</div>
        <div class="kpi-val" id="kpiLastLat">-- ms</div>
      </div>
      <div class="kpi">
        <div class="kpi-label" id="kpiFeedLabel">إجمالي التيكات المستلمة</div>
        <div class="kpi-val" id="kpiPolls">0</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">الانقطاعات (Outages / مدة التوقف)</div>
        <div class="kpi-val" id="kpiOutages">0 / 0s</div>
      </div>
      <div class="kpi">
        <div class="kpi-label">مدة التشغيل (Uptime)</div>
        <div class="kpi-val" id="kpiUptime">0s</div>
      </div>
    </section>

    <div class="grid-2">
      <!-- Live Prices Table -->
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">الأسعار الحية (Live Feed)</h2>
          <div class="links-row">
            <button class="btn" onclick="exportFeed('json')">تصدير JSON</button>
            <button class="btn" onclick="exportFeed('csv')">تصدير CSV</button>
            <button class="btn" onclick="exportFeed('ndjson')">تصدير NDJSON</button>
          </div>
        </div>
        <div style="overflow-x:auto;">
          <table>
            <thead>
              <tr>
                <th>الرمز</th>
                <th>الفئة</th>
                <th>Bid</th>
                <th>Ask</th>
                <th>Mid</th>
                <th>Spread</th>
                <th>المصدر</th>
                <th>آخر تحديث (UTC)</th>
              </tr>
            </thead>
            <tbody id="pricesBody">
              <tr><td colspan="8" style="text-align:center;color:var(--muted);">بانتظار أول دورة سحب...</td></tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Actual Settings Panel -->
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">اختيار التدفق وإعداداته</h2>
        </div>
        <div class="form-group">
          <label for="cfgStreamMode">مصدر التحديث — يعمل نوع واحد فقط في كل مرة</label>
          <select id="cfgStreamMode">
            <option value="realtime">فوري: ticks من Expert Advisor داخل MT5</option>
            <option value="scheduled">مجدول: استطلاع MT5 بالفاصل المحدد</option>
          </select>
        </div>
        <div id="modeHelp" class="status-msg"></div>
        <div class="form-group">
          <label>فاصل الاستطلاع المجدول (ثانية) — لا يضبط تدفق ticks الفوري</label>
          <input type="number" id="cfgRefresh" step="0.1" min="0.5" value="5" />
        </div>
        <div class="form-group">
          <label>فاصل نبض الاتصال (ثانية) — <code>heartbeat_interval_seconds</code></label>
          <input type="number" id="cfgHeartbeat" step="1" min="1" value="15" />
        </div>
        <div class="form-group">
          <label>عتبة اكتشاف الانقطاع (ثانية) — <code>outage_threshold_seconds</code></label>
          <input type="number" id="cfgOutage" step="1" min="2" value="15" />
        </div>
        <div class="form-group">
          <label>حفظ التقرير تلقائياً كل (ثانية)</label>
          <input type="number" id="cfgReportSave" step="5" min="5" value="30" />
        </div>
        <div class="form-group">
          <label>الرموز النشطة (مفصولة بفاصلة — يمكنك إضافة أي رمز MT5)</label>
          <textarea id="cfgSymbols"></textarea>
        </div>
        <div class="links-row">
          <button class="btn primary" onclick="saveSettings()">حفظ وتطبيق فوراً</button>
          <button class="btn" onclick="saveReportNow()">حفظ التقرير الآن</button>
        </div>
        <div id="settingsStatus" class="status-msg"></div>
      </div>
    </div>

    <div class="grid-2">
      <!-- Latency Chart -->
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">مخطط زمن الوصول (Latency ms — آخر 60 دورة)</h2>
        </div>
        <div class="chart-box">
          <svg id="latChart" width="100%" height="100%" viewBox="0 0 600 130" preserveAspectRatio="none"></svg>
        </div>
      </div>

      <!-- Outages & Errors Log -->
      <div class="card">
        <div class="card-header">
          <h2 class="card-title">سجل الانقطاعات والأخطاء</h2>
        </div>
        <div style="max-height:170px;overflow-y:auto;">
          <table>
            <thead>
              <tr>
                <th>الوقت (UTC)</th>
                <th>المدة</th>
                <th>السبب</th>
              </tr>
            </thead>
            <tbody id="outagesBody">
              <tr><td colspan="3" style="text-align:center;color:var(--green);">لا توجد انقطاعات مسجلة</td></tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  </div>

  <script>
    const quotesMap = new Map();
    let currentSymbols = [];
    let ws = null;

    function formatDuration(sec) {
      sec = Math.floor(sec || 0);
      const h = Math.floor(sec / 3600);
      const m = Math.floor((sec % 3600) / 60);
      const s = sec % 60;
      return (h > 0 ? h + "h " : "") + (m > 0 ? m + "m " : "") + s + "s";
    }

    async function loadSettings() {
      const res = await fetch("/v1/settings");
      if (!res.ok) return;
      const cfg = await res.json();
      document.getElementById("cfgStreamMode").value = cfg.stream_mode;
      document.getElementById("cfgRefresh").value = cfg.refresh_interval_seconds;
      document.getElementById("cfgHeartbeat").value = cfg.heartbeat_interval_seconds;
      document.getElementById("cfgOutage").value = cfg.outage_threshold_seconds;
      document.getElementById("cfgReportSave").value = cfg.report_save_interval_seconds;
      document.getElementById("cfgSymbols").value = cfg.default_symbols.join(", ");
      updateModeDisplay(cfg.stream_mode);
      currentSymbols = cfg.default_symbols;
      connectWS();
      fetchInitialQuotes();
    }

    function updateModeDisplay(mode) {
      const realtime = mode === "realtime";
      document.getElementById("cfgRefresh").disabled = realtime;
      document.getElementById("modeDescription").textContent = realtime
        ? "تدفق ticks فوري من MT5 عبر EA؛ يعتمد على اتصال MT5 والشبكة"
        : `استطلاع مجدول كل ${document.getElementById("cfgRefresh").value} ثانية`;
      document.getElementById("modeHelp").textContent = realtime
        ? "فعّل EA على مخطط كل أصل، وأضف عنوان API إلى قائمة WebRequest المسموح بها في MT5."
        : "يقوم الخادم بطلب آخر tick من MT5 دورياً؛ قد يزيد وقت الدورة مع زيادة عدد الرموز.";
      document.getElementById("modeBadge").textContent = realtime ? "Ticks فوري" : "استطلاع مجدول";
      document.getElementById("kpiFeedLabel").textContent = realtime
        ? "إجمالي ticks المستلمة من MT5"
        : "دورات الاستطلاع الناجحة / الإجمالي";
    }

    async function fetchInitialQuotes() {
      if (!currentSymbols.length) return;
      const res = await fetch("/v1/quotes?symbols=" + encodeURIComponent(currentSymbols.join(",")));
      if (!res.ok) return;
      const data = await res.json();
      (data.quotes || []).forEach(q => quotesMap.set(q.canonical_symbol, q));
      renderPrices();
    }

    async function saveSettings() {
      const statusEl = document.getElementById("settingsStatus");
      statusEl.textContent = "جارٍ الحفظ...";
      statusEl.style.color = "var(--amber)";
      const syms = document.getElementById("cfgSymbols").value
        .split(",").map(s => s.trim()).filter(Boolean);
      const body = {
        stream_mode: document.getElementById("cfgStreamMode").value,
        refresh_interval_seconds: parseFloat(document.getElementById("cfgRefresh").value),
        heartbeat_interval_seconds: parseFloat(document.getElementById("cfgHeartbeat").value),
        outage_threshold_seconds: parseFloat(document.getElementById("cfgOutage").value),
        report_save_interval_seconds: parseFloat(document.getElementById("cfgReportSave").value),
        default_symbols: syms
      };
      const res = await fetch("/v1/settings", {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body)
      });
      if (res.ok) {
        const updated = await res.json();
        currentSymbols = updated.default_symbols;
        updateModeDisplay(updated.stream_mode);
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ action: "set_symbols", symbols: currentSymbols }));
        }
        statusEl.textContent = "تم الحفظ والتطبيق بنجاح!";
        statusEl.style.color = "var(--green)";
      } else {
        const detail = await res.json().catch(() => ({}));
        statusEl.textContent = detail.detail || "فشل حفظ الإعدادات.";
        statusEl.style.color = "var(--red)";
      }
    }

    async function saveReportNow() {
      const statusEl = document.getElementById("settingsStatus");
      const res = await fetch("/v1/reports/save", { method: "POST" });
      if (res.ok) {
        statusEl.textContent = "تم حفظ التقرير في مجلد reports/ بنجاح.";
        statusEl.style.color = "var(--green)";
      }
    }

    function exportFeed(fmt) {
      const syms = currentSymbols.join(",") || "EURUSD,XAUUSD,WTI";
      window.open(`/v1/export?symbols=${encodeURIComponent(syms)}&format=${fmt}`, "_blank");
    }

    function connectWS() {
      if (ws) { try { ws.close(); } catch (_) {} }
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${location.host}/v1/ws`);
      const badge = document.getElementById("wsBadge");

      ws.onopen = () => {
        badge.textContent = "WebSocket: متصل";
        badge.className = "badge ok";
        if (currentSymbols.length) {
          ws.send(JSON.stringify({ action: "set_symbols", symbols: currentSymbols }));
        }
      };
      ws.onmessage = (ev) => {
        const msg = JSON.parse(ev.data);
        if (msg.event === "tick" && msg.data) {
          quotesMap.set(msg.data.canonical_symbol, msg.data);
          renderPrices(msg.data.canonical_symbol);
        }
      };
      ws.onclose = () => {
        badge.textContent = "WebSocket: منقطع (إعادة الاتصال...)";
        badge.className = "badge err";
        setTimeout(connectWS, 3000);
      };
    }

    function renderPrices(updatedSym = null) {
      const tbody = document.getElementById("pricesBody");
      const list = Array.from(quotesMap.values()).sort((a, b) =>
        a.canonical_symbol.localeCompare(b.canonical_symbol)
      );
      if (!list.length) return;
      tbody.innerHTML = list.map(q => {
        const cls = q.canonical_symbol === updatedSym ? "flash" : "";
        const d = q.digits ?? 5;
        return `<tr class="${cls}">
          <td><strong>${q.canonical_symbol}</strong> <span style="color:var(--muted);font-size:0.78rem;">(${q.symbol})</span></td>
          <td>${q.asset_class}</td>
          <td class="num">${Number(q.bid).toFixed(d)}</td>
          <td class="num">${Number(q.ask).toFixed(d)}</td>
          <td class="num">${Number(q.mid).toFixed(d)}</td>
          <td class="num">${Number(q.spread).toFixed(d)}</td>
          <td>${q.source}</td>
          <td class="num">${q.timestamp_utc}</td>
        </tr>`;
      }).join("");
    }

    function renderLatencyChart(history) {
      const svg = document.getElementById("latChart");
      const pts = (history || []).slice(-60);
      if (!pts.length) { svg.innerHTML = ""; return; }
      const maxVal = Math.max(...pts.map(p => p.latency_ms), 10);
      const w = 600, h = 130, pad = 10;
      const step = pts.length > 1 ? (w - pad * 2) / (pts.length - 1) : 0;
      const coords = pts.map((p, i) => {
        const x = pad + i * step;
        const y = h - pad - ((p.latency_ms / maxVal) * (h - pad * 2));
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      }).join(" ");
      svg.innerHTML = `<polyline fill="none" stroke="#38bdf8" stroke-width="2.5" points="${coords}" />`;
    }

    async function refreshTelemetry() {
      const res = await fetch("/v1/telemetry");
      if (!res.ok) return;
      const t = await res.json();

      const mt5Badge = document.getElementById("mt5Badge");
      if (t.mock_mode) {
        mt5Badge.textContent = "وضع المحاكاة (MOCK_MT5)";
        mt5Badge.className = "badge warn";
      } else if (t.mt5_connected) {
        mt5Badge.textContent = t.stream_mode === "realtime"
          ? "MT5 EA: متصل"
          : "MT5: متصل";
        mt5Badge.className = "badge ok";
      } else {
        mt5Badge.textContent = t.stream_mode === "realtime"
          ? "MT5 EA: لا توجد نبضات اتصال"
          : "MT5: منقطع!";
        mt5Badge.className = "badge err";
      }

      document.getElementById("kpiAvgLat").textContent = `${t.latency_ms.avg} ms`;
      document.getElementById("kpiLastLat").textContent = `${t.latency_ms.last} (${t.latency_ms.min}/${t.latency_ms.max})`;
      document.getElementById("kpiPolls").textContent = t.stream_mode === "realtime"
        ? `${t.feed_metrics.realtime.ticks_received}`
        : `${t.feed_metrics.scheduled.successful_polls} / ${t.feed_metrics.scheduled.poll_cycles}`;
      document.getElementById("kpiOutages").textContent = `${t.outages_count} / ${t.total_downtime_seconds}s`;
      document.getElementById("kpiUptime").textContent = formatDuration(t.uptime_seconds);

      renderLatencyChart(t.latency_history);

      const ob = document.getElementById("outagesBody");
      const allOutages = [...(t.outages || [])];
      if (t.current_outage) allOutages.push(t.current_outage);
      if (!allOutages.length) {
        ob.innerHTML = `<tr><td colspan="3" style="text-align:center;color:var(--green);">لا توجد انقطاعات مسجلة</td></tr>`;
      } else {
        ob.innerHTML = allOutages.slice().reverse().map(o => `<tr>
          <td class="num">${o.started_at_utc}</td>
          <td class="num">${o.duration_seconds}s</td>
          <td>${o.reason}</td>
        </tr>`).join("");
      }
    }

    loadSettings();
    document.getElementById("cfgStreamMode").addEventListener("change", (event) => {
      updateModeDisplay(event.target.value);
    });
    document.getElementById("cfgRefresh").addEventListener("input", () => {
      if (document.getElementById("cfgStreamMode").value === "scheduled") {
        updateModeDisplay("scheduled");
      }
    });
    refreshTelemetry();
    setInterval(refreshTelemetry, 3000);
  </script>
</body>
</html>
"""
