# راهنمای سهام و شاخص‌ها

[User guide](../README.md)

برای دریافت فهرست نمادهای بورس و فرابورس یا تاریخچهٔ روزانه، از توابع زیر استفاده کنید:

```python
from fima.TSETMC import get_ticker_historical_data, get_tickers

tickers = get_tickers(tse=True, ifb=True, details=False)
history = get_ticker_historical_data(ticker="فملی")
print(history[["ClosingPrice", "TradeVolume"]].head())
```

برای انتخاب بازارها، هر دو آرگومان `tse` و `ifb` را مشخص کنید. گزینهٔ `details=True` جزئیات بیشتری به فهرست نمادها اضافه می‌کند.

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

`details=False` ستون `Ticker` را نگه می‌دارد؛ `details=True` آن را به نمایه می‌برد و برای هر نماد اطلاعات کدال می‌گیرد. نبودن اطلاعات تکمیلی پیام چاپ می‌کند و مقدار را خالی می‌گذارد. هر دو پرچم بازار `False` نیز پیام و جدول خالی می‌دهد.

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

نام دقیق شاخص از نمایه می‌آید، نه ستون `InstrumentCode`. تاریخچه فقط `IndexValue` و نمایهٔ شمسی دارد؛ معنی شاخص قیمت/کل تابع انتخاب شماست. `get_index_last_intraday_data(index)` آخرین روز موجود را با تاریخ و ساعت می‌دهد، بدون انتخاب روز تاریخی. `get_index_companies` همیشه دو جدول می‌دهد؛ با پیش‌فرض `thirty_days_history=False` جدول دوم خالی است. این داده عضویت تاریخی شاخص را بازسازی نمی‌کند.

## سایر خروجی‌ها و خطاهای قدیمی

| تابع | ورودی و خروجی مهم | محدودیت |
| --- | --- | --- |
| `get_share_changes()` | تغییر تعداد سهام قدیم/جدید، نماد و تاریخ شمسی | پنجرهٔ اخیر منبع؛ آرشیو کامل اقدامات شرکتی نیست |
| `get_price_adjustments()` | رویداد/قیمت مرجع، `ClosingPrice` و `UnadjustedClosingPrice` | با سری پیوستهٔ تعدیل‌شده تفاوت دارد |
| `get_supervision_lists()` | کد ابزار، نام و یک ردیف به‌ازای هر دلیل | فهرست‌های منتخب منبع، نه تاریخچهٔ جامع وضعیت |
| `get_ticker_historical_shareholders` | نام سهامدار، تعداد سهم، درصد و تاریخ | فقط دارندگان منتشرشده؛ درخواست‌های ناموفق روزانه حذف می‌شوند |
| `get_ticker_historical_trades_client_type` | خرید/فروش حقیقی و حقوقی؛ حجم، ارزش و تعداد مجزا | تاریخ‌های ناموفق حذف می‌شوند؛ نمایهٔ شمسی |
| `get_ticker_historical_market_caps` | `ClosingPrice * NumberOfShares` به ریال | تعداد سهام ناموفق خالی می‌ماند؛ با ارزش بازار رسمی IFB یکی نیست |
| `get_ticker_intraday_trades` | توالی معامله، ساعت، حجم، قیمت ریالی و `Canceled` | آخرین جلسهٔ منبع؛ معاملهٔ لغوشده حفظ می‌شود و ستون تاریخ ندارد |

توابع سهامداران، نوع مشتری، ارزش بازار و معاملات درون‌روزی برای نام ناموجود یا مبهم در حالت انتخاب با نام، کد با قالب نامعتبر یا هویت متناقض در دادهٔ منبع `ValueError` می‌دهند. توابع سهامداران/نوع مشتری در صورت شکست همهٔ روزها هم می‌توانند جدول خالی بدهند. `_max_workers=10` کنترل هم‌زمانی قدیمی سه تابع تاریخچه است. خطاهای اولیهٔ جستجو، قیمت یا مشخصات ابزار و خطاهای ساختار در سایر مسیرها می‌توانند منتشر شوند. ترتیب منبع را پیش از محاسبهٔ بازده مرتب کنید؛ روز مفقود با صفر یا روز بدون معامله یکسان نیست. ستون‌های ارزش و قیمت سهام ریالی‌اند و تعداد، حجم و درصد هرکدام معنی مستقل دارند.
