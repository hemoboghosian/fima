# راهنمای سهام و شاخص‌ها

[شروع کار](../README.md) | [امضای توابع TSETMC](api.md#fimatsetmc) | [پایگاه داده بورس تهران](tse.md)

[بررسی مهاجرت دیده‌بان TSETMC و مسیرهای دادهٔ فیما](#market-watch-migration)

TSETMC قیمت و معاملات ابزارها، شاخص‌ها و دادهٔ سهامداران بورس و فرابورس را منتشر می‌کند. مسیر کشف ابزار به سؤال شما بستگی دارد.

| نیاز | تابع یا راهنما |
| --- | --- |
| اعضای فعلی شاخص‌های منتخب | [`get_tickers()`](#کشف-و-انتخاب-ابزار) |
| سهام عادی دارای معامله در بازهٔ تاریخی | [`get_historical_tickers(start_date, end_date)`](#historical-traded-equities) |
| قیمت خام یا تعدیل‌شدهٔ یک ابزار | `get_ticker_historical_data()` و [راهنمای تعدیل قیمت](tsetmc-adjustment.md) |
| شاخص‌ها و اجزای فعلی آن‌ها | [`get_indexes_status()` و توابع شاخص](#شاخص‌ها-و-اجزا) |
| داده‌های مشتری، سهامدار، ارزش بازار و معاملات درون‌روزی | [خروجی‌ها و محدودیت‌ها](#سایر-خروجی‌ها-و-خطاهای-قدیمی) |

برای دریافت قیمت روزانهٔ یک نماد:

```python
from fima import get_ticker_historical_data

history = get_ticker_historical_data(ticker="فملی")
if history is not None:
    print(history.sort_index()[["ClosingPrice", "TradeVolume"]].tail())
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

در چهار تابع بالا، `ticker_instrument_code` آرگومان صرفاً نام‌دار است و باید رشته‌ای غیرخالی از ارقام `0` تا `9` باشد. صفرهای ابتدایی بخشی از کدند. اگر هر دو آرگومان داده شوند، کد تعیین‌کننده است و نام جستجو یا با کد تطبیق داده نمی‌شود. بدون کد، یک نام دقیق و یکتا لازم است.

هویت ابزار و پوشش تاریخی منبع دو موضوع جداگانه‌اند. سه تابع تاریخچه از تاریخ‌های قیمت روزانه استفاده می‌کنند و کد هر ردیف قیمت را می‌سنجند. ردیف‌های نوع مشتری نیز با `insCode` سنجیده می‌شوند. برای سهامداران، `cIsin` اوراق، و برای تعداد سهام تاریخی، `instrumentID` و `cIsin` با مشخصات ابزار در TSETMC تطبیق داده می‌شوند. پاسخ تعداد سهام ممکن است مقدار جایگزین `0` را در `insCode` برگرداند. شناسهٔ اوراق ممکن است بین چند تابلوی همین اوراق مشترک باشد. در معاملات درون‌روزی، کد ردیف در صورت وجود بررسی می‌شود؛ ردیف‌هایی با `insCode` خالی شناسهٔ مستقلی برای تأیید ندارند. انتخاب کد به‌تنهایی دسترسی به جلسهٔ معاملاتی یا تاریخچهٔ کامل را تضمین نمی‌کند.

## Historical traded equities

`get_tickers()` returns current members of selected TSE and IFB indices.
Using those members to reconstruct an earlier market introduces survivorship
bias because the sample omits instruments that traded then and later left the
indices. `get_historical_tickers()` instead uses positive transaction counts
from TSETMC's daily trading archive. A historical **listed** universe would
also include suspended or otherwise non-trading instruments as of a given
date. That requires effective listing and delisting records. The archive
supplies trading observations, so absence on a date cannot establish delisting.

```python
from fima import (
    get_historical_tickers,
    get_ticker_historical_data,
    get_ticker_historical_market_caps,
)

equities = get_historical_tickers("1395-01-01", "1395-12-30")
print(equities.groupby(["Market", "MarketBoard"], dropna=False)["InstrumentCode"].nunique())

code = "62716223221896257"
if equities["InstrumentCode"].eq(code).any():
    prices = get_ticker_historical_data(ticker_instrument_code=code)
    caps = get_ticker_historical_market_caps(ticker_instrument_code=code)
    print(prices.loc["1395-04-26", "ClosingPrice"])
    print(caps.loc["1395-04-26", "MarketCap"])
```

`start_date` and `end_date` are inclusive Jalali dates in `YYYY-MM-DD` or
`YYYY/MM/DD` form. Use the same date twice for one session. Keyword-only
`tse` and `ifb` default to `True` and select the exchange groups below.
Use `tse=False` for IFB only or `ifb=False` for TSE only. Reversed dates or
disabling both exchanges raise `ValueError`.
The eligible identifiers have the full ordinary trading line suffix `0001`.
Rights, funds, bonds, derivatives, housing-finance instruments and separate
block, compensatory or major trade lines are outside that filter.

| Archive `InstrumentID` prefix | `Market` | `MarketBoard` |
| --- | --- | --- |
| `IRO1` | `TSE` | Missing |
| `IRO3` | `IFB` | Missing |
| `IRO5` | `IFB` | `SME Market` |
| `IRO7` | `IFB` | `Base Market` |

These are the verified archive groups. Other trading lines, including
separate negotiated-market identifiers, are outside this scope. The archive
lacks date-effective first/second market, Base sub-board and board-transfer
records. A dated TSETMC instrument history or exchange report can contain
finer classifications, such as IFB Base's legacy and letter-board regimes.
Current board metadata can differ from dated metadata.

| Column | Meaning |
| --- | --- |
| `InstrumentCode` | Exact TSETMC `insCode` as a decimal string, suitable for `ticker_instrument_code`. |
| `InstrumentID` | Exact TSETMC `instrumentID` published with the archive row. The distinct `cIsin` field is available in some per-instrument histories and absent from the daily archive. |
| `Ticker`, `InstrumentName` | Archive labels as published. Their independent effective dates are unavailable. |
| `Market`, `MarketBoard` | Exchange and verified broad board derived from the archive identifier. Finer board values remain missing. |
| `FirstTradeJalaliDate`, `LastTradeJalaliDate` | Earliest and latest trades observed for the returned identity and label combination within the requested interval. Trading between those dates need not be continuous. |

Every column has pandas string dtype, including on an empty result. The
result keeps separate codes for identical tickers and separate rows when the
archive reports a different identifier or label for the same code. Sort order
is by first observed date and code. Use `InstrumentCode.nunique()` for an
instrument count.

Start with the shortest period that answers your question. The function requests
one market-wide archive response per calendar date with bounded concurrency
and finite timeouts. It retries HTTP 502, 503 and 504 once
and checks each selected exchange's official total-index dates for missing
equity sessions. Unresolved request failures, malformed data and detectable
missing sessions abort the call. A valid archive
day without eligible observations can be empty when the index series gives no
session for that exchange. The archive supplies neither daily expected row
counts nor a calendar for markets outside the index coverage. It can therefore
omit instruments or sessions silently upstream, especially before index
coverage. It normally reports `dEven=0` on these rows, so the requested date
is the archive date. Coverage was verified for 1395.

### Year 1395 source comparison

The [daily archive](https://cdn.tsetmc.com/api/ClosingPrice/GetInstrmentsHistoryInDay/20170318)
had 242 sessions with eligible trades from 1395-01-07 through 1395-12-28.
The dates agreed with the [TSE trading report](https://www.tse.ir/tsedb/chart),
the [TSE total index](https://cdn.tsetmc.com/api/Index/GetIndexB2History/32097828799138957),
the [IFB total index](https://cdn.tsetmc.com/api/Index/GetIndexB2History/43685683301327984)
and the [IFB market-value archive](https://ifb.ir/DataReporter/GroupByMarket.aspx).
The [IFB annual trading report](https://ifb.ir/GetFiles/GetPeriodicalFile.aspx?id=14146&type=Excel&EnData=False)
publishes exchange market sections, including Base and SME, and names the
housing-finance lines separately.

| Archive group | Traded InsCodes | Absent from current `get_tickers()` |
| --- | ---: | ---: |
| TSE | 326 | 29 |
| IFB `IRO3` | 92 | 20 |
| IFB Base Market | 151 | 151 |
| IFB SME Market | 2 | 2 |
| **Total** | **571** | **202** |

The current comparison used 657 unique codes when checked on 2026-12-07.
Matching only the final digit `1` also admits 35 `IRO3MSZ9…` housing-finance
lines. That reproduces the reported 606 codes and 237 omissions.

Price and capitalization checks used omitted TSE, IFB and Base Market
codes. For example, `62716223221896257` traded on 1395-04-26 at an official
close of 500 rials with 1,325,000,000 outstanding shares, for 662,500,000,000
rials in capitalization. The existing caps reader uses the unadjusted official
closing price and historical outstanding shares and keeps missing amounts
missing. A sum over the instruments trading on a date can omit listed
companies that had no trades that day.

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
| `get_ticker_historical_market_caps` | قیمت پایانی رسمی تعدیل‌نشده ضرب در تعداد سهام همان جلسه، به ریال | تاریخ میلادی جلسه در درخواست به TSETMC ارسال می‌شود. اگر پاسخ شامل `dEven` باشد، باید با تاریخ درخواست برابر باشد. اگر تعداد سهام برای جلسه تأیید نشود، `NumberOfShares` و `MarketCap` خالی می‌مانند. |
| `get_ticker_intraday_trades` | توالی معامله، ساعت، حجم، قیمت ریالی و `Canceled` | آخرین جلسهٔ منبع؛ معاملهٔ لغوشده حفظ می‌شود و ستون تاریخ ندارد |

توابع سهامداران، نوع مشتری، ارزش بازار و معاملات درون‌روزی برای نام ناموجود یا مبهم در حالت انتخاب با نام، کد با قالب نامعتبر یا هویت متناقض در دادهٔ منبع `ValueError` می‌دهند. `_max_workers=10` کنترل هم‌زمانی قدیمی سه تابع تاریخچه است. خطاهای اولیهٔ جستجو، قیمت یا مشخصات ابزار و خطاهای ساختار در سایر مسیرها می‌توانند منتشر شوند. ترتیب منبع را پیش از محاسبهٔ بازده مرتب کنید. ستون‌های ارزش و قیمت سهام ریالی‌اند و تعداد، حجم و درصد هرکدام معنی مستقل دارند.

## Market-watch migration

On 2027-01-01, the new TSETMC website was the announced destination for users.
The initial retirement date for the legacy website was 30 Azar 1405. TSETMC
later extended access through 30 Dey 1405 (2027-01-20) and announced updates
to the new watch, filters and settings. The extension concerns the website.
The announcement gives no availability commitment for individual export or
data URLs. [Initial announcement](https://www.tasnimnews.ir/fa/news/1405/08/18/3743860)
· [Extension announcement](https://sena.ir/news/97729)
· [SENA's published copy](https://t.me/sena_news/63035)

The [new watch](https://www.tsetmc.com/MarketWatch), [legacy watch](https://old.tsetmc.com/Loader.aspx?ParTree=15131F),
legacy `tsev2/data/MarketWatchInit.aspx` and `MarketWatchPlus.aspx`, and
legacy `tsev2/excel/MarketWatchPlus.aspx?d=0` on `old.tsetmc.com` returned
HTTP 403 HTML without redirects from the audit connection. The historical
Excel refresh link on `members.tsetmc.com` timed out. These results establish
reachability from the audit connection only. Historical references describe
a delimited initial snapshot and incremental feed, a direct XLSX URL used
for Excel refresh, and an export with level-one bid and ask fields. The
current browser export formats, any replacement Excel refresh URL and the
visibility of the four reported columns remain unverified.
[Legacy data paths](https://github.com/m-ahmadi/exref/blob/master/tse/urls.txt)
· [Historical Excel usage](https://forum.exceliran.com/node/333972)
· [Historical export field inventory](https://github.com/BabakEslami/tse-market-data/blob/main/ENDPOINTS.md)

### Public JSON and financial fields

The public website data host `cdn.tsetmc.com` returned HTTP 200 JSON for
`/api/ClosingPrice/GetMarketWatch` with `market=0`, an empty
`industrialGroup`, indexed `paperTypes[0]` through `paperTypes[8]` set to
1 through 9, `showTraded=false`, `withBestLimits=true`, `hEven=0` and
`RefID=0`. TSETMC labels those selectors as shares, IFB Base Market,
housing facilities, rights, debt, options, futures, investment funds and
commodity exchange. The snapshot contained 4,352 distinct `insCode` values
spanning six market-flow codes and 28 instrument-type codes. Of those
rows, 2,527 reported a positive transaction count. All rows had between
one and five book levels and 3,976 carried five. A book row can carry zero
depth. An earlier legacy workbook observation included equities, funds,
options and debt. A simultaneous legacy sample was unavailable, so the
audit could not measure instrument-by-instrument or export parity.
[Official paper-type reference](https://cdn.tsetmc.com/api/StaticData/GetStaticData)
· [Query and schema reference](https://github.com/5j9/tsetmc/blob/main/tsetmc/market_watch.py)

The JSON carries instrument identity (`insCode`, `insID`, symbol and name),
classification (`flow`, `yVal`, `csv`), reference price, first and last trade
prices, official closing price, session high and low, allowed price bands,
and session transaction count, traded quantity and traded value in rials.
The three activity totals appear as `ztt`, `qtj` and `qtc`, respectively.
The snapshot also carries fields such as base volume, shares outstanding,
EPS and P/E. Legacy responses and workbooks have different schemas. The
historical workbook field inventory has names and symbols with no
`insCode`, and one level of bid and ask data.

The four reported columns belong to the best bid and ask in the legacy
workbook. Quantity is measured in the instrument's order units, such as
shares or contracts. Counts are outstanding displayed orders at that
price level. Completed trade quantities, transaction counts and client
counts describe executed activity.

| Legacy column | Meaning at level 1 | Bulk watch `blDs` (`n=1`) | `/api/BestLimits/{insCode}` (`number=1`) |
| --- | --- | --- | --- |
| تعداد خرید | Number of bid orders at the highest displayed bid price | `zmd` | `zOrdMeDem` |
| حجم خرید | Total outstanding units at that bid price | `qmd` | `qTitMeDem` |
| حجم فروش | Total outstanding units at the lowest displayed ask price | `qmo` | `qTitMeOf` |
| تعداد فروش | Number of ask orders at that ask price | `zmo` | `zOrdMeOf` |

All four fields and both prices matched across the two public JSON routes
for instrument `35425587644337450`. The per-instrument response had five
levels and no date or clock field. In the bulk watch, `hEven` varied by
instrument and every `dEven` was zero. The separate instrument quote
(`ClosingPrice/GetClosingPriceInfo`) reported `dEven=20261230` and
`hEven=182340` for the sample. An HTTP receipt time dates the response.
A source quote time applies to its own record. A single snapshot provides
no estimate of update latency during trading.
[TSETMC's order-book field definitions](https://api.tsetmc.com/docs/BestLimitAllIns.html)

Client-type counts and quantities come from separate endpoints. Public
`ClientType/GetClientType/{insCode}/1/0` returned the individual and legal
client breakdown for the sample. One `ClientType/GetClientTypeAll` reply
provided 2,525 rows and a later request returned HTTP 502. The dated
`ClientType/GetClientTypeHistory/{insCode}/{date}` returned client counts,
volumes and values for two sampled trading dates. The legacy watch also
had a separate `ClientTypeAll.aspx` feed. The public bulk client-type rows
carry instrument codes and omit a session date, so joining by code alone
cannot establish matching sessions or full coverage.
[Legacy client-type feed](https://github.com/5j9/tsetmc/blob/main/tsetmc/market_watch.py)
· [TSETMC's client-type field definitions](https://api.tsetmc.com/docs/ClientTypeAll.html)

### Fima impact

| Fima functions | Active data source and audit result |
| --- | --- |
| `download_market_watch`, `download_chain_contracts`, `download_all_underlying_assets` | `Instrument/GetInstrumentOptionMarketWatch/{0,1,2}` supplies the dedicated options board. Live tests passed for All, TSE, IFB and the sampled option chain. The options API exposes best bid/ask prices and volumes. Its transaction count is an executed trade count. |
| `calculate_contract_metrics`, `calculate_expiration_payoff` | Work with caller-supplied data or parameters. Contract metrics can consume an options watch supplied by the caller. |
| `ticker_info`, `download_historical_data`, `get_implied_volatility`, `get_greeks`, `black_scholes_merton` | Use instrument search, instrument and quote details or daily prices when fetching input data. The model helpers can take supplied data. |
| `get_tickers`, `get_index_companies` | Selected index constituents via `GetIndexCompany`. Optional ticker details use a separate Codal publisher lookup. A live `get_tickers()` call returned 658 constituents across TSE and IFB. |
| `get_ticker_historical_data`, `get_historical_tickers`, `adjust_historical_prices`, `get_ticker_historical_market_caps`, `get_ticker_historical_shareholders` | Daily prices, historical market and index sessions, dated share counts and dated shareholder records. Adjustment works on supplied price data. |
| `get_ticker_historical_trades_client_type` | Daily prices select sessions and `GetClientTypeHistory` provides executed client-type aggregates. Two dated Fima calls succeeded, one after an initial failed request for that date. |
| `get_ticker_intraday_trades` | `GetInstrumentSearch` resolves names when needed and `Trade/GetTrade` supplies individual executions. Two initial live cases failed with a JSON decode error and a read timeout. On follow-up, فملی returned 77,418 trade rows and شستا returned HTTP 502 HTML. |
| `get_indexes_status`, `get_index_historical_data`, `get_index_last_intraday_data` | Dedicated TSETMC index APIs. The live index-status check passed. |
| `get_share_changes`, `get_price_adjustments`, `get_supervision_lists` | Dedicated share-change, adjustment and supervision APIs. |
| `get_tsetmc_funds`, `get_tsetmc_fund_details`, `get_tsetmc_fund_types` | Dedicated fund-group and fund-detail routes, plus a local selector table. A fixed-income fund-group call passed. |

Fima has no active calls to the legacy general watch or its workbook
export. The legacy URL in the instrument lookup is commented out. The
related market-map helper has no active caller. The separate feeds above
provide no evidence of a migration-related Fima regression, and the
general watch's observed data do not justify replacing those feeds. The
legacy site's announced retirement makes its exports unsuitable as a new
dependency even if individual URLs continue to work.

TSETMC also documents a separate REST service at `api.tsetmc.com`, with
order-book and client-type data. Its data endpoints require issued
credentials and a bearer token. Public access to website data carries no
established redistribution permission. The audit records schemas and
aggregate observations without bundling provider data.
[TSETMC REST authentication documentation](https://api.tsetmc.com/docs/Authentication.html)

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
