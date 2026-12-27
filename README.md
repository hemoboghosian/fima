# fima

fima کتابخانه‌ای برای دریافت داده‌های بازارهای مالی ایران و مجموعه‌ای از داده‌های اقتصادی و مالی جهان در پایتون است. تحلیلگران، پژوهشگران، دانشجویان و توسعه‌دهندگان می‌توانند با آن داده‌هایی مانند تاریخچهٔ سهام، گزارش‌های کدال و سری‌های اقتصادی را برای تحلیل در pandas دریافت کنند.

## نصب و ارتقا

به Python 3.10 یا جدیدتر نیاز دارید.

```shell
python -m pip install fima
```

برای ارتقای نصب موجود:

```shell
python -m pip install --upgrade fima
```

## شروع سریع

### قیمت روزانهٔ یک سهم

```python
from fima import get_ticker_historical_data

history = get_ticker_historical_data(ticker="فملی")
if history is not None:
    print(history.sort_index()[["ClosingPrice", "TradeVolume"]].tail())
```

`ClosingPrice` قیمت پایانی خام به ریال و `TradeVolume` حجم معاملات است. نمایهٔ `JalaliDate` تاریخ شمسی با قالب `YYYY-MM-DD` است. برای رفع ابهام نام و دریافت قیمت تعدیل‌شده، [راهنمای TSETMC](https://github.com/hemoboghosian/fima/blob/master/docs/tsetmc.md) را ببینید.

- برای کشف نمادهای عضو شاخص‌های منتخب فعلی، از `get_tickers()` استفاده کنید.
- برای ساخت نمونهٔ تاریخی، `get_historical_tickers("1395-01-01", "1395-12-30")` سهام عادی دارای معامله در بازه را پیدا می‌کند. برای دریافت تاریخچهٔ قیمت یا ارزش بازار هر ابزار، `InstrumentCode` را به‌عنوان `ticker_instrument_code` بفرستید. ساخت فهرست کامل سهام پذیرفته‌شده به سوابق پذیرش هم نیاز دارد. [نمونه و حدود پوشش](https://github.com/hemoboghosian/fima/blob/master/docs/tsetmc.md#historical-traded-equities)
- برای آمار روزانهٔ بورس تهران، مانند ارزش و حجم معاملات کل بازار، ماژول را با `from fima import TSE` وارد کنید و برای نمونه `TSE.get_market_trading("1405-09-01", "1405-09-11")` را فراخوانی کنید. [مثال و انتخاب گزارش](https://github.com/hemoboghosian/fima/blob/master/docs/tse.md)

### تاریخچهٔ نقدینگی، پول و شبه‌پول

```python
from fima import CBI

df = CBI.get_cbi_monetary_aggregates()
```

فیما ۸۲ مشاهدهٔ تأییدشده از آمار بانک مرکزی ایران، از اسفند ۱۳۷۵ (`1375-12`)
تا شهریور ۱۴۰۵ (`1405-06`)، را بدون اینترنت یا فایل جداگانه برمی‌گرداند.
مقادیر به هزار میلیارد ریال‌اند. پوشش ماهانهٔ سال‌های قدیمی پراکنده است.
منابع و دوره‌های مفقود در `df.attrs` ثبت شده‌اند. مشاهده‌های جدید فقط با
به‌روزرسانی بسته اضافه می‌شوند. [راهنمای بانک مرکزی و منابع داده](https://github.com/hemoboghosian/fima/blob/master/docs/cbi.md)

## منابع و راهنماها

| منبع | داده‌ها |
| --- | --- |
| [TSETMC](https://github.com/hemoboghosian/fima/blob/master/docs/tsetmc.md) | کشف سهام، قیمت و ارزش بازار تاریخی، شاخص‌ها، معاملات و سهامداران |
| [پایگاه داده بورس تهران (TSE)](https://github.com/hemoboghosian/fima/blob/master/docs/tse.md) | آمار روزانهٔ بازار، جریان نقدینگی، اندازهٔ بازار، شاخص‌ها و تفکیک صنعت، نماد و منطقه |
| [فیپیران و وب‌سایت صندوق‌ها](https://github.com/hemoboghosian/fima/blob/master/docs/funds.md) · [صندوق‌های TSETMC](https://github.com/hemoboghosian/fima/blob/master/docs/tsetmc-funds.md) | فهرست صندوق‌ها، تاریخچهٔ NAV و ترکیب دارایی، و اطلاعات مستقل صندوق‌های TSETMC |
| [TGJU](https://github.com/hemoboghosian/fima/blob/master/docs/tgju.md) | کشف نماد، آخرین قیمت و تاریخچهٔ طلا، ارز و بازارهای جهانی |
| [اختیار معامله](https://github.com/hemoboghosian/fima/blob/master/docs/options.md) | زنجیره، تاریخچه، مقایسهٔ قراردادها، سناریوی سررسید و قیمت‌گذاری |
| [فرابورس ایران (IFB)](https://github.com/hemoboghosian/fima/blob/master/docs/ifb.md) | اوراق بدهی، بازده، شاخص‌ها، تأمین مالی و ارزش بازار |
| [بورس کالای ایران (IME)](https://github.com/hemoboghosian/fima/blob/master/docs/ime.md) | گزارش معاملات فیزیکی، صادراتی، آتی، اختیار، گواهی سپرده و سلف |
| [بانک مرکزی ایران (CBI)](https://github.com/hemoboghosian/fima/blob/master/docs/cbi.md) | نرخ سیاستی، تورم و نرخ ارز آنلاین، و آرشیو آفلاین کل‌های پولی و [حراج‌های عملیات بازار باز](https://github.com/hemoboghosian/fima/blob/master/docs/cbi.md#open-market-operations) |
| [کدال](https://github.com/hemoboghosian/fima/blob/master/docs/codal.md) | جست‌وجو، دریافت و خواندن فایل ذخیره‌شدهٔ گزارش‌ها و صورت‌های مالی |
| [KILID](https://github.com/hemoboghosian/fima/blob/master/docs/kilid.md) | میانهٔ قیمت پیشنهادی آگهی آپارتمان و مقایسهٔ مناطق |
| [داموداران](https://github.com/hemoboghosian/fima/blob/master/docs/damodaran.md) | صرف ریسک کشور، بتای صنعت و هزینهٔ سرمایه در نسخه‌های تأییدشده |
| [بانک جهانی](https://github.com/hemoboghosian/fima/blob/master/docs/world-bank.md) | کشف شاخص‌ها و سری‌های سالانهٔ شاخص‌های توسعهٔ جهانی (WDI) |
| [IMF](https://github.com/hemoboghosian/fima/blob/master/docs/imf.md) | سری‌های سالانهٔ منتخب WEO، شامل برآورد و پیش‌بینی |
| [OECD](https://github.com/hemoboghosian/fima/blob/master/docs/oecd.md) | هفت سری ماهانهٔ منتخب آمریکا و کانادا برای CPI، تورم و بازده اوراق خزانه |
| [رمزارز](https://github.com/hemoboghosian/fima/blob/master/docs/crypto.md) | قیمت، تاریخچهٔ روزانهٔ دلاری و آمار بازار برای استفادهٔ شخصی و غیرتجاری. Powered by [CoinPaprika](https://coinpaprika.com) |
| [نهادهای مالی](https://github.com/hemoboghosian/fima/blob/master/docs/markets.md#financial-institution-directory) | فهرست منتشرشدهٔ نهادهای مالی و اطلاعات ثبتی و تماس |

## چند مثال دیگر

### تاریخچهٔ نرخ دلار از TGJU

```python
from fima import get_tgju_history, get_tgju_instruments

matches = get_tgju_instruments("ارز", search="دلار")
selected = matches.loc[matches["InstrumentName"].eq("دلار")]
if len(selected) == 1:
    symbol = selected.iloc[0]["Symbol"]
    usd = get_tgju_history(symbol, "ارز", start_date="2026-10-01", end_date="2026-10-15")
    print(usd[["GregorianDate", "ClosingPrice"]].tail())
```

واحد قیمت و منشأ سری در `usd.attrs` ثبت می‌شود. [راهنمای کشف نماد و تاریخچه](https://github.com/hemoboghosian/fima/blob/master/docs/tgju.md)

### NAV یک صندوق

```python
from fima import get_all_funds, get_daily_navs

funds = get_all_funds()
selected = funds.loc[funds["FundName"].eq("ثروت آفرین تمدن")]
if len(selected) == 1:
    navs = get_daily_navs(selected.iloc[0]["FundName"])
    print(navs.tail())
```

تاریخچه به پوشش وب‌سایت صندوق بستگی دارد. [راهنمای صندوق‌ها](https://github.com/hemoboghosian/fima/blob/master/docs/funds.md)

### رشد واقعی اقتصاد دو کشور از IMF

```python
from fima import get_imf_countries, get_imf_series

print(get_imf_countries()[["Country", "CountryName"]].head())
growth = get_imf_series("NGDP_RPCH", ["IRN", "USA"], 2020, 2027)
print(growth[["Country", "Period", "Value", "Unit"]])
```

نسخهٔ داده و پوشش را در `growth.attrs` بررسی کنید. [راهنمای WEO و محدودیت برآوردها](https://github.com/hemoboghosian/fima/blob/master/docs/imf.md)

### مبلغ مظنهٔ فروش یک قرارداد اختیار

```python
from fima import calculate_contract_metrics, download_market_watch

watch = download_market_watch(stack="Vertical")
print(watch[["UnderlyingTicker", "Ticker", "InstrumentCode", "EndJalaliDate", "StrikePrice"]])
code = input("کد ابزار قرارداد را از جدول وارد کنید: ").strip()
selected = watch.loc[watch["InstrumentCode"].eq(code)]
if len(selected) == 1:
    comparison = calculate_contract_metrics(selected, price="Ask")
    print(comparison[["Ticker", "QuoteStatus", "PremiumPerContract"]])
```

`PremiumPerContract` مبلغ ریالی یک قرارداد بر پایهٔ مظنهٔ انتخابی است. [راهنمای مقایسه و سناریوی سررسید](https://github.com/hemoboghosian/fima/blob/master/docs/options.md#contract-comparison)

## استفاده از داده‌ها و مشارکت

واحد، تقویم و پوشش را در راهنمای هر منبع بررسی کنید. ریال و تومان را جدا نگه دارید و مشاهدهٔ مفقود را صفر در نظر نگیرید. شرایط استفادهٔ هر ارائه‌دهنده برای داده‌هایش اعمال می‌شود. [قرارداد داده‌ها](https://github.com/hemoboghosian/fima/blob/master/docs/data-conventions.md) · [مرجع توابع عمومی](https://github.com/hemoboghosian/fima/blob/master/docs/api.md) · [راهنمای مهاجرت](https://github.com/hemoboghosian/fima/blob/master/docs/data-migration.md) · [تاریخچهٔ تغییرات](https://github.com/hemoboghosian/fima/blob/master/CHANGELOG.md)

برای گزارش مشکل، نسخهٔ fima، نام تابع، نمونهٔ کوتاه و متن خطا را بنویسید. [ثبت مشکل](https://github.com/hemoboghosian/fima/issues) · [راهنمای توسعه و آزمون](https://github.com/hemoboghosian/fima/blob/master/docs/development.md)

[مجوز MIT](https://github.com/hemoboghosian/fima/blob/master/LICENSE) · [صفحهٔ PyPI](https://pypi.org/project/fima/)
