# پایگاه داده بورس تهران (TSE)

[فهرست API](api.md) · [پایگاه داده بورس تهران](https://www.tse.ir/tsedb/main-page) · [گزارش‌ها و راهنمای بورس](https://www.tse.ir/tsedb/chart)

`fima.TSE` گزارش‌های تاریخی روزانهٔ پایگاه داده بورس تهران را دریافت می‌کند. این پایگاه، آمار تجمیعی بازار و تفکیک معاملات بر اساس نوع سرمایه‌گذار، صنعت، نماد و منطقه را منتشر می‌کند. برای قیمت و معاملات درون‌روزی ابزارها، وضعیت تابلو یا اطلاعات فرابورس، پوشش [TSETMC](tsetmc.md) را ببینید. شناسهٔ هر گزارش TSE را از فهرست همان گزارش بگیرید. برای نمونه، `InstrumentCode` در `TSE.get_instruments()` شناسه‌ای مانند `IRO1FOLD0001` است. در توابع TSETMC، `ticker_instrument_code` رشته‌ای عددی است.

```python
from fima import TSE

trades = TSE.get_market_trading("1405-09-01", "1405-09-11")
print(trades[["JalaliDate", "TradeValue", "TradeVolume", "TradeCount"]].tail())
```

## توابع و خروجی

All functions return a pandas DataFrame. Every history takes inclusive Jalali
`start_date` and `end_date` strings in `YYYY-MM-DD` format. Slash separators
and Persian or Arabic-Indic digits are accepted. Each history has one row per
reported day, in ascending order, with `JalaliDate` as a string and
`GregorianDate` as a timezone-free pandas datetime. The tables below list the
remaining columns. IRR means **unscaled Iranian rials**.

| Function | Official report and filter | Additional columns and units |
| --- | --- | --- |
| `get_market_trading(start_date, end_date, *, segment="ordinary")` | آمار معاملات / بازارها / بازار سهام و حق تقدم / سهام. Select one stock segment with `segment`. | `TradeValue` (IRR), `TradeVolume` (shares), `TradeCount` (executions) |
| `get_market_liquidity(start_date, end_date)` | جریان نقدینگی / بازارها / سهام / بازار اول و دوم (خرد). Gross traded values by individual and institutional investor and trade side. | `IndividualBuyValue`, `IndividualSellValue`, `InstitutionalBuyValue`, `InstitutionalSellValue`, `IndividualNetBuyValue`, `InstitutionalNetBuyValue` (all IRR) |
| `get_market_size(start_date, end_date)` | اندازۀ بازار / بازارها / بازار سهام. | `SymbolCount` (symbols), `ShareCount` (shares), `MarketCapitalization` (IRR) |
| `get_index_history(index, start_date, end_date)` | شاخص‌ها. Select one published index by its Persian name. | `IndexName` (string), `IndexLevel` (index points) |
| `get_industries()` | Eligible industries for the ordinary industry stock trading report. | `IndustryCode`, `IndustryName` (strings) |
| `get_industry_trading(industry_code, start_date, end_date)` | آمار معاملات / صنایع / سهام / بازار اول و دوم (خرد). Pass an `IndustryCode` from `get_industries()`. | `IndustryCode`, `IndustryName` (strings), `TradeValue` (IRR), `TradeVolume` (shares), `TradeCount` (executions) |
| `get_instruments()` | Eligible symbols for the ordinary shares and rights trading report. The selector can include historical instruments. | `InstrumentCode`, `Ticker` (strings) |
| `get_instrument_trading(instrument_code, start_date, end_date)` | آمار معاملات / نمادها / بازار سهام و حق تقدم / بازار اول و دوم (خرد). Pass an `InstrumentCode` from `get_instruments()`. | `InstrumentCode`, `Ticker` (strings), `TradeValue` (IRR), `TradeVolume` (shares or rights units), `TradeCount` (executions) |
| `get_regions()` | Regional stock trading selectors, including the online channel. | `RegionCode`, `RegionName` (strings) |
| `get_regional_trading(region_code, start_date, end_date)` | آمار معاملات / مناطق / بازار سهام و حق تقدم / سهام. Pass a `RegionCode` from `get_regions()`. | `RegionCode`, `RegionName` (strings), `BuyValue`, `SellValue` (IRR), `BuyVolume`, `SellVolume` (shares), `BuyCount`, `SellCount` (executions) |

Use the discovered codes as strings and keep the provider's Persian labels.
Each history requires explicit dates. Pass the same date twice for one day.
Each industry, instrument, or regional call takes one code. Regional figures
are buy-side and sell-side statistics under the exchange's reported categories.
The regional selector list includes
`آنلاین` (online), so it should be interpreted as the exchange's reporting
classification.

### Market trading segments and liquidity

| `segment` | Coverage |
| --- | --- |
| `ordinary` (default) | Ordinary first- and second-market stock trading |
| `block` | First- and second-market block trades |
| `tal` | Trading at Last session |
| `major_off_hours` | The exchange's combined major and off-hours segment |
| `all` | The exchange's published all-stocks totals |

The liquidity report covers the `ordinary` stock segment. Gross buy and sell
values come directly from the exchange. Each net value is gross buy value minus
gross sell value for that investor class and date. Positive net buy value
denotes net buying. If either side is missing, the corresponding net value
is missing. These statistics describe trading between investor classes.

```python
from fima import TSE

liquidity = TSE.get_market_liquidity("1405-09-01", "1405-09-11")
size = TSE.get_market_size("1405-09-01", "1405-09-11")
print(liquidity[["JalaliDate", "IndividualNetBuyValue"]].tail())
print(size[["JalaliDate", "MarketCapitalization"]].tail())
```

### Index names

`شاخص کل`, `شاخص کل (هم وزن)`, `شاخص قیمت`, `شاخص قیمت (هم وزن)`,
`شاخص آزاد شناور`, `شاخص بازار اول`, `شاخص بازار دوم`, `شاخص صنعت`,
`شاخص مالی`, `شاخص 30 شرکت بزرگ`, `شاخص قیمت 50 شرکت`,
`شاخص 50 شرکت فعال‌تر`.

```python
from fima import TSE

index = TSE.get_index_history("شاخص کل", "1405-09-01", "1405-09-11")
print(index[["JalaliDate", "IndexLevel"]].tail())
```

### Select an industry, instrument, or region

```python
from fima import TSE

print(TSE.get_industries().head())
print(TSE.get_instruments().head())
print(TSE.get_regions().head())

metals = TSE.get_industry_trading("27", "1405-09-01", "1405-09-11")
foolad = TSE.get_instrument_trading("IRO1FOLD0001", "1405-09-01", "1405-09-11")
tehran = TSE.get_regional_trading("815", "1405-09-01", "1405-09-11")
```

## Historical coverage and source checks

The landing page lists 1387-09-16 as the start of the database. Coverage is
specific to each report and selector. Every supported report returns daily
observations only. These representative queries ended on 1405-09-11
(2026-12-02 Gregorian), the provider's displayed update date when checked on
2026-12-06.

| Report or selector | Representative coverage and observations |
| --- | --- |
| Ordinary stock trading value | 4,319 daily observations from 1387-09-16, matching the source table's count |
| Individual and institutional market liquidity | 2,981 observations per gross series from 1388-04-24 |
| Stock market size | 1,358 observations per series from 1400-01-07 |
| Indices | All 12 reported the latest verified window. The provider can publish zeros in early history, including for newer indices. |
| Base metals industry (`27`) | 4,319 observations per series from 1387-09-16 |
| Foolad (`IRO1FOLD0001`) | 4,029 observations per series from 1387-09-16 |
| Tehran region (`815`) | 4,268 observations per series from 1387-09-16 |
| Selector lists | 54 industries, 863 instruments and 49 regional/channel codes for the supported reports when checked. These lists reflect report eligibility and can include historical categories. |

On 1405-09-11 the ordinary-stock report showed 239,356,576,070,852 IRR,
46,149,161,694 shares and 687,072 executions. Market capitalization was
272,043,363,760,415,998 IRR, and the TSE Total Index was 9,390,582.25 points.

The official site catalog uses `GET ExSeries/Get/fa` on
`https://webgw.tse.ir/cmssite/api/v1/`. The frontend uses
`https://webgw.tse.ir/cms/TSD/api/v1/` for the endpoints below. They responded
over HTTPS without a login or API key during verification.

| Mechanism | Request and response |
| --- | --- |
| `GET Public/TSDBaseCollection/fa` | Report-specific selector type and form ID. Returns JSON labels and string IDs. |
| `POST Visit/DynamicTSD` | Report/selector pairs, Gregorian ISO date bounds and period. Returns named JSON time series with Jalali dates for daily observations. |
| `POST Visit/TableTSD` | Same filters with a one-based page number and page size. JSON includes a total observation count and up to 30 rows per page. fima checks the chart's observation count against the table total. |
| `POST Visit/TableTSDExportToExcel` | Same filters. The web interface offers an XLSX export. fima reads the JSON numbers to preserve large integer values. |

Daily values are kept at their source scale. Integer amounts and counts use
nullable pandas integers. Index points use nullable floats. A valid interval
with no observations returns a typed empty DataFrame. Missing metrics on a
reported date remain missing, and source zeros remain zero. Invalid inputs,
unknown codes and inconsistent responses raise `ValueError`. Network and HTTP
failures raise a Requests exception. The site advertises up to 100 selected
series per request across dimensions and metrics. Each public function makes a
small selection and takes the full requested date window.

## Other catalog reports

| Official family | Coverage in this integration |
| --- | --- |
| کارگزاری‌ها | The selector list responded, but both JSON history endpoints returned empty results in historical requests for representative brokers, including codes `331` and `112`. Broker trade history is deferred until actual observations can be verified. |
| Other آمار معاملات and جریان نقدینگی cuts | The catalog contains additional markets, asset classes and liquidity breakdowns. The implemented calls cover the verified stock series and selectors above. |
| متغیرهای قیمت | A bounded ordinary-price sample for Foolad responded. Instrument price history is already available through [TSETMC](tsetmc.md), and the rest of the price catalog was outside this integration. |
| Remaining اندازۀ بازار and متغیرهای بنیادی | Some market-size leaves lack selectable forms or units. Fundamental measures such as net profit and EPS require verification of reporting periods and accounting scope. |
| Weekly, monthly, seasonal, and annual periods | The site offers these periods. A monthly check summed daily market capitalization within the window, so daily observations are used for levels and trading statistics in this integration. |
