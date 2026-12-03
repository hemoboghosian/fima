# راهنمای سهام و شاخص‌ها

[User guide](../README.md)

برای دریافت فهرست نمادهای بورس و فرابورس یا تاریخچهٔ روزانه، از توابع زیر استفاده کنید:

```python
from fima.TSETMC import get_ticker_historical_data, get_tickers

tickers = get_tickers()
history = get_ticker_historical_data(ticker="فملی")
print(history[["ClosingPrice", "TradeVolume"]].head())
```

آرگومان‌های `tse` و `ifb` اختیاری‌اند و هر دو پیش‌فرض `True` دارند؛ `details` پیش‌فرض `False` دارد. فراخوانی بدون آرگومان با `get_tickers(True, True, False)` یکسان است. برای انتخاب یک بازار:

```python
from fima import get_tickers

tickers = get_tickers()                 # Both exchanges, without Codal metadata
tse_tickers = get_tickers(ifb=False)    # TSE only
ifb_tickers = get_tickers(tse=False)    # IFB only
detailed_tickers = get_tickers(details=True)  # Both, with per-ticker Codal metadata
```

گزینهٔ `details=True` برای هر نماد واجد شرایط یک درخواست جداگانهٔ اطلاعات ناشر کدال می‌فرستد و می‌تواند به‌مراتب پرهزینه‌تر باشد؛ فراخوانی پیش‌فرض هیچ درخواست اطلاعات کدال نمی‌فرستد. انتخاب صریح مانند `get_tickers(tse=True, ifb=True)` همچنان معتبر است.

این فهرست فقط اعضای شاخص‌های منتخب منبع را از مسیرهای موجود TSETMC می‌گیرد: `GetIndexCompany/32097828799138957` برای بورس و `GetIndexCompany/43685683301327984` برای فرابورس. خروجی، فهرست جامع همهٔ ابزارهای تاریخی، منقضی، مشتقه یا سایر ابزارها نیست. ترتیب منبع (بورس سپس فرابورس)، برچسب‌های `TSE` و `IFB` و رشتهٔ دقیق `InstrumentCode` با صفرهای ابتدایی حفظ می‌شوند.

در تاریخچه، نام نماد با آرگومان `ticker` انتخاب می‌شود. اگر کد ابزار را می‌دانید، می‌توانید به‌جای نام از آرگومان `ticker_instrument_code` استفاده کنید. خروجی یک جدول پانداس با نمایهٔ تاریخ شمسی است؛ تاریخچه در این تابع فیلتر تاریخی ندارد. ستون‌های قیمت، تعداد و حجم معاملات از منبع دریافت می‌شوند و ترتیب برگشتی حفظ می‌شود.

ستون `ClosingPrice` قیمت پایانی رسمی، ستون `LastPrice` آخرین قیمت معامله و ستون `YesterdayPrice` قیمت مرجع بورس است. قیمت مرجع الزاماً با قیمت پایانی ردیف قبلی برابر نیست.

برای دریافت قیمت تعدیل‌شده، از گزینهٔ `adjust_prices=True` استفاده کنید. روش محاسبه، انتخاب تاریخ مبنا، ستون‌های افزوده و محدودیت‌ها در [راهنمای تعدیل قیمت](tsetmc-adjustment.md) آمده است.

اگر نام نماد پیدا نشود، تابع تاریخچه پیام چاپ می‌کند و `None` برمی‌گرداند. تاریخچهٔ روزانهٔ معتبر و بدون ردیف، جدول خالی با نمایهٔ `JalaliDate` برمی‌گرداند. خطاهای درخواست یا خواندن پاسخ منتشر می‌شوند. اگر کد ابزار در هر ردیف روزانه مفقود، نامعتبر یا با کد درخواست متفاوت باشد، تابع `ValueError` می‌دهد.

برای کشف توابع شاخص‌ها، معاملات درون‌روزی و سهامداران، [فهرست توابع عمومی](api.md) را ببینید.

## کشف و انتخاب ابزار

```python
from fima import get_tickers, get_ticker_historical_data

tickers = get_tickers(tse=True, ifb=True)
selected = tickers.loc[tickers["Ticker"].eq("فملی")].drop_duplicates(subset="InstrumentCode")
if len(selected) == 1:
    history = get_ticker_historical_data(ticker_instrument_code=selected.iloc[0]["InstrumentCode"])
    print(history.sort_index()[["ClosingPrice", "TradeVolume"]].tail())
else:
    print(selected[["Ticker", "InstrumentCode"]])
```

جستجوی نام پس از یکسان‌سازی حروف عربی و فارسی و حذف فاصله‌های ابتدا و انتها، نام دقیق را تطبیق می‌دهد. تکرار یک کد پذیرفته می‌شود. اگر چند کد متفاوت برای یک نام پیدا شود، تابع `ValueError` همراه با فهرست کدها می‌دهد. در این حالت، کد ابزار مورد نظر را از ستون `InstrumentCode` در خروجی `get_tickers` انتخاب کنید و همان رشته را با `ticker_instrument_code` بفرستید تا صفرهای ابتدایی حفظ شوند. کد صریح بر `ticker` مقدم است. فهرست `get_tickers` شرکت‌های شاخص‌های منتخب را پوشش می‌دهد.

`details=False` ستون‌های `InstrumentCode`، `Ticker`، `InstrumentName` و `Market` و نمایهٔ ردیف‌های هر منبع را نگه می‌دارد؛ نمایهٔ عددی ممکن است تکراری باشد. `details=True` برچسب اصلی نماد را به نمایهٔ `Ticker` می‌برد و ستون‌های `FiscalYear`، `Auditor`، `Website`، `Capital` و `ActivitySubject` را اضافه می‌کند. `Capital` همان مقدار و واحد `listedCapital` در پاسخ ناشر است.

برای درخواست اطلاعات ناشر، فاصله‌های ابتدا و انتها حذف می‌شوند و برای تشخیص نمادهای هم‌نام، حروف عربی و فارسی نیز یکسان‌سازی می‌شوند. اگر یک نماد در بازارهای انتخاب‌شده چند `InstrumentCode` داشته باشد، همهٔ ردیف‌ها با اطلاعات تکمیلی خالی حفظ می‌شوند و پیام `Ambiguous TSETMC ticker` نماد و کدهای نامزد را نشان می‌دهد. برای این نماد درخواست اطلاعات ناشر فرستاده نمی‌شود. ردیف‌های تکراری با همان کد ابزار می‌توانند از یک پاسخ ناشر استفاده کنند.

پاسخ ناشر بر اساس نماد است. شناسه و کد ملی ناشر در پاسخ کدال با شناسهٔ ابزار در فهرست شرکت‌های شاخص قابل تطبیق نیستند. یکتا بودن نماد در بازارهای انتخاب‌شده به‌تنهایی هویت ناشر را تأیید نمی‌کند. اگر `displaySymbol` پاسخ با نماد ابزار ناسازگار باشد، درخواست ناموفق باشد، یا ساختار و فیلدهای لازم معتبر نباشند، پیام چاپ می‌شود و هر پنج مقدار تکمیلی خالی می‌مانند. فیلدی که صراحتاً مقدار تهی دارد، به‌تنهایی خالی می‌ماند.

هر دو پرچم بازار `False` پیام `At least one of ifb and tse must be True` و جدول خالی بدون ستون می‌دهد و حتی با `details=True` هیچ درخواست شبکه‌ای نمی‌فرستد. خطاهای درخواست اولیه، JSON یا ساختار پاسخ منبع منتشر می‌شوند.

برای دریافت معاملات درون‌روزی، ارزش بازار، سهامداران یا معاملات حقیقی و حقوقی، کد ابزار مورد نظر را از فهرست انتخاب کنید. پس از انتخاب، خط مربوط به دادهٔ مورد نیازتان را اجرا کنید. دریافت تاریخچه برای هر روز معاملاتی یک درخواست جداگانه می‌فرستد.

```python
from fima import (
    get_tickers,
    get_ticker_intraday_trades,
    get_ticker_historical_market_caps,
    get_ticker_historical_shareholders,
    get_ticker_historical_trades_client_type,
)

tickers = get_tickers(tse=True, ifb=True)
candidates = tickers.loc[tickers["Ticker"].eq("فملی"), ["Ticker", "InstrumentCode"]]
if not candidates.empty:
    print(candidates.drop_duplicates())
    code = input("کد ابزار مورد نظر: ").strip()
    if code not in candidates["InstrumentCode"].tolist():
        raise ValueError("کد را از فهرست ابزارها انتخاب کنید.")
    trades = get_ticker_intraday_trades(ticker_instrument_code=code)
    market_caps = get_ticker_historical_market_caps(ticker_instrument_code=code)
    shareholders = get_ticker_historical_shareholders(ticker_instrument_code=code)
    client_types = get_ticker_historical_trades_client_type(ticker_instrument_code=code)
```

آرگومان `ticker_instrument_code` فقط به‌صورت آرگومان کلیدی پذیرفته می‌شود و باید رشته‌ای غیرخالی از ارقام `0` تا `9` باشد. صفرهای ابتدایی بخشی از کدند. اگر هر دو آرگومان داده شوند، کد تعیین‌کننده است و نام جستجو یا با کد تطبیق داده نمی‌شود. بدون کد، یک نام دقیق و یکتا لازم است.

هویت ابزار و پوشش تاریخی منبع دو موضوع جداگانه‌اند. سه تابع تاریخچه از تاریخ‌های قیمت روزانه استفاده می‌کنند و کد هر ردیف قیمت را می‌سنجند. ردیف‌های نوع مشتری نیز با `insCode` سنجیده می‌شوند. برای سهامداران، `cIsin` اوراق، و برای تعداد سهام تاریخی، `instrumentID` و `cIsin` با مشخصات ابزار در TSETMC تطبیق داده می‌شوند. پاسخ تعداد سهام ممکن است مقدار جایگزین `0` را در `insCode` برگرداند. شناسهٔ اوراق ممکن است بین چند تابلوی همین اوراق مشترک باشد. در معاملات درون‌روزی، کد ردیف در صورت وجود بررسی می‌شود؛ ردیف‌هایی با `insCode` خالی شناسهٔ مستقلی برای تأیید ندارند. انتخاب کد به‌تنهایی دسترسی به جلسهٔ معاملاتی یا تاریخچهٔ کامل را تضمین نمی‌کند.

## شاخص‌ها و اجزا

```python
from fima import get_indexes_status, get_index_historical_data, get_index_companies

indexes = get_indexes_status()
print(indexes)
if not indexes.empty:
    index_name = indexes.index[0]  # نمونه: اولین شاخص فهرست، نه توصیهٔ سرمایه‌گذاری
    levels = get_index_historical_data(index_name)
    quotes, recent_closes = get_index_companies(index_name, thirty_days_history=True)
    print(levels.sort_index().tail())
```

نام دقیق شاخص را از نمایهٔ `get_indexes_status()` بگیرید. فهرست شامل شاخص‌های منتخب بورس و فرابورس است. نام ناشناخته با `KeyError` رد می‌شود. نام تکراری تنها وقتی پذیرفته می‌شود که همهٔ ردیف‌های آن یک کد معتبر و یکسان داشته باشند. نام مبهم یا کد نامعتبر با `ValueError` رد می‌شود.

هر دو تابع تاریخچه به‌طور پیش‌فرض کد ابزار همهٔ مشاهدات را با کد شاخص انتخاب‌شده تطبیق می‌دهند. کد متناقض، ناموجود یا تأییدناپذیر باعث رد کل پاسخ با `ValueError` می‌شود. پاسخ تاریخچه با فهرست خالی همچنان `KeyError` می‌دهد.

تاریخچهٔ روزانه ستون `IndexValue` و نمایهٔ شمسی دارد. سطوح به ترتیب منبع و با معنای شاخص انتخاب‌شده (قیمت یا بازده کل) بازمی‌گردند. `get_index_last_intraday_data(index)` آخرین روز موجود را، به ترتیب منبع، با `JalaliDate`، `Time`، `IndexValue`، `LowIndexValue`، `HighIndexValue` و `PercentageChange` (واحد درصد) می‌دهد. تاریخچه‌ها انتخاب‌گر تاریخ ندارند و پوشش پیوستهٔ جلسات تضمین نمی‌شود.

`get_index_companies` از همان قاعدهٔ انتخاب نام استفاده می‌کند و دو جدول می‌دهد. با پیش‌فرض `thirty_days_history=False` جدول دوم خالی است. کدهای جدول اجزا شناسهٔ اوراق عضو شاخص هستند. این داده عضویت تاریخی شاخص را بازسازی نمی‌کند.

### Intraday index identity

Existing intraday calls may now raise `ValueError` when TSETMC omits
observation identity. The strict call requires an exact matching code on
every row.

```python
from fima import get_index_last_intraday_data

observations = get_index_last_intraday_data("شاخص کل")
```

Callers who accept the uncertainty can opt in explicitly. The exception
applies only to a valid nonempty intraday response for a single source-reported
session with explicit JSON nulls in both `insCode` and `lVal30` on every row.
Contradictory codes or names, malformed or missing identity keys, and mixed
identities raise in both modes.

```python
from fima import get_index_last_intraday_data

observations = get_index_last_intraday_data("شاخص کل", allow_unverified_identity=True)
retrieval = observations.attrs.get("Retrieval")
if retrieval is not None:
    print(retrieval["IdentityStatus"], retrieval["SourceReportedTradingDate"])
```

Each successful all-null retrieval emits one `RuntimeWarning`. The
`Retrieval` attrs contain `RequestedIndex`, `RequestedInstrumentCode`,
`SourceURL`, `SourceReportedTradingDate` (Gregorian `YYYY-MM-DD`), and
`IdentityStatus` set to `"Unverified"`. The URL records request provenance.
The date comes from the source response and lacks independent verification.
Matching-code results have their usual columns and metadata. pandas
transformations and serialization may discard attrs.

## سایر خروجی‌ها و خطاهای قدیمی

| تابع | ورودی و خروجی مهم | محدودیت |
| --- | --- | --- |
| `get_share_changes()` | تغییر تعداد سهام قدیم/جدید، نماد و تاریخ شمسی | پنجرهٔ اخیر منبع؛ آرشیو کامل اقدامات شرکتی نیست |
| `get_price_adjustments()` | رویداد/قیمت مرجع، `ClosingPrice` و `UnadjustedClosingPrice` | با سری پیوستهٔ تعدیل‌شده تفاوت دارد |
| `get_supervision_lists()` | کد ابزار، نام و یک ردیف به‌ازای هر دلیل | فهرست‌های منتخب منبع، نه تاریخچهٔ جامع وضعیت |
| `get_ticker_historical_shareholders` | نام سهامدار، تعداد سهم، درصد و تاریخ | فقط دارندگان منتشرشده؛ نتیجهٔ دریافت در `attrs["Retrieval"]` |
| `get_ticker_historical_trades_client_type` | خرید/فروش حقیقی و حقوقی؛ حجم، ارزش و تعداد مجزا | نمایهٔ شمسی؛ نتیجهٔ دریافت در `attrs["Retrieval"]` |
| `get_ticker_historical_market_caps` | `ClosingPrice * NumberOfShares` به ریال | تعداد سهام ناموفق خالی می‌ماند؛ با ارزش بازار رسمی IFB یکی نیست |
| `get_ticker_intraday_trades` | توالی معامله، ساعت، حجم، قیمت ریالی و `Canceled` | آخرین جلسهٔ منبع؛ معاملهٔ لغوشده حفظ می‌شود و ستون تاریخ ندارد |

توابع سهامداران، نوع مشتری، ارزش بازار و معاملات درون‌روزی برای نام ناموجود یا مبهم در حالت انتخاب با نام، کد با قالب نامعتبر یا هویت متناقض در دادهٔ منبع `ValueError` می‌دهند. `_max_workers=10` کنترل هم‌زمانی قدیمی سه تابع تاریخچه است. خطاهای اولیهٔ جستجو، قیمت یا مشخصات ابزار و خطاهای ساختار در سایر مسیرها می‌توانند منتشر شوند. ترتیب منبع را پیش از محاسبهٔ بازده مرتب کنید. ستون‌های ارزش و قیمت سهام ریالی‌اند و تعداد، حجم و درصد هرکدام معنی مستقل دارند.

## Historical retrieval diagnostics

`get_ticker_historical_trades_client_type` accepts inclusive, optional Jalali
`start_date` and `end_date` strings in `YYYY-MM-DD` or `YYYY/MM/DD` format.
Each bound is independent. Fima reads the exact instrument's price history once
and sends daily client-type requests only for sessions inside the bounds. A
date absent from the price history generates zero daily requests. The same
per-date diagnostics and provider-reported observation dates apply.

```python
from fima import get_ticker_historical_trades_client_type

client_history = get_ticker_historical_trades_client_type(
    ticker_instrument_code="35425587644337450",
    start_date="1405-07-18",
    end_date="1405-07-25",
)
```

در تاریخچهٔ سهامداران و نوع مشتری، `frame.attrs["Retrieval"]` نتیجهٔ درخواست‌های روزانه را ثبت می‌کند. `RequestedDateCount` تعداد تاریخ‌های درخواستی برگرفته از تاریخچهٔ قیمت موجود است. مجموع `SuccessfulDateCount` و `FailedDateCount` با آن برابر است. تعداد موفق‌ها شامل `EmptyDateCount`، یعنی تعداد پاسخ‌های خالی معتبر، نیز می‌شود. `FailedDates` و `EmptyDates` تاپل‌هایی از تاریخ‌های درخواستی شمسی با قالب `YYYY-MM-DD` و به ترتیب تاریخچهٔ قیمت‌اند.

| `Status` | نتیجهٔ دریافت |
| --- | --- |
| `Success` | همهٔ درخواست‌ها موفق بوده‌اند و دست‌کم یک مشاهده دریافت شده است. |
| `Empty` | همهٔ درخواست‌ها پاسخ خالی معتبر داشته‌اند. |
| `Partial` | دست‌کم یک درخواست موفق (شامل پاسخ خالی معتبر) و یک درخواست ناموفق وجود دارد. |
| `Failed` | همهٔ درخواست‌های روزانه ناموفق بوده‌اند. |
| `NoTradingDates` | تاریخچهٔ قیمت موجود هیچ تاریخ معاملاتی برای درخواست روزانه نداشته است. |

آرایهٔ خالی `shareShareholder: []` پاسخ خالی معتبر سهامداران است. برای نوع مشتری، قرارداد معتبری برای پاسخ خالی روزانه احراز نشده است. رکورد کامل با مقادیر صفر مشاهدهٔ معتبر است. پاسخ‌های فاقد رکورد معتبر مانند `clientType: null` شکست دریافت محسوب می‌شوند.

برای `Partial` و `Failed` هر فراخوانی یک `RuntimeWarning` می‌دهد. جدول نتیجه مشاهدات معتبر را حفظ می‌کند و در نبود ردیف، قالب خالی بدون ستون را برمی‌گرداند. تاریخ ردیف سهامداران از `dEven` و تاریخ ردیف نوع مشتری از `recDate` می‌آید. این تاریخ‌ها ممکن است با تاریخ درخواست متفاوت باشند. هویت نامعتبر یا ناسازگار در رکوردهای منبع همچنان `ValueError` می‌دهد.

```python
from fima import get_ticker_historical_shareholders

history = get_ticker_historical_shareholders(ticker_instrument_code="35425587644337450")
retrieval = history.attrs["Retrieval"]
status = retrieval["Status"]

if status == "Partial":
    print("Inspect omitted request dates before using this partial result:", retrieval["FailedDates"])
    print(history.tail())
elif status == "Failed":
    print("No attempted date succeeded. Retry the history request:", retrieval["FailedDates"])
elif status == "Empty":
    print("Dates with a published empty response:", retrieval["EmptyDates"])
elif status == "NoTradingDates":
    print("The available price history supplied no trading dates.")
else:
    print(history.tail())
```

پیش از محاسبه روی بازهٔ موردنیاز، تاریخ‌های ناموفق را بررسی کنید و مشاهدات غایب را به‌صورت دادهٔ مفقود نگه دارید. این اطلاعات فقط دربارهٔ درخواست‌های انجام‌شده است و کامل‌بودن آرشیو تاریخی را تأیید نمی‌کند. `DataFrame.attrs` به دریافت اولیه مربوط است و ممکن است در برخی تبدیل‌های pandas، سریال‌سازی یا خروجی‌گرفتن حفظ نشود.
