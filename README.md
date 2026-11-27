# MT5 Live Price Stream API

واجهة برمجة تطبيقات (API) قياسية ومفتوحة المصدر مبنية بـ **FastAPI** و **Python** لسحب أسعار الأصول المالية مباشرةً من منصة **MetaTrader 5 (MT5)** المثبّتة محلياً على نظام Windows بمعدل تحديث افتراضي كل **5 ثوانٍ** (قابل للتعديل)، وتقديمها كخدمة بث مستمر (`WebSocket` و `SSE`) ولقطات فورية (`REST`) وحزم بيانات قابلة للتصدير والاستيراد (`JSON` / `CSV` / `NDJSON`).

---

## نظرة عامة

صُمّم هذا المشروع ليكون جسراً محلياً خفيفاً وموثوقاً بين منصة **MetaTrader 5** وتطبيقات المستخدم النهائي أو لوحات التحكم أو سكربتات التحليل:

- **سحب دوري مضبوط (5 ثوانٍ افتراضياً):** يقوم محرك خلفي (`Poller`) بسحب أسعار العرض والطلب (`Bid` / `Ask`) من MT5 كل `5.0` ثوانٍ عبر متغير `REFRESH_INTERVAL_SECONDS`.
- **توحيد صيغة البيانات:** تُحوَّل جميع الأسعار إلى نموذج قياسي موحّد (`TickQuote`) مستلهم من معايير مزوّدي بيانات السوق الماليين (مثل Twelve Data و Finnhub و Polygon.io و TraderMade و MetaApi).
- **تخصيص الاشتراكات لكل مستخدم:** يستطيع كل عميل متصل عبر `WebSocket` أو `SSE` تحديد قائمة الرموز التي يريد متابعتها فقط، وتعديلها لحظياً دون التأثير على بقية العملاء.
- **حزم بيانات قابلة للتصدير والاستيراد:** يدعم مسار `/v1/export` تنزيل لقطة الأسعار بصيغ `JSON` و `CSV` و `NDJSON` مع ترويسة `Content-Disposition`.
- **وضع المحاكاة (`MOCK_MT5=true`):** يوفّر محاكياً حتمياً للأسعار لتشغيل الخادم واختباره على أي نظام تشغيل دون الحاجة إلى تشغيل منصة MT5.

### حدود النطاق الحالية (ما يقدمه المشروع فعلياً)
- يقدّم المشروع **آخر لقطة سعرية (Tick Quote)** وتدفقاً مستمراً للتحديثات في الذاكرة (`in-memory cache & pub-sub`).
- **لا يتضمن** قاعدة بيانات لتخزين السجل التاريخي للأسعار أو استخراج شموع `OHLCV` التاريخية في هذا الإصدار.
- الاتصال الحقيقي بـ MetaTrader 5 يتطلب **نظام Windows** وتشغيل طرفية **MT5** محلياً (لأن حزمة `MetaTrader5` الرسمية تدعم Windows فقط).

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
MetaTrader 5 (Windows Local Terminal)  ── أو ──  Mock Driver (MOCK_MT5=true)
                 │
                 │  سحب كل 5 ثوانٍ (REFRESH_INTERVAL_SECONDS)
                 ▼
       Poller & In-Memory Cache (src/mt5_stream/poller.py)
        │  يجمع: DEFAULT_SYMBOLS ∪ رموز المشتركين النشطين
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
├── docs/
│   ├── MARKET_RESEARCH.md              # مقارنة معايير مزوّدي بيانات السوق الماليين
│   ├── ARCHITECTURE.md                 # التصميم المعماري وعقود البيانات والواجهة
│   ├── API_REFERENCE.md                # المرجع التقني الكامل لنقاط النهاية والبروتوكولات
│   ├── MT5_SETUP_AND_DEPLOYMENT.md     # دليل ربط MT5 محلياً وإعدادات النشر على Windows/Docker
│   └── CLIENT_EXAMPLES.md              # أمثلة عملية جاهزة (Python, JavaScript, curl)
├── src/
│   └── mt5_stream/
│       ├── __init__.py                 # تهيئة الحزمة وإصدارها
│       ├── config.py                   # تحميل الإعدادات عبر pydantic-settings
│       ├── models.py                   # نماذج Pydantic القياسية (TickQuote, SymbolInfo, ErrorEnvelope...)
│       ├── symbols.py                  # سجل الرموز الافتراضية وتطبيع الأسماء والمرادفات
│       ├── mt5_client.py               # محول الاتصال بـ MetaTrader 5 ووضع المحاكاة
│       ├── poller.py                   # محرك السحب الدوري (5 ثوانٍ) ونظام البث pub-sub
│       └── api/
│           ├── __init__.py
│           ├── app.py                  # مصنع تطبيق FastAPI ودورة الحياة (lifespan) ومعالجات الأخطاء
│           ├── auth.py                 # التحقق من مفاتيح API (X-API-Key / Bearer / ?api_key=)
│           ├── exporters.py            # منسّقات التصدير (JSON / CSV / NDJSON)
│           ├── routes_rest.py          # مسارات REST (/health, /v1/symbols, /v1/quotes, /v1/export)
│           └── routes_stream.py        # مسارات البث المباشر (WS /v1/ws و GET /v1/stream/sse)
└── tests/
    ├── __init__.py
    ├── conftest.py                     # تجهيز بيئة الاختبار (MOCK_MT5=true)
    ├── test_symbols_and_models.py      # اختبارات الرموز والنماذج القياسية
    ├── test_poller.py                  # اختبارات محرك السحب وعزل المشتركين
    ├── test_api_rest_and_export.py     # اختبارات REST والتصدير والمصادقة
    └── test_api_streaming.py           # اختبارات WebSocket و SSE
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
- `source`: مصدر السعر (`"mt5"` من المنصة الحقيقية أو `"mock"` من المحاكي).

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
| `REFRESH_INTERVAL_SECONDS` | `5.0` | الفاصل الزمني (بالثواني) لسحب الأسعار وبثها |
| `HEARTBEAT_INTERVAL_SECONDS` | `15.0` | الفاصل الزمني (بالثواني) لإرسال نبضات الاتصال (`heartbeat`) |
| `API_KEYS` | *(فارغ)* | قائمة مفاتيح API الصالحة مفصولة بفاصلة |
| `MOCK_MT5` | `false` | تعيين `true` لتشغيل المحاكي بدلاً من MT5 |
| `MT5_PATH` | *(فارغ)* | مسار ملف `terminal64.exe` اختيارياً |
| `MT5_LOGIN` / `MT5_PASSWORD` / `MT5_SERVER` | *(فارغ)* | بيانات الدخول البرمجي اختيارياً (أو استخدام الحساب المفتوح في MT5) |
| `DEFAULT_SYMBOLS` | `EURUSD,GBPUSD,USDJPY,USDCHF,USDCAD,AUDUSD,NZDUSD,XAUUSD,WTI,BRENT` | الرموز الافتراضية التي تُسحب منذ بدء التشغيل |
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

يتضمن المستودع 12 اختباراً آلياً باستخدام `pytest` تغطي النماذج، وحلّ الرموز، ومحرك السحب، و REST، والتصدير، والمصادقة، و WebSocket، و SSE:

```powershell
$env:MOCK_MT5="true"
pytest
```

النتيجة المسجلة: **`12 passed in 4.80s`**.

---

## التوثيق التفصيلي الإضافي

- [دراسة معايير السوق (MARKET_RESEARCH.md)](docs/MARKET_RESEARCH.md)
- [التصميم المعماري (ARCHITECTURE.md)](docs/ARCHITECTURE.md)
- [مرجع الـ API الكامل (API_REFERENCE.md)](docs/API_REFERENCE.md)
- [دليل إعداد MT5 والنشر (MT5_SETUP_AND_DEPLOYMENT.md)](docs/MT5_SETUP_AND_DEPLOYMENT.md)
- [أمثلة عملية للعملاء (CLIENT_EXAMPLES.md)](docs/CLIENT_EXAMPLES.md)
