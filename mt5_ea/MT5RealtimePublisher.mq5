#property strict
#property version   "1.00"
#property description "Pushes chart-symbol MT5 ticks to the MT5 Live Price Stream API."

input string InpApiBaseUrl = "http://127.0.0.1:8000";
input string InpApiKey = "";
input int InpRequestTimeoutMs = 300;
input int InpHeartbeatSeconds = 5;
input int InpFlushIntervalMs = 50;
input int InpRetryIntervalMs = 1000;
input int InpMinPublishIntervalMs = 0;

MqlTick g_latest_tick;
bool g_has_pending_tick = false;
bool g_retry_pending = false;
long g_last_published_time_msc = -1;
double g_last_published_bid = 0.0;
double g_last_published_ask = 0.0;
ulong g_last_publish_attempt_ms = 0;
ulong g_last_publish_success_ms = 0;
ulong g_last_heartbeat_ms = 0;
ulong g_last_warning_ms = 0;

string ApiUrl(const string path)
{
   string base_url = InpApiBaseUrl;
   while(StringLen(base_url) > 0 &&
         StringSubstr(base_url, StringLen(base_url) - 1, 1) == "/")
   {
      base_url = StringSubstr(base_url, 0, StringLen(base_url) - 1);
   }
   return base_url + path;
}

string EscapeJson(const string value)
{
   string escaped = "";
   for(int i = 0; i < StringLen(value); i++)
   {
      ushort character = StringGetCharacter(value, i);
      if(character == 34)
         escaped += "\\\"";
      else if(character == 92)
         escaped += "\\\\";
      else if(character < 32)
         escaped += " ";
      else
         escaped += StringSubstr(value, i, 1);
   }
   return escaped;
}

string RequestHeaders(const bool include_content_type)
{
   string headers = "";
   if(include_content_type)
      headers += "Content-Type: application/json\r\n";
   if(StringLen(InpApiKey) > 0)
      headers += "X-API-Key: " + InpApiKey + "\r\n";
   return headers;
}

void Warn(const string message)
{
   ulong now_ms = GetTickCount64();
   if(now_ms - g_last_warning_ms >= 5000)
   {
      Print("[MT5RealtimePublisher] ", message);
      g_last_warning_ms = now_ms;
   }
}

bool Post(const string path, const string payload)
{
   char request_data[];
   char response_data[];
   string response_headers;
   StringToCharArray(payload, request_data, 0, WHOLE_ARRAY, CP_UTF8);
   if(ArraySize(request_data) > 0)
      ArrayResize(request_data, ArraySize(request_data) - 1);

   ResetLastError();
   int status_code = WebRequest(
      "POST",
      ApiUrl(path),
      RequestHeaders(StringLen(payload) > 0),
      InpRequestTimeoutMs,
      request_data,
      response_data,
      response_headers
   );
   if(status_code < 0)
   {
      Warn(StringFormat("WebRequest failed (error %d). Check MT5 WebRequest allowlist.", GetLastError()));
      return false;
   }
   if(status_code < 200 || status_code >= 300)
   {
      Warn(StringFormat("API returned HTTP %d for %s.", status_code, path));
      return false;
   }
   return true;
}

bool SendPendingTick()
{
   if(!g_has_pending_tick)
      return false;

   ulong now_ms = GetTickCount64();
   if(g_retry_pending &&
      now_ms - g_last_publish_attempt_ms < (ulong)InpRetryIntervalMs)
   {
      return false;
   }
   if(InpMinPublishIntervalMs > 0 &&
      now_ms - g_last_publish_success_ms < (ulong)InpMinPublishIntervalMs)
   {
      return false;
   }
   if(g_latest_tick.time_msc == g_last_published_time_msc &&
      g_latest_tick.bid == g_last_published_bid &&
      g_latest_tick.ask == g_last_published_ask)
   {
      g_has_pending_tick = false;
      return false;
   }

   g_last_publish_attempt_ms = now_ms;
   string payload = StringFormat(
      "{\"symbol\":\"%s\",\"bid\":%.10f,\"ask\":%.10f,"
      "\"timestamp_ms\":%I64d,\"digits\":%d,\"volume\":%I64d}",
      EscapeJson(_Symbol),
      g_latest_tick.bid,
      g_latest_tick.ask,
      g_latest_tick.time_msc,
      (int)SymbolInfoInteger(_Symbol, SYMBOL_DIGITS),
      g_latest_tick.volume
   );

   if(!Post("/v1/ingest/tick", payload))
   {
      g_retry_pending = true;
      return false;
   }

   g_last_published_time_msc = g_latest_tick.time_msc;
   g_last_published_bid = g_latest_tick.bid;
   g_last_published_ask = g_latest_tick.ask;
   g_last_publish_success_ms = GetTickCount64();
   g_retry_pending = false;
   g_has_pending_tick = false;
   return true;
}

void SendHeartbeat(const bool force = false)
{
   ulong now_ms = GetTickCount64();
   if(!force && now_ms - g_last_heartbeat_ms < (ulong)InpHeartbeatSeconds * 1000)
      return;

   g_last_heartbeat_ms = now_ms;
   Post("/v1/ingest/heartbeat", "{}");
}

int OnInit()
{
   if(StringLen(InpApiBaseUrl) == 0 ||
      InpRequestTimeoutMs <= 0 ||
      InpHeartbeatSeconds <= 0 ||
      InpFlushIntervalMs <= 0 ||
      InpRetryIntervalMs <= 0 ||
      InpMinPublishIntervalMs < 0)
   {
      Print("[MT5RealtimePublisher] Invalid input settings.");
      return INIT_PARAMETERS_INCORRECT;
   }

   ResetLastError();
   if(!EventSetMillisecondTimer(InpFlushIntervalMs))
   {
      Print("[MT5RealtimePublisher] Could not start publishing timer (error ", GetLastError(), ").");
      return INIT_FAILED;
   }
   SendHeartbeat(true);
   Print("[MT5RealtimePublisher] Publishing ", _Symbol, " to ", ApiUrl("/v1/ingest/tick"));
   return INIT_SUCCEEDED;
}

void OnDeinit(const int reason)
{
   EventKillTimer();
}

void OnTick()
{
   if(SymbolInfoTick(_Symbol, g_latest_tick))
      g_has_pending_tick = true;
}

void OnTimer()
{
   if(g_has_pending_tick)
      SendPendingTick();
   SendHeartbeat();
}
