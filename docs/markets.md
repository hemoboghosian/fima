# مثال‌های بازارهای دیگر

[User guide](../README.md) | [Public API reference](api.md)

این مثال‌ها از توابع عمومی ماژول‌ها استفاده می‌کنند. داده‌های آنلاین به دسترسی ارائه‌دهنده وابسته‌اند؛ برای مشاهدهٔ خروجی‌های بزرگ از چند ردیف نخست استفاده کنید.

### IMF WEO (0.16.0)

```python
from fima import get_imf_indicators, get_imf_series

print(get_imf_indicators(search="current account"))
growth = get_imf_series("NGDP_RPCH", ["IRN", "USA"], 2020, 2027)
print(growth.pivot(index="Period", columns="Country", values="Value"))
print(growth.attrs["IndicatorMetadata"])
print(growth.attrs["Coverage"])
```

سری‌های سالانهٔ منتخب WEO شامل برآورد و پیش‌بینی هم می‌شوند؛ مرز کشوربه‌کشور
دادهٔ قطعی و پیش‌بینی مشخص نشده است. واحدهای اصلی و شناسه‌های منبع حفظ می‌شوند.
این قابلیت از نسخهٔ ۰٫۱۶٫۰ در دسترس است؛ [پوشش، محدودیت فیلترها و شرایط IMF](imf.md).

### مسکن KILID (0.15.0)

```python
from fima import get_kilid_areas, get_kilid_house_price_history, get_kilid_area_comparison

neighborhoods = get_kilid_areas("tehran-region5")
usd = get_kilid_house_price_history("tehran-region5", period="3y", denomination="usd")
comparison = get_kilid_area_comparison("tehran-region5")
print(usd[["JalaliMonth", "MedianListingPricePerSquareMeter", "Unit"]].tail())
print(comparison[["Area", "AreaName", "PublishedPricePerSquareMeterToman", "DataBasis"]])
```

این سری میانهٔ قیمت پیشنهادی آگهی‌های آپارتمان است، نه قیمت معاملهٔ قطعی.
تعداد ردیف‌ها لزوماً برابر با ماه‌های درخواستی نیست؛ دلار و طلای ۱۸ عیار
مقادیر منتشرشدهٔ منبع هستند و ماه پایانی آن‌ها ممکن است با تومان متفاوت باشد.
قواعد جغرافیایی، داده‌های مدل‌شده، واحدها و مجوز استفاده را در
[راهنمای KILID](kilid.md) ببینید. این قابلیت از نسخهٔ ۰٫۱۵٫۰ اضافه شده است.

### اختیار معامله

نام ستون‌ها، تفاوت نسخه‌های قدیمی و شیوهٔ تشخیص خطای منبع در [راهنمای اختیار معامله](options.md) آمده است. تغییر نام ستون‌های اختیار در نسخهٔ ۰٫۹٫۰ انجام شده و مختص ۰٫۱۳٫۰ نیست؛ [راهنمای مهاجرت](data-migration.md#legacy-options-api) را ببینید.

برای دریافت زنجیرهٔ فعلی قراردادهای یک دارایی پایه:

```python
from fima import download_chain_contracts

chain = download_chain_contracts(underlying_ticker="اهرم")
print(chain.head())
```

در مثال‌های بعدی، نام قرارداد و بازهٔ تاریخی نمونه‌اند. برای قراردادهای فعلی، نام نماد را از زنجیرهٔ روز انتخاب کنید؛ ممکن است قرارداد نمونه منقضی شده باشد.

```python
from fima.Options import download_chain_contracts, ticker_info

option_info = ticker_info(ticker="ضهرم4018")
chain = download_chain_contracts(
    underlying_ticker="اهرم",
    j_date=True,
    bsm=False,
    greeks=False,
    implied_volatility=False,
)
```

دریافت سابقه نماد اختیار و دارایی پایه:

```python
from fima.Options import download_historical_data

option_history, underlying_history = download_historical_data(
    ticker="ضهرم4018",
    start_date="1404-01-01",
    end_date="1404-01-31",
)
```

محاسبات مستقل بلک–شولز–مرتون و Greeks:

```python
from fima.Options import (
    calculate_black_scholes_merton,
    calculate_delta,
    calculate_gamma,
    calculate_rho,
    calculate_theta,
    calculate_vega,
)

price = calculate_black_scholes_merton(
    s=550,
    k=28000,
    t=71 / 365,
    sigma=0.9588,
    r_f=0.3372,
    option_type="Call",
)
```

### فرابورس ایران

برای ارزش بازار به تفکیک صنعت، بازار و نماد و تاریخچهٔ رسمی ارزش بازار،
[راهنمای IFB](ifb.md) را ببینید. دادهٔ لحظه‌ای، تاریخچه و طبقه‌بندی بازارها
جدا هستند؛ واحد مبالغ ریال است و مقادیر گمشده بازسازی نمی‌شوند.

```python
from fima.IFB import get_all_bonds_without_coupons, get_risk_free_rate

risk_free_rate = get_risk_free_rate()
bonds = get_all_bonds_without_coupons(deprecated=False)
```

برای تاریخچهٔ YTM یک ورقه و رفتار داده‌های متناقض،
[راهنمای تاریخچهٔ بازده](ifb.md#historical-bond-ytm) را ببینید:

```python
from fima import get_ifb_bond_yield_history

history = get_ifb_bond_yield_history("1405-07-01", "1405-08-17", ticker="اخزا204")
```

برای یافتن گزارش‌های آماری رسمی فرابورس و پیوند فایل‌های آن‌ها، تاریخ پایان
دوره را مشخص کنید؛ تاریخ بارگذاری جداگانه در خروجی حفظ می‌شود:

```python
from fima import get_ifb_periodical_reports

reports = get_ifb_periodical_reports("1405-07-01", "1405-08-17", reporting_period="monthly")
print(reports[["ReportID", "PeriodEndJalaliDate", "UploadJalaliDate", "ExcelURL", "PDFURL"]])
```

این تابع فهرست گزارش‌ها را برمی‌گرداند و محتوای فایل‌ها را به سری مالی تبدیل
نمی‌کند. [فیلترها و تضمین تکمیل دریافت](ifb.md#periodical-statistical-report-catalog)
را پیش از انتخاب بازه‌های بزرگ ببینید.

برای نقشهٔ بازار، معیار حجم، ارزش معاملات، تعداد معاملات یا ارزش بازار را
انتخاب کنید. خروجی کل پاسخ همان معیار است؛ پوشش معیارها می‌تواند متفاوت باشد
و تاریخ یا زمان مشاهدهٔ رسمی در این منبع ارائه نمی‌شود:

```python
from fima import get_ifb_market_map

snapshot = get_ifb_market_map("trade_volume", market="ETF")
print(snapshot[["InstrumentID", "Ticker", "MetricValue", "ClosingPrice"]])
```

مبالغ ریالی معیارهای ارزش با `Decimal` و دقت عدد ارسالی منبع حفظ می‌شوند.
[واحدها، طرح خروجی و محدودیت پوشش](ifb.md#metric-selected-market-map-snapshot)
را ببینید.

### بورس کالای ایران

```python
from fima.IME import get_all_ime_physical_trades

physical_trades = get_all_ime_physical_trades(
    start_date="1403-01-01",
    end_date="1403-12-29",
)
```

### نهادهای مالی

```python
from fima.TSEInstitutions import get_all_institutions

institutions = get_all_institutions()
```

### بانک مرکزی ایران

```python
from fima import get_cbi_policy_rates, get_cbi_inflation_rates, get_cbi_exchange_rates, get_cbi_ets_rates

rates = get_cbi_policy_rates()
print(rates.tail())
inflation = get_cbi_inflation_rates()
usd = get_cbi_exchange_rates("USD")
ets = get_cbi_ets_rates("USD", transaction_type="all")
```

سال‌های نرخ سیاستی و تورم به‌صورت خودکار دریافت می‌شوند. توابع ارز و ETS به‌طور
پیش‌فرض آخرین گزارش را می‌دهند؛ برای تاریخچه، هر دو تاریخ ابتدا و انتها را وارد
کنید. معنی ستون‌ها، واحدها و محدودیت دسترسی منبع در [راهنمای CBI](cbi.md) آمده است.

Public table schemas and analytical model units follow [data conventions](data-conventions.md); see the [migration guide](data-migration.md) before upgrading older code.


The IFB tables expose YTM/SimpleReturn/CouponPercent in percentage points;
get_risk_free_rate() retains a decimal annual rate for model inputs. IFB index
histories share IndexValue/GregorianDate/JalaliDate, while each function still
selects its own index. Event dates explicitly name the Jalali calendar. The
get_ticker_info Section/Label/Value table intentionally keeps heterogeneous
provider display values as text; payment amounts remain numeric.

IME physical fields are mapped by source key: Quantity is TradeVolume, TotalPrice
is TradeValue, Price is the provider's weighted ClosingPrice. Other IME prices,
trade quantities, counts, date calendars and identifiers follow the shared
conventions. CreateDateTime preserves the supplied timestamp, including time.
Provider currency/quantity units remain unchanged; the physical report can display
trade value in thousand rial and quantity/price bases can differ. Never assume
that TradeValue equals price*quantity in unconverted unit systems. Export currency
and unit metadata are retained. A successful empty gold/silver CDC response is an
empty typed table, not a KeyError; empty data is not evidence that historical
coverage or configured provider filters were independently verified.

IME option history validates every reported page/window and supports exact local
`contract_code` selection. Incomplete responses raise; currently active contracts
are a source filter, not a historical active universe. See the [IME guide](ime.md)
and [provider/overlap audit](ime-audit.md).

The existing CD/salaf history functions also reject incomplete reports and add
mutually exclusive exact `ticker`/`instrument_code` selection after validation.
Financial row `ID` is not unique; `Code` plus trading date identifies observations.
Prices/values stay in rials and quantities retain each instrument's units.
These APIs do not establish the separate CDC consumer's continuous-certificate
coverage; copper salaf is not copper certificate history.

## Financial-institution directory

`get_all_institutions()` takes no arguments and returns InstitutionName,
classifications, contact/status metadata and string identifiers where supplied.
NationalID, SEORegisterNo and CEOMobileNo preserve leading zeros; source Status
does not independently certify licensing today. One request asks for 10,000 rows,
without verified pagination/total completeness. Network/HTTP errors propagate;
empty or changed schemas can raise KeyError. See the function's help for the
current contract; no geographic/type filter is exposed publicly.

Importing fima and retrieving the directory leave process-wide SSL settings
untouched. Requests to `https://cfi.rbcapi.ir` use the system trust store in the
directory's own HTTPS session. Certificate and hostname verification are required.
Standard Requests proxy settings and CA bundle overrides (`REQUESTS_CA_BUNDLE`
or `CURL_CA_BUNDLE`) still apply. If the certificate cannot be verified, the
request raises `requests.exceptions.SSLError`. Check the certificate chain and
the trust configuration used by your environment or proxy.
