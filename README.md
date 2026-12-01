# MT5 Live Price Stream API

واجهة برمجة تطبيقات (API) مبنية بـ **FastAPI** و **Python** تستقبل ticks من Expert Advisor داخل **MetaTrader 5 (MT5)** وتوزعها عبر `WebSocket` و`SSE` وREST. تدفق ticks هو الوضع الافتراضي؛ ويمكن اختيار الاستطلاع المجدول من لوحة العرض أو الإعدادات كمسار بديل.

---

## نظرة عامة

صُمّم هذا المشروع ليكون جسراً محلياً خفيفاً وموثوقاً بين منصة **MetaTrader 5** وتطبيقات المستخدم النهائي أو لوحات التحكم أو سكربتات التحليل:

- **تدفق ticks افتراضي:** يلتقط Expert Advisor أحداث MT5 ويرسل أحدث سعر عبر HTTP كل 50ms افتراضياً. يتطلب تركيب EA على مخطط كل أصل والسماح بعنوان API في إعدادات WebRequest في MT5.
- **استطلاع مجدول اختياري:** يمكن التبديل من لوحة العرض إلى `scheduled`، حيث يستطلع Python MT5 وفق `REFRESH_INTERVAL_SECONDS` (5 ثوانٍ افتراضياً، والحد الأدنى 0.5).
- **توحيد صيغة البيانات:** تُحوَّل جميع الأسعار إلى نموذج قياسي موحّد (`TickQuote`) مستلهم من معايير مزوّدي بيانات السوق الماليين (مثل Twelve Data و Finnhub و Polygon.io و TraderMade و MetaApi).
- **تخصيص الاشتراكات لكل مستخدم:** يستطيع كل عميل متصل عبر `WebSocket` أو `SSE` تحديد قائمة الرموز التي يريد متابعتها فقط، وتعديلها لحظياً دون التأثير على بقية العملاء.
- **حزم بيانات قابلة للتصدير والاستيراد:** يدعم مسار `/v1/export` تنزيل لقطة الأسعار بصيغ `JSON` و `CSV` و `NDJSON` مع ترويسة `Content-Disposition`.
- **وضع المحاكاة (`MOCK_MT5=true`):** يوفّر محاكياً حتمياً للأسعار لتشغيل الخادم واختباره على أي نظام تشغيل دون الحاجة إلى تشغيل منصة MT5.

### حدود النطاق الحالية (ما يقدمه المشروع فعلياً)
- يقدّم المشروع **آخر لقطة سعرية (Tick Quote)** وتدفقاً مستمراً للتحديثات في الذاكرة (`in-memory cache & pub-sub`).
- **لا يتضمن** قاعدة بيانات لتخزين السجل التاريخي للأسعار أو استخراج شموع `OHLCV` التاريخية في هذا الإصدار.
- الاستطلاع المجدول عبر حزمة Python الرسمية يتطلب Windows؛ أما تدفق EA فيتطلب MT5/Windows عند الناشر، ويمكنه إرسال ticks إلى API على عنوان شبكة يمكن الوصول إليه.
- تدفق EA مدفوع بالأحداث وليس polling، لكن لا يمكن ضمان تأخير صفري؛ زمن الشبكة وتنفيذ `WebRequest` يؤثران على وصول كل tick.

---

## الأصول والرموز المدعومة

### 1. الأصول الافتراضية (تُحمل تلقائياً عند التشغيل)
| الفئة (`asset_class`) | الرموز القياسية (`canonical_symbol`) | المرادفات المدعومة تلقائياً |
|---|---|---|
| **الفوركس الرئيسي (`forex`)** | `EURUSD`, `GBPUSD`, `USDJPY`, `USDCHF`, `USDCAD`, `AUDUSD`, `NZDUSD` | يدعم إزالة الفواصل مثل `EUR/USD` أو `EUR_USD` |
| **المعادن (`metal`)** | `XAUUSD` | `GOLD` |
| **الطاقة / النفط (`energy`)** | `WTI`, `BRENT` | `USOIL`, `CL`, `XTIUSD`, `WTIUSD` → `WTI` \| `UKOIL`, `BRN` → `BRENT` |

### 2. الرموز المخصصة ولاحقات الوسطاء (`custom`)
- يمكن للمستخدم طلب **أي رمز متاح في نافذة Market Watch** لدى وسيطه في MT5 (مثل الأسهم، المؤشرات، العملات الرقمية، أو أزواج الفوركس الفرعية).
- يدعم `SymbolRegistry` مطابقة لاحقات الوسطاء تلقائياً في MT5 (مثل `EURUSD.pro` أو `XAUUSD.m`).

---

## المعمارية وتدفق البيانات

```text
MetaTrader 5 Expert Advisor (OnTick) ── HTTP POST ──► FastAPI Ingest
                 │                                         │
                 └── scheduled mode: Python MT5 polling ───┘
                 ▼
       Poller & In-Memory Cache (src/mt5_stream/poller.py)
        │  يستقبل ticks الفورية أو نتائج الاستطلاع المجدول
        │  وينشئ قناة asyncio.Queue مستقلة لكل مشترك
        │
        ├──► REST Snapshot   : GET /v1/quotes , GET /v1/quotes/{symbol}
        ├──► Data Export     : GET /v1/export?format=json|csv|ndjson
        ├──► WebSocket       : WS  /v1/ws (subscribe / unsubscribe / set_symbols / ping)
        └──► SSE Stream      : GET /v1/stream/sse?symbols=...
```

---

## هيكلة المجلدات

```text
API-MT5 -Price/
├── .env.example                        # قالب متغيرات البيئة والإعدادات
├── .gitignore                          # استثناء الملفات المؤقتة و .env و __pycache__
├── pyproject.toml                      # إعدادات الحزمة والاعتماديات و pytest / ruff
├── requirements.txt                    # قائمة المكتبات المطلوبة مع الإصدارات
├── run.py                              # نقطة التشغيل الرئيسية عبر uvicorn
├── README.md                           # التوثيق الرئيسي للمشروع (هذا الملف)
├── mt5_ea/
│   └── MT5RealtimePublisher.mq5        # ناشر ticks الفوري من MT5 إلى API
├── scripts/
│   └── Start_MT5_Stream.bat            # ملف تشغيل مباشر (MT5 + API + Chrome)
├── reports/
│   ├── .gitkeep                        # مجلد حفظ تقارير الجلسات الحية (JSON + Markdown)
│   └── benchmark_1h_session.md         # عينة تقرير اختبار حي لمدة ساعة كاملة
├── docs/
│   ├── MARKET_RESEARCH.md              # مقارنة معايير مزوّدي بيانات السوق الماليين
│   ├── ARCHITECTURE.md                 # التصميم المعماري وعقود البيانات والواجهة
│   ├── API_REFERENCE.md                # المرجع التقني الكامل لنقاط النهاية والبروتوكولات
│   ├── MT5_SETUP_AND_DEPLOYMENT.md     # دليل ربط MT5 محلياً وإعدادات النشر على Windows/Docker
│   └── CLIENT_EXAMPLES.md              # أمثلة عملية جاهزة (Python, JavaScript, curl)
├── src/
│   └── mt5_stream/
│       ├── __init__.py                 # تهيئة الحزمة وإصدارها
│       ├── config.py                   # تحميل الإعدادات عبر pydantic-settings وحفظ التعديلات الحية
│       ├── models.py                   # نماذج Pydantic القياسية (TickQuote, SymbolInfo, ErrorEnvelope...)
│       ├── symbols.py                  # سجل الرموز الافتراضية وتطبيع الأسماء والمرادفات
│       ├── mt5_client.py               # محول الاتصال بـ MetaTrader 5 وإعادة الاتصال التلقائي ووضع المحاكاة
│       ├── poller.py                   # إدارة الاستطلاع المجدول وذاكرة الأسعار وpub-sub
│       ├── telemetry.py                # مراقبة زمن الوصول (Latency) والانقطاعات وحفظ التقارير التلقائي
│       └── api/
│           ├── __init__.py
│           ├── app.py                  # مصنع تطبيق FastAPI ودورة الحياة (lifespan) ومعالجات الأخطاء
│           ├── auth.py                 # التحقق من مفاتيح API (X-API-Key / Bearer / ?api_key=)
│           ├── exporters.py            # منسّقات التصدير (JSON / CSV / NDJSON)
│           ├── routes_rest.py          # مسارات REST (/health, /v1/symbols, /v1/quotes, /v1/export)
│           ├── routes_stream.py        # مسارات البث المباشر (WS /v1/ws و GET /v1/stream/sse)
│           ├── routes_ingest.py        # استقبال ticks ونبض EA في الوضع الفوري
│           └── routes_dashboard.py     # لوحة المراقبة الحية (/dashboard) والإعدادات (/v1/settings) والقياسات (/v1/telemetry)
└── tests/
    ├── __init__.py
    ├── conftest.py                     # تجهيز بيئة الاختبار (MOCK_MT5=true)
    ├── test_symbols_and_models.py      # اختبارات الرموز والنماذج القياسية
    ├── test_poller.py                  # اختبارات محرك السحب وعزل المشتركين
    ├── test_api_rest_and_export.py     # اختبارات REST والتصدير والمصادقة
    ├── test_api_streaming.py           # اختبارات WebSocket و SSE
    ├── test_dashboard_and_telemetry.py # اختبارات لوحة المراقبة والإعدادات والتقارير
    └── test_realtime_ingestion.py      # اختبارات استقبال ticks الفورية والتحويل بين الوضعين
```

---

## التفاصيل التقنية

### 1. نموذج السعر القياسي (`TickQuote`)
كل تحديث سعر يخرج من الـ API يحمل الحقول التالية:
- `symbol`: اسم الرمز كما طُلب أو كما هو في MT5.
- `canonical_symbol`: الاسم المعياري الموحد بدون لاحقة الوسيط.
- `asset_class`: فئة الأصل (`forex` | `metal` | `energy` | `custom`).
- `bid` / `ask`: سعر العرض والطلب.
- `mid`: السعر الوسطي `(bid + ask) / 2`.
- `spread`: الفارق السعري `ask - bid`.
- `digits`: عدد الخانات العشرية للرمز.
- `volume`: حجم التداول / التيك إن توفر (`integer | null`).
- `timestamp_utc`: التوقيت العالمي بصيغة ISO-8601 (`YYYY-MM-DDTHH:MM:SS.mmmZ`).
- `timestamp_ms`: الطابع الزمني بالميلي ثانية (Unix Epoch UTC).
- `source`: مصدر السعر (`"mt5_realtime"` أو `"mt5_scheduled"` أو `"mock"`).

### 2. نقاط النهاية (Endpoints)
| البروتوكول | المسار | الوصف | المصادقة |
|---|---|---|---|
| `GET` | `/health` | حالة الخادم، حالة اتصال MT5، فترة التحديث، عدد المشتركين، ووقت التشغيل | عام (مفتوح دائماً) |
| `GET` | `/v1/symbols` | استعراض الرموز الافتراضية مع فلترة اختيارية عبر `asset_class` و `query` | حسب `API_KEYS` |
| `GET` | `/v1/quotes?symbols=EURUSD,XAUUSD` | لقطة الأسعار الحالية للرموز المحددة | حسب `API_KEYS` |
| `GET` | `/v1/quotes/{symbol}` | لقطة السعر الحالية لرمز واحد | حسب `API_KEYS` |
| `GET` | `/v1/export?symbols=...&format=json\|csv\|ndjson` | تنزيل حزمة الأسعار كملف مرفق (`quotes_YYYYMMDD_HHMMSS.<ext>`) | حسب `API_KEYS` |
| `WS` | `/v1/ws` | بث مباشر ثنائي الاتجاه مع إجراءات `subscribe`, `unsubscribe`, `set_symbols`, `ping` | حسب `API_KEYS` |
| `GET` | `/v1/stream/sse?symbols=...` | بث مستمر عبر Server-Sent Events (`retry: 6000` + `event: tick` + `event: heartbeat`) | حسب `API_KEYS` |
| `GET` | `/dashboard` | لوحة مراقبة حية بالعربية (الأسعار، متوسط البنج، الانقطاعات، الإعدادات، والتصدير) | عام |
| `GET` | `/v1/telemetry` | إحصائيات الجلسة الحية (زمن الوصول، الانقطاعات، عدد التحديثات) | حسب `API_KEYS` |
| `GET` / `PATCH` | `/v1/settings` | قراءة وتحديث نوع التدفق وإعداداته الحية | حسب `API_KEYS` |
| `POST` | `/v1/ingest/tick` | استقبال tick من EA في وضع `realtime` وتوزيعه للمشتركين | حسب `API_KEYS` |
| `POST` | `/v1/ingest/heartbeat` | التحقق من استمرار اتصال EA عند هدوء السوق | حسب `API_KEYS` |
| `POST` | `/v1/reports/save` | حفظ تقرير الجلسة فوراً في `reports/` بصيغتي JSON و Markdown | حسب `API_KEYS` |

كما يوفّر FastAPI توثيقاً تفاعلياً تلقائياً عند التشغيل عبر:
- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

### 3. المصادقة (`API_KEYS`)
- **وضع التطوير المفتوح (الافتراضي):** إذا تركت `API_KEYS` فارغاً في `.env`، تعمل جميع المسارات بدون مفتاح.
- **الوضع المحمي:** عند تعيين مفتاح أو أكثر في `API_KEYS` (مفصولة بفاصلة)، تتطلب جميع مسارات `/v1/*` تمرير المفتاح بإحدى الطرق الثلاث:
  1. ترويسة `X-API-Key: <key>`
  2. ترويسة `Authorization: Bearer <key>`
  3. معامل الاستعلام `?api_key=<key>` (مفيد لعملاء المتصفح في `WebSocket` و `EventSource`)
- عند فشل المصادقة: يُرجع REST رمز `401` بصيغة `ErrorEnvelope`، ويُغلق `WebSocket` برمز `4001`.

### 4. متغيرات البيئة (`.env`)
| المتغير | القيمة الافتراضية | الوصف |
|---|---|---|
| `STREAM_MODE` | `realtime` | `realtime` لتدفق EA المدفوع بالأحداث أو `scheduled` للاستطلاع الدوري |
| `REFRESH_INTERVAL_SECONDS` | `5.0` | فاصل الاستطلاع عند اختيار `STREAM_MODE=scheduled` فقط (أدنى قيمة `0.5`) |
| `HEARTBEAT_INTERVAL_SECONDS` | `15.0` | الفاصل الزمني (بالثواني) لإرسال نبضات الاتصال (`heartbeat`) |
| `API_KEYS` | *(فارغ)* | قائمة مفاتيح API الصالحة مفصولة بفاصلة |
| `MOCK_MT5` | `false` | تعيين `true` لمحاكاة الأسعار عند اختيار الوضع المجدول |
| `MT5_PATH` | *(فارغ)* | مسار ملف `terminal64.exe` اختيارياً |
| `MT5_LOGIN` / `MT5_PASSWORD` / `MT5_SERVER` | *(فارغ)* | بيانات الدخول البرمجي اختيارياً (أو استخدام الحساب المفتوح في MT5) |
| `DEFAULT_SYMBOLS` | `EURUSD,GBPUSD,USDJPY,USDCHF,USDCAD,AUDUSD,NZDUSD,XAUUSD,WTI,BRENT` | الرموز الافتراضية في الاستطلاع المجدول |
| `HOST` / `PORT` / `LOG_LEVEL` | `0.0.0.0` / `8000` / `info` | إعدادات خادم `uvicorn` |

---

## التثبيت والتشغيل

### المتطلبات
- **Python 3.11+** (تم الاختبار على Python 3.13.12).
- **Windows 10/11** مع برنامج **MetaTrader 5** مفتوح ومسجّل الدخول (للعمل بالأسعار الحقيقية).

### خطوات التثبيت
```powershell
git clone https://github.com/EngAlhassan404/mt5-live-price-stream-api.git
cd mt5-live-price-stream-api

python -m venv .venv
.venv\Scripts\Activate.ps1

pip install -r requirements.txt
pip install -e .
copy .env.example .env
```

### التشغيل بالبيانات الحقيقية من MT5
1. افتح منصة MetaTrader 5 وتأكد من ظهور الرموز المطلوبة في نافذة **Market Watch**.
2. شغّل الخادم:
```powershell
python run.py --host 0.0.0.0 --port 8000
```

### التشغيل بوضع المحاكاة (بدون MT5)
```powershell
$env:MOCK_MT5="true"
python run.py --host 127.0.0.1 --port 8000 --reload
```

---

## الاختبارات

يتضمن المستودع 18 اختباراً آلياً باستخدام `pytest` تغطي النماذج، وحلّ الرموز، ومحرك السحب، و REST، والتصدير، والمصادقة، و WebSocket، و SSE، واستقبال ticks وتبديل أنماط التدفق، ولوحة المراقبة والتقارير:

```powershell
$env:MOCK_MT5="true"
pytest
```

النتيجة المسجلة: **`13 passed in 5.33s`**.

كما تم تنفيذ اختبار تشغيل حي متصل مباشرةً بمنصة MetaTrader 5 لمدة ساعة كاملة (`3624.47 ثانية`) بمعدل تحديث 5 ثوانٍ، وحقق **719 دورة ناجحة من أصل 719 (نسبة نجاح 100%)** بإجمالي **7,190 تحديث سعر** وبمتوسط زمن وصول **`36.79 ms`** دون أي انقطاع أو حظر (التفاصيل في [reports/benchmark_1h_session.md](reports/benchmark_1h_session.md)).

---

## التوثيق التفصيلي الإضافي

- [دراسة معايير السوق (MARKET_RESEARCH.md)](docs/MARKET_RESEARCH.md)
- [التصميم المعماري (ARCHITECTURE.md)](docs/ARCHITECTURE.md)
- [مرجع الـ API الكامل (API_REFERENCE.md)](docs/API_REFERENCE.md)
- [دليل إعداد MT5 والنشر (MT5_SETUP_AND_DEPLOYMENT.md)](docs/MT5_SETUP_AND_DEPLOYMENT.md)
- [أمثلة عملية للعملاء (CLIENT_EXAMPLES.md)](docs/CLIENT_EXAMPLES.md)
