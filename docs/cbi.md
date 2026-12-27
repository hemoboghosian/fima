# CBI — Central Bank of Iran

[User guide](../README.md) | [Public API](api.md) | [Data conventions](data-conventions.md)

`fima.CBI` provides official data from the Central Bank of the Islamic Republic
of Iran. Its online series cover policy and interest rates, inflation, normal
exchange rates, and the separate electronic currency trading system (ETS).
[Monetary aggregates](#monetary-aggregates-get_cbi_monetary_aggregates) are available offline from the bundled snapshot or official local workbooks. The [monetary base](#monetary-base), [headline price indices](#consumer-and-producer-price-indices), [quarterly GDP](#quarterly-gdp) and [open market operations](#open-market-operations) are available from bundled archives.

## Policy rates: `get_cbi_policy_rates()`

```python
from fima import get_cbi_policy_rates

rates = get_cbi_policy_rates()
print(rates.tail())
```

The same function is available from `fima.CBI`. Imports make no network requests.
No arguments are required: every available year is discovered from the year
selector on the [official Persian page](https://cbi.ir/PolicyRates/policyrates_fa.aspx).
There is no fixed year list. New advertised years are included automatically.
The function returns one pandas DataFrame, sorted by date ascending with a
reset RangeIndex and exact duplicate records removed. Different observations
on the same date are retained; no rates are filled or inferred.

### Columns and financial meanings

Column meanings were checked against the Persian headings in actual DOM order
and CBI's [official English headings](https://cbi.ir/PolicyRates/policyrates_en.aspx).
Right-to-left visual positioning does not determine the mapping.

| Column | Dtype | Meaning / Persian heading |
| --- | --- | --- |
| `JalaliDate` | pandas `string` | Observation date, ASCII `YYYY-MM-DD`; تاریخ |
| `GregorianDate` | `datetime64[ns]` | The same date converted accurately from Jalali using `jdatetime`; timezone-free midnight |
| `InterbankRate` | `float64` | Interbank market rate; نرخ بازار بین‌بانکی |
| `RepoCutoffRate` | `float64` | Repo cut-off rate (minimum accepted repurchase-agreement rate); حداقل نرخ توافق بازخرید |
| `StandingLendingRate` | `float64` | CBI standing lending facility rate; نرخ اعتبارگیری قاعده‌مند |
| `StandingDepositRate` | `float64` | CBI standing deposit facility rate; نرخ سپرده‌گذاری قاعده‌مند |

All four rates use **percentage points**: `24.0` means `24%`, not `0.24`.
Persian/Arabic digits and numeric formatting are normalized. Missing provider
rates become `NaN`; legitimate zero values stay zero. Dates must be valid and
belong to the requested year. The Gregorian column supports joining other fima
time series without requiring callers to convert calendars themselves.

### Availability and errors

CBI can intermittently reject ordinary automated requests with an HTTP-200
`Request Rejected` page. fima detects this and raises `RuntimeError` identifying
the provider-access problem. It does not return fixture data, stale cached data,
an empty table or a partial history. Any failed advertised year, empty annual
table, changed schema, invalid nonmissing value or transport/HTTP failure also
raises `RuntimeError`; annual failures identify the year and chain the original
exception. An empty-year state has not been verified at CBI, so an empty table
is treated as an incomplete retrieval.

The function uses ordinary sequential HTTP requests in one session, refreshed
ASP.NET hidden fields, finite connect/read timeouts and verified HTTPS. It does
not bypass CBI access controls. It does not automatically retry rejected pages
or stateful postbacks. Availability and the extent of published history remain
under CBI's control; complete history means all years advertised at retrieval.

### Policy-rate validation evidence

During investigation on 2026-10-20, ordinary apex-domain access and sequential
ASP.NET postbacks successfully discovered and retrieved the following history:

| Advertised Jalali year | Rows retrieved |
| --- | ---: |
| 1405 | 30 |
| 1404 | 52 |
| 1403 | 52 |
| 1402 | 52 |
| 1401 | 51 |
| 1400 | 51 |
| 1399 | 6 |

These were **294 exploratory rows**, spanning `1399-11-25` through `1405-07-23`.
These counts are historical validation evidence, not configured limits or a
promise of current availability. Subsequent requests were rejected by CBI; a
later live test of the completed function retrieved the same 294 rows with zero
exact duplicates and verified all four rates for newest/middle/oldest samples.
Representative DOM rows from newest/middle/oldest years were preserved in small
deterministic tests for all four rate values. No raw page dump or security state
is shipped. See [Issue #72](https://github.com/hemoboghosian/fima/issues/72).

Deterministic tests run without CBI access. Run optional current live validation
separately:

```shell
python -m pytest test/test_cbi.py -q
python -m pytest test/test_cbi_integration.py -m integration -s -rs
```

Only the specifically recognized CBI rejection is reported as a visible live-test
skip. Other failures remain failures. This test policy does not alter public-call
error behavior or make normal CI depend on CBI availability.

## Inflation: `get_cbi_inflation_rates(frequency="monthly")`

```python
from fima import get_cbi_inflation_rates

monthly = get_cbi_inflation_rates()
annual = get_cbi_inflation_rates(frequency="annual")
```

The [official inflation page](https://cbi.ir/Inflation/Inflation_FA.aspx) has two
separate tables. Monthly output is CBI's **نرخ تورم منتهی به ماه** (rate ending in
the named month), also labelled “Monthly Inflation Rate” on its English page.
This API preserves that provider measure: it does **not** relabel it as
month-over-month CPI change or point-to-point inflation, and does not calculate
either measure from it. The page does not publish a CPI index or calculation
formula. Annual output is CBI's **نرخ تورم سالانه**, not an annual average computed
by fima from the monthly table.

| Frequency | Exact columns and dtypes |
| --- | --- |
| `monthly` (default) | `JalaliMonth`: `string` (`YYYY-MM`); `InflationRate`: `float64` |
| `annual` | `JalaliYear`: `string` (`YYYY`); `InflationRate`: `float64`; `Note`: nullable `string` |

Both rates are percentage points (`68.4` means `68.4%`). Monthly years are
discovered dynamically and retrieved sequentially with refreshed ASP.NET state.
All advertised years must succeed; a failed/empty year raises an error identifying
the year. No exact day or Gregorian daily date is invented for monthly data.
Annual annotations such as `تغییر سال پایه` are preserved in `Note`, separately
from the year. Provider missing markers (including `-.-`) become `NaN`; absent
notes are `pd.NA`. Both outputs remove exact duplicates, sort ascending and reset
the index. An invalid frequency raises `ValueError` before any HTTP request.

The monthly label `اسفند(تغییر سال پایه)` contributes the published Esfand rate.
Its note is preserved in `monthly.attrs["BaseYearChangeNotes"]`, keyed by
`JalaliMonth` (for example `{"1401-12": "تغییر سال پایه"}`). Keep these notes
when exporting the observations. They mark a calculation-base change, and the
published rates alone cannot establish a rebased CPI history. Conflicting
monthly observations and unrecognized month labels raise a provider error.

## Consumer and producer price indices

```python
from fima import get_cbi_cpi, get_cbi_ppi

cpi = get_cbi_cpi("1405-01", "1405-08")
ppi = get_cbi_ppi()
```

Both functions accept inclusive `start_period` and `end_period` bounds in
Jalali ASCII `YYYY-MM`. Omit either bound to use the corresponding archive
endpoint. Invalid or reversed bounds raise `ValueError`. A valid range with
no verified observations returns a typed empty DataFrame. Each bundled
snapshot has **68 consecutive months, `1400-01` through `1405-08`**, with
**1400 = 100**. CPI covers consumer goods and services in urban Iran. PPI
covers the producer activities reported for Iran. CBI's special PPI services
group covers the services for which statistics can be compiled.

| Column | Dtype | Published measure |
| --- | --- | --- |
| `JalaliMonth` | pandas `string` | Observation month |
| `IndexLevel` | `float64` | Headline index in index points |
| `MonthOverMonthPct` | `float64` | Change from the previous month |
| `YearOverYearPct` | `float64` | Change from the same month of the previous year |
| `YearToDateAveragePct` | `float64` | Change in the year-to-date average from the same span of the previous year |
| `Trailing12MonthAveragePct` | `float64` | Change in the 12-month average from the preceding 12-month average |

Rates use percentage points. A published `*` is represented by `NaN`. The
reports flag comparisons affected by differences between the 1395 and 1400
baskets. Fima preserves published rates as printed and leaves unavailable
rates missing. The existing inflation API remains available for CBI's separate
inflation tables. These archives cover headline observations for the 1400
base only.

DataFrame `attrs` includes `BaseYear`, `BaseValue`, `Unit`, `RateUnit`,
`CoverageDescription`, and `Methodology`. `Provenance` is keyed by month and
gives the report period, official URL, original filename, SHA-256, PDF page,
and data row. `MissingPeriods` and `CoverageComplete` describe observed index
months within the effective bounds. A missing rate does not mark its index
month as missing. `SourceCoverageStart`, `SourceCoverageEnd`, `CoverageStart`,
and `CoverageEnd` distinguish the archive from a filtered result. Both
functions operate offline and report `UpdateStatus="NotChecked"`. A missing
archive file raises `RuntimeError`. An invalid archive checksum raises
`ValueError` before filtering.

Sources are the CBI Aban 1405 headline tables on PDF pages **6 and 7** (printed
pages 5 and 6). Page 6 covers `1400-01` through `1402-12`. Page 7 covers
`1403-01` through `1405-08`. All 224 published rates in each report reconcile
with the printed levels within their one-decimal rounding bounds.
[CPI report](https://www.cbi.ir/page/37334.aspx) · [PPI report](https://www.cbi.ir/page/37335.aspx)

### Maintaining the price-index snapshots

1. Download the latest official CPI and PPI reports. Record each original
   filename, SHA-256, publisher URL, report month, population or activity
   coverage, and printed base year. Read the headline index level and four
   published change columns in the headline tables. Confirm the month and
   year labels independently of the filename.
2. Compare overlapping levels and rates to the bundled vintage. Record and
   investigate changes before approving any restatement. Check comparable
   rates against the printed levels using their rounding bounds. Keep `*`
   cells blank in the CSV and leave empty future rows outside the archive.
3. Update the LF CSV, source and row locators in the JSON, and its CSV
   checksum. Update the coverage tests, active wheel baseline, and docs.
   Run the package inventory and fresh-wheel checks with networking blocked.

The distributions include normalized numerical data and provenance under
maintainer approval. Original reports stay outside the package. Publisher
redistribution permission is unverified.

## Normal exchange rates: `get_cbi_exchange_rates(...)`

```python
from fima import get_cbi_exchange_rates

latest = get_cbi_exchange_rates()              # All available latest currencies
usd = get_cbi_exchange_rates("USD")           # Latest USD, not decades of requests
history = get_cbi_exchange_rates(
    ["USD", "JPY", "IQD"], start_date="2026-10-15", end_date="2026-10-19"
)
```

Signature:

```text
get_cbi_exchange_rates(currency=None, start_date=None, end_date=None, *, jalali=False)
```

The [normal page](https://cbi.ir/ExRates/rates_fa.aspx) currently describes a
**remittance rate calculated from the previous business day's foreign-exchange
transactions in the remittance hall of the Iran Center for Exchange of Currency
and Gold**. It is not ETS cash buy/sell data and is not described here as a
universal “official rate”. Earlier historical observations may belong to older
CBI rate regimes; the current definition must not be imposed retroactively.

| Column | Dtype | Meaning |
| --- | --- | --- |
| `JalaliDate` | `string` | Actual source date, ASCII `YYYY-MM-DD` |
| `GregorianDate` | `datetime64[ns]` | Converted source date |
| `CurrencyCode` | `string` | Actual export code, preserving denomination suffixes |
| `CurrencyName` | `string` | Normalized Persian currency name, denomination recorded separately |
| `CurrencyUnit` | `int64` | Foreign-currency units in the quoted rate |
| `ExchangeRate` | `float64` | Iranian rial for `CurrencyUnit` foreign units |

The quote unit was verified in CBI RSS (`1USD = … IRR`), independently of price
magnitude. Normal export codes such as `JPY100`, `IQD100`, `PKR100`, `LKR10` and
`KRW1000` retain their actual quoted values and imply units 100, 100, 100, 10 and
1000. fima does not divide these quotes into one-unit values. Advanced-search
catalog labels/codes can lag the export (for example `PKR` vs `PKR100`); the
returned export code determines `CurrencyUnit`. Use a base code such as `PKR`
or `JPY` to select that currency unambiguously.

### Discover currency identifiers

`get_cbi_currencies(source="exchange")` fetches the normal advanced-search
selector. Use `source="ets"` for the separate ETS selector. Each call returns
the advertised choices in page order as a DataFrame. Availability for a
specific date depends on the historical export.

| Column | Meaning |
| --- | --- |
| `SelectorCode` | Code displayed in the selector, such as `JPY100` for normal rates or `JPY` for ETS. |
| `BaseCurrencyCode` | Code without a denomination suffix. Pass this to `currency` in the matching history function. |
| `CurrencyName` | Persian name with normalized letters and whitespace and with the denomination prefix removed. |
| `SelectorLabel` | Persian label displayed by CBI, including any denomination prefix. |
| `SelectorUnit` | Number of foreign units described by the selector label. An unprefixed normal label defaults to 1. |

```python
from fima import get_cbi_currencies, get_cbi_exchange_rates

exchange = get_cbi_currencies()
print(exchange.head())
code = exchange.loc[exchange["BaseCurrencyCode"] == "JPY", "BaseCurrencyCode"].iat[0]
history = get_cbi_exchange_rates(currency=code, start_date="2026-10-17", end_date="2026-10-19")
print(history[["CurrencyCode", "CurrencyUnit", "ExchangeRate"]])
print(get_cbi_currencies("ets").head())
```

Use the history result's `CurrencyUnit` as the authoritative denomination for
each published quotation. For example, the normal selector advertises `LKR`
with an unprefixed label, while the XML can return `LKR10` with `CurrencyUnit`
of 10. The catalogs describe the choices on the two forms at request time.
Invalid sources raise `ValueError`. HTTP, TLS and invalid selector responses
raise `RuntimeError` with the original error as the cause.

## ETS: `get_cbi_ets_rates(...)`

```python
from fima import get_cbi_ets_rates

cash = get_cbi_ets_rates("USD", transaction_type="cash")
transfer = get_cbi_ets_rates("USD", transaction_type="transfer")
both = get_cbi_ets_rates(
    ["USD", "JPY", "IQD"], transaction_type="all",
    start_date="1405-07-23", end_date="1405-07-27", jalali=True,
)
latest_all = get_cbi_ets_rates()               # Latest cash + transfer, bounded requests
```

Signature:

```text
get_cbi_ets_rates(currency=None, transaction_type="all", start_date=None, end_date=None, *, jalali=False)
```

The [ETS page](https://cbi.ir/etsrates/etsrates_fa.aspx) is the electronic currency
trading system dataset (**سامانه معاملات الکترونیک ارز**). `cash` means **اسکناس**;
`transfer` means **حواله**; `all` combines both. The two exact Persian aliases are
also accepted. Invalid transaction types raise `ValueError` before network I/O.

Exact output order:

| Column | Dtype | Meaning |
| --- | --- | --- |
| `JalaliDate` | `string` | Source observation date |
| `GregorianDate` | `datetime64[ns]` | Converted source date |
| `CurrencyCode` | `string` | ETS currency code, e.g. `JPY` |
| `CurrencyName` | `string` | Normalized Persian currency name |
| `CurrencyUnit` | `int64` | Published foreign denomination |
| `TransactionType` | `string` | `cash` or `transfer` |
| `BuyRate` | `float64` | CBI **خرید** / XML `Buy`, in Iranian rial |
| `SellRate` | `float64` | CBI **فروش** / XML `Sell`, in Iranian rial |

One row represents a date, currency and transaction type. Source DOM order puts
sell before buy; mapping follows the headings and the explicit Buy/Sell export
controls, not visual RTL positions. CBI RSS independently names `<buy>`, `<sell>`
and `ریال ایران`. The inspected pages do not define a retail-customer counterparty
perspective, so `BuyRate` must not be interpreted as “the rate at which you buy”.
fima faithfully preserves CBI's labels without calculating a mid-rate or spread.

Denominations come from provider descriptions, not a hardcoded currency list:
`یک` = 1, `ده` = 10, `یکصد` = 100, `یک هزار` = 1000. Actual ETS descriptions verified
include `یکصد ین ژاپن`, `یکصد دینار عراق`, `ده روپیه سریلانکا` and
`یک هزار پوند لبنان`. Thus ETS `JPY`/`IQD` quotes remain for 100 units even though
the codes have no suffix. Unknown denominations fail clearly instead of assuming
one unit. Missing published rates stay `NaN`; buy/sell exports are joined on
actual source dates and denomination, with no filling of absent side observations.

## Currency history, filters and provider limitations

Both currency functions accept a code, exact normalized Persian currency name,
a nonempty list/tuple, or `None` for all advertised currencies. Arabic/Persian
letter forms and spacing are normalized; matching is exact and unambiguous,
without fuzzy search. Catalogs are discovered on every call and include historical
currencies when the provider advertises them.

With neither date supplied, the provider's **latest-day** export is requested.
For historical retrieval, supply **both** inclusive bounds; each call permits at
most **366 calendar days**. Use `YYYY-MM-DD` or `YYYY/MM/DD`, Gregorian by default;
`jalali=True` selects Jalali inputs, following the existing TGJU convention. To
retrieve a longer history, request explicit nonoverlapping bounded windows. There
is no automatic decades-long crawl or unbounded all-currency history default.

Investigation found that chart controls return rendered chart images (including
an all-history chart), while RSS feeds contain only a short recent window. The
official advanced searches provide numeric XML exports for currency selections
and complete bounded date ranges:

- [Normal advanced search](https://cbi.ir/exratesadv/exratesadv_fa.aspx)
- [ETS advanced search](https://cbi.ir/etsratesadv/etsratesadv_fa.aspx)

fima submits these normal public forms with fresh hidden state, XML output and
summary-only mode disabled. It parses `<rate>` observations, not summary statistics.
Normal retrieval uses one GET and one export POST; ETS uses two GET/POST pairs per
transaction type to retrieve buy and sell. Request count does not grow with the
number of days or currencies. HTTP requests remain sequential with finite timeouts
and verified TLS. No private/protected endpoint, browser state or access-control
bypass is used.

CBI states that no new rate is announced for holidays and the previous day's
rate applies operationally. fima **never creates holiday rows or forward-fills**.
However, the inspected CBI XML exports and dated pages themselves include some
holiday-dated repeated quotes (for example ETS 1405-07-23/24). Those source records
are retained faithfully; equal values are not evidence that an observation should
be deleted. The API cannot identify a fresh transaction from an operationally
carried provider quote when CBI does not distinguish them. Dates absent from the
export stay absent. No holiday calendar is inferred.

Outputs sort ascending by date/currency/type, remove exact duplicate records and
reset the index. A successfully returned XML report with no observations produces
an empty table with the documented dtypes. This is distinct from rejection or
malformed HTML/XML, which raises `RuntimeError`, never an empty or partial fallback.
Any failed ETS side/mode request aborts the whole call. Conflicting duplicate side
observations and changing selected metadata fail clearly.

The existing HTTP-200 rejection detection is shared by all CBI APIs, including
the known Persian rejection title. Only that specific condition may visibly skip
live integration tests; ordinary schema, parsing and network failures remain
failures. CBI availability and historical coverage remain provider-controlled.

## Monetary aggregates: `get_cbi_monetary_aggregates()`

Replace the sample Windows path below with the folder containing your
downloaded CBI workbooks.

```python
from fima import get_cbi_monetary_aggregates

df = get_cbi_monetary_aggregates(
    start_period="1404-10",
    end_period="1404-12",
    source_dir=r"E:\Dev\cbi-monetary-samples",
)
print(df)
print(df.attrs["MissingPeriods"])
```

The same function is available from `fima.CBI`. Its signature is
`get_cbi_monetary_aggregates(start_period=None, end_period=None, *, source_dir=None)`.
Set `source_dir` to your directory of downloaded official CBI monetary `.xls`
reports. Reading is nonrecursive and case-insensitive for the `.xls` suffix.
Every XLS file must be a supported report; unrelated or malformed XLS files
raise an error rather than being silently skipped. Other file types are ignored.
The function uses the existing `xlrd` dependency and executes no macros or VBA.

Without a directory, Fima reads the bundled historical snapshot offline:

```python
from fima import CBI

df = CBI.get_cbi_monetary_aggregates()
print(df.attrs["SourceCoverageEnd"], df.attrs["MissingPeriods"])
```

No internet access, configuration, or separate download is needed after
installing Fima. For your own reports, `source_dir` uses the local reader
instead of combining those workbooks with the snapshot.

### Values and periods

| Column | Dtype | Meaning |
| --- | --- | --- |
| `JalaliMonth` | pandas `string` | Jalali observation month, ASCII `YYYY-MM` |
| `Liquidity` | `float64` | نقدینگی: money plus quasi-money |
| `Money` | `float64` | پول: currency held by the public plus non-government demand deposits |
| `QuasiMoney` | `float64` | شبه‌پول: non-demand savings, time investment and miscellaneous deposits |

Financial values preserve **هزار میلیارد ریال = 10^12 IRR**, as period-end
stocks. There is no rial/toman conversion. Monetary base is a separate measure
and is not included. Demand deposits are validated against current accounts,
net checks and other demand deposits; quasi-money and its detailed savings,
short/long term and maturity breakdowns are validated where the supported tables
provide them. These components are retained in provenance, not added as public
DataFrame columns. Growth, contributions, ratios and percentage shares are never
used to construct stocks.

Both bounds are independently optional and inclusive; supply Jalali ASCII
`YYYY-MM`, not daily dates. Reversed/malformed bounds raise `ValueError`.
Reports are validated completely **before filtering**, including overlaps
outside the requested range. Output sorts ascending, resets the index, collapses
identical observations and retains every agreeing source vintage. A valid filter
with no source observations returns a typed empty DataFrame with coverage metadata.

The five locally validated reports contain **13 distinct periods**: year-ends
1398-12 through 1404-12, plus 1402-10/11, 1403-10/11 and 1404-10/11. Only
**three consecutive months in 1404, 1404-10 through 1404-12**, are established.
The same three-month sequences are present as comparatives for 1402 and 1403.
Year-end columns do not establish all intervening months. The example above
returns three rows when those sample reports are present.

### Local workbook validation, revisions and provenance

Parsing uses internal headings, Persian/Arabic letter and digit normalization,
merged stock groups, metric labels and year/month headers. It supports the two
verified monthly/Esfand layouts, including older summary month-header zeros.
Unknown or ambiguous layouts fail explicitly. File names alone never identify
report dates. Stray cells elsewhere in a used range are not historical records.
All required stocks must be finite numeric cells at the published one-decimal
precision. Missing required stock/component values raise `ValueError`; blanks
are not zero and no replacement observations are calculated.

Accounting validation uses decimal arithmetic and tolerance
`0.05 * (number_of_components + 1)` source units for independently rounded
one-decimal stocks. In local mode, cross-sheet copies must agree exactly. Across local reports,
all 17 validated aggregate/component fields must agree exactly, even when the
three headline aggregates match. An unresolved revision raises `ValueError`
identifying the month, field, both files/report vintages, competing values and
unit. The function never silently selects the newest vintage.

DataFrame `attrs` contains:

- `Currency="IRR"`, `Unit="TrillionRials"`, `Calendar="Jalali"`,
  `Frequency="monthly"`, `StockTiming="PeriodEnd"`, `SourceMode="LocalExcel"`.
- `RequestedStart`/`RequestedEnd`: supplied bounds, including `None`.
  `SourceCoverageStart`/`SourceCoverageEnd`: extrema of all validated sources.
  `CoverageStart`/`CoverageEnd`: returned extrema, or `None` for empty output.
- `MissingPeriods`: all absent months within supplied bounds, or the source
  boundary for an omitted bound. Missing months remain absent from the table.
  `CoverageComplete` is true only for nonempty output with no such gaps; it says
  nothing about coverage outside those bounds. A single bound beyond available
  data can produce an empty range and `CoverageComplete=False`.
- `Provenance`: one record per returned `JalaliMonth`, containing every matching
  `Sources` record. Each source records `ReportPeriod`, `SourceFile`, `FileName`,
  `SourceSheet`, metric-to-cell `SourceCells`, `SHA256`, `Unit`, UTC `IngestedAt`,
  `Values` (the 17 validated stocks) and `Notes` (source sheet/cell/text).
  `SourceURL` and `PublicationDate` remain `None` because they were not independently
  verified from these local files. `Status="Unspecified"` refers to the three
  aggregates; a provisional monetary-base note does not assign them that status.

Observation month, report reference month, ingestion timestamp and publication
date have different meanings. Original classification/revaluation footnotes are
preserved, including the differing retrospective base-classification boundaries
and the Ayandeh Bank reclassification beginning 1404-10. Matching aggregate
values are not evidence that unrelated balance-sheet components were unrevised.
Attrs are ordinary pandas metadata: retain them explicitly when exporting or
performing operations that may discard metadata.

Directory/file access failures raise `OSError` subclasses; no XLS reports,
corrupt content, failed units/headers/identities and unresolved revisions raise
`ValueError` with source context. No input file is modified.

### Historical snapshot

The bundled snapshot includes **82 verified observations** from **1375-12
through 1405-06**. It contains one year-end observation for every year from
1375 through 1404, all twelve months of 1404, and every month from Farvardin
through Shahrivar 1405. Older monthly observations are sparse. Missing
periods remain absent.

Source: **Central Bank of the Islamic Republic of Iran (CBI)**. The figures
were extracted from CBI's Annual Reviews, Economic Trends, and Selected Economic
Indicators reports. No original PDF or workbook is bundled. Each row's
`df.attrs["Provenance"][period]["Historical"]` identifies the available
sources, report periods, locations, and vintages, including competing values
where needed to explain a revision or a conflicting reported figure. The
Mordad and Shahrivar headline decisions preserve the evidence from the separate
CBI monetary developments notes and banking tables.

For `1405-01` through `1405-04`, the detailed monetary, banking-system, and
summary worksheets agree with the statistical PDF's period-end stocks. The
PDF banking tables also corroborate the `1403-01`, `1403-02`, and `1403-04`
workbook comparatives. The monetary developments notes agree on Farvardin
and Ordibehesht liquidity. For Khordad and Tir the notes give `172971.9` and
`180048.4`, while the statistical tables give `172977.9` and `180061.9` in
thousand billion IRR. The archive uses the table figures, which reconcile
with the published money and quasi-money stocks. Provenance retains both
figures and their source locations. The reviewed reports provide no
reconciliation for the differences. The original workbook and statistical
PDF hashes are recorded. The notes were read from CBI's published pages.

- [CBI Economic Trends catalog](https://www.cbi.ir/category/EconomicTrends_fa.aspx)
- [CBI 1405 monetary and banking catalog](https://www.cbi.ir/simplelist/35919.aspx)
- [Farvardin reports](https://www.cbi.ir/simplelist/35920.aspx), [Ordibehesht reports](https://www.cbi.ir/simplelist/35924.aspx), [Khordad reports](https://www.cbi.ir/simplelist/35928.aspx), and [Tir reports](https://www.cbi.ir/simplelist/36726.aspx)
- [Mordad reports](https://www.cbi.ir/simplelist/36730.aspx) and [Shahrivar reports](https://cbi.ir/simplelist/37351.aspx)

`ArchiveCoverageEnd` and `SourceCoverageEnd` identify the last verified period
in the snapshot. `CoverageEnd` identifies the last period returned after
filtering. `UpdateStatus="NotChecked"` and `LastCheckedAt=None` mean no freshness
check was made. **New observations require a
Fima package update**. Calls do not download data or check for newer reports.

## Monetary base

```python
from fima import get_cbi_monetary_base

stocks = get_cbi_monetary_base("1404-12", "1405-06")
```

`start_period` and `end_period` are inclusive Jalali ASCII `YYYY-MM` bounds.
Omit either bound to use the corresponding archive endpoint. The result is a
chronological pandas DataFrame with a RangeIndex. Invalid bounds or archive
values raise `ValueError`. Missing archive files raise `RuntimeError`.

| Column | Dtype | Meaning |
| --- | --- | --- |
| `JalaliMonth` | `string` | Observation month |
| `MonetaryBase` | `float64` | Total monetary base (پایه پولی) |
| `CurrencyInCirculation` | `float64` | Notes and coin held by the public or banks, excluding CBI's own holdings (اسکناس و مسکوک در جریان) |
| `BankDepositsAtCBI` | `float64` | Required and sight deposits of banks and credit institutions at CBI (سپرده‌های بانک‌ها و مؤسسات اعتباری نزد بانک مرکزی) |

Stocks are period-end balances in thousand billion IRR (`Unit="TrillionRials"`).
The 13 observations cover `1404-01` through `1404-06` and `1404-12` through
`1405-06`. The unfiltered result lists `1404-07` through `1404-11` in
`attrs["MissingPeriods"]`. Dates are never filled. Explicit bounds may
include additional gaps. A valid range with no observations returns a typed
empty frame. The bounds used, source and returned coverage, `CoverageComplete`,
archive checksum, methodology and any source discrepancies are in `attrs`.
`UpdateStatus="NotChecked"` and `LastCheckedAt=None` describe the offline snapshot.

CBI's monetary summary and central bank balance-sheet notes report that
foreign-currency revaluation led to a revision of its end-1402 balance sheet.
CBI reclassified the monetary base using the IMF's MFSMCG (2016) and the
economic-territory principle. The reports present restated values from 1400.
Since 1400, the sight-deposit component has included rial deposits only.
Foreign-currency sight deposits moved to other CBI liabilities.
CBI's Shahrivar note discusses changes in required deposits and presents
adjusted growth as a counterfactual. The archive uses the published
period-end balances. [CBI's Shahrivar growth note](https://www.cbi.ir/page/37355.aspx)

The six report pairs agree on the bundled stocks, including all six Esfand
1404 comparisons. In Mordad 1405, both the workbook and PDF label two
source-side subtotals as nonborrowed reserves. The second matches claims
on banks plus the monetary-policy operations balance, the position labelled
borrowed reserves in the other reports. CBI's intended label is unconfirmed,
so both reserve series remain excluded. The operations line can include
outright purchases of government Islamic securities as well as net repo.
The newly supplied Mordad and Shahrivar PDFs also have different hashes
from the copies used for the monetary aggregates archive. Their prior
monetary-base values were unavailable for a vintage comparison.

### Maintaining the monetary-base archive

1. Download the workbook and statistical PDF for each report from the
   [CBI monetary and banking statistics catalog](https://www.cbi.ir/simplelist/35919.aspx).
   Record the official URLs, SHA-256 of the original files and report period.
   Keep both originals out of the repository and distributions.
2. Read the period-end stock columns in the workbook's `متغیرهای عمده`
   summary and cross-check PDF page 1. Confirm the month, year and thousand
   billion IRR unit. Cross-check currency and deposits against the
   `بانك مركزي` balance sheet and PDF page 3, including the classification
   notes. Use the published stocks directly.
3. Check that the source and use totals agree and reconcile their subtotals.
   Check that currency in circulation equals currency held by the public
   plus currency at banks, that required plus sight deposits equal the
   published deposit total, and that currency in circulation plus deposits
   equals the base. Allow 0.05 trillion IRR per independently rounded term
   (0.15 for a total and two components). Record conflicting sources and
   preserve verified vintages. Leave unverified periods absent.
4. Update `fima/data/cbi_monetary_base.csv` with verified one-decimal stocks
   and LF line endings. Update the JSON's checksum, coverage, provenance
   and source discrepancies. Run the deterministic archive tests and the
   installed-wheel API check with networking disabled. The redistribution
   scope covers normalized figures and provenance. Publisher permission
   for original reports has not been verified.

The per-period `Provenance` entries link to the original CBI Excel and PDF files
and identify the verified cells and pages.
[Farvardin](https://www.cbi.ir/simplelist/35920.aspx),
[Ordibehesht](https://www.cbi.ir/simplelist/35924.aspx),
[Khordad](https://www.cbi.ir/simplelist/35928.aspx),
[Tir](https://www.cbi.ir/simplelist/36726.aspx),
[Mordad](https://www.cbi.ir/simplelist/36730.aspx),
[Shahrivar](https://www.cbi.ir/simplelist/37351.aspx)

## Quarterly GDP

```python
from fima import get_cbi_quarterly_gdp

gdp = get_cbi_quarterly_gdp("1403-Q1", "1404-Q4")
```

The archive covers all 40 quarters from `1395-Q1` through `1404-Q4`.
`start_period` and `end_period` are inclusive Jalali ASCII `YYYY-Qn` strings.
Q1 begins in Farvardin. Each omitted bound defaults to the corresponding
archive endpoint. Results use chronological order and a RangeIndex. Invalid
bounds or archive values raise `ValueError`. Missing archive files raise
`RuntimeError`. A valid range with no observations returns a typed empty frame.

`JalaliQuarter` uses pandas `string`. All 12 value columns use `int64` and
the published display precision of whole billion IRR (`Unit="BillionRials"`).
The nominal columns are at current prices and the real columns at constant
1400 prices. Each amount is a seasonally unadjusted quarterly flow.

| Nominal column | Real column | Production-side measure |
| --- | --- | --- |
| `NominalGDP` | `RealGDP` | GDP at basic prices |
| `NominalGDPExcludingOil` | `RealGDPExcludingOil` | GDP at basic prices excluding oil and gas |
| `NominalAgriculture` | `RealAgriculture` | Gross value added of agriculture, forestry and fishing |
| `NominalOilAndGas` | `RealOilAndGas` | Gross value added of oil and gas |
| `NominalIndustryAndMining` | `RealIndustryAndMining` | Gross value added of CBI's industry and mining group, which includes utilities and construction |
| `NominalServices` | `RealServices` | Gross value added of services |

CBI's metadata identifies SNA 2008, the Quarterly National Accounts Manual
2015 and ISIC Rev. 4. The four groups add to basic-price GDP. Market-price
GDP also incorporates taxes less subsidies on products and is outside this
production series. The 1404 report labels that year preliminary. The archive
contains the published levels from the current-base workbook vintage.
[CBI workbook and metadata](https://www.cbi.ir/page/12297.aspx)

`attrs` contains price and valuation bases, adjustment status, archive
checksum, requested and source coverage, and `MissingPeriods` for quarterly
gaps within the selected bounds. `Sources` records official links, original
file hashes and table locations. `Provenance` maps each returned quarter to
its workbook row and PDF positions. `UpdateStatus="NotChecked"` indicates
that calls read the fixed archive offline.

The two historical PDF tables print GDP and the four sector values for each
quarter. All 400 matching cells agree with the workbook at its displayed
precision. The workbook separately prints GDP excluding oil for every
quarter. Those levels reconcile with the workbook's total GDP and oil and
gas values, and with the historical PDF's rounded totals and oil and gas
values. The preliminary 1404 PDF also prints the non-oil series for all four
quarters of 1404. All 48 comparable quarterly values and 24 annual figures
for 1403–1404 agree with the workbook. The annual figures serve only as
cross-checks. [Historical report](https://www.cbi.ir/page/12104.aspx) ·
[Preliminary 1404 report](https://www.cbi.ir/page/17305.aspx)

### Maintaining the quarterly GDP archive

1. Download the original workbook and statistical PDFs from CBI. Record their
   SHA-256 hashes, official URLs, report vintage and the production table
   locations. Keep the originals out of the repository and distributions.
2. Verify the workbook metadata and production columns for current and
   constant 1400 prices, basic valuation, and unadjusted quarters. Read
   the published cells and compare them with the PDFs at whole-billion
   precision. Check overlapping editions for revisions and record any
   discrepancies with their source locations before changing bundled values.
3. Check that the four sector amounts sum to GDP and that GDP excluding oil
   plus oil and gas sums to GDP for each price basis. Check the underlying
   workbook values before rounding. At published precision allow half a
   billion IRR per rounded term, including the total. For integer values
   this allows residuals of up to two billion and one billion respectively.
4. Update `fima/data/cbi_quarterly_gdp.csv` with verified levels and LF line
   endings. Update the JSON checksum, coverage and provenance, and run the
   archive tests and installed-wheel offline check. The redistribution
   scope covers normalized figures and provenance. Publisher permission
   for original reports has not been verified.

## Open market operations

```python
from fima import get_cbi_open_market_operations

auctions = get_cbi_open_market_operations("1405-06-01", "1405-09-16")
```

The offline archive contains **36 consecutive numbered auctions** from
`1405-01-17` through `1405-09-16`, covering every report listed for that span
in the supplied CBI catalog snapshot. Independent coverage before and after
that span remains unverified. These are auction observations. Days between
auctions are left out. [Official CBI report catalog](https://www.cbi.ir/category/31094.aspx)

`start_date` and `end_date` are inclusive Jalali ASCII `YYYY-MM-DD` auction
dates. Each omitted bound defaults to the corresponding archive endpoint.
The result is chronological with a RangeIndex. Invalid bounds or archive
values raise `ValueError`. Missing files raise `RuntimeError`. Valid dates
with no auctions return a typed empty DataFrame.

| Columns | Dtype | Meaning |
| --- | --- | --- |
| `JalaliDate`, `GregorianDate` | `string`, `datetime64[ns]` | Auction date from the PDF and its Gregorian equivalent |
| `JalaliCatalogDate` | `string` | The date displayed alongside the report link in the CBI catalog |
| `AuctionNumber`, `RepoParticipants` | `int64` | Published auction number and count of participating banks and nonbank credit institutions |
| `OperationType` | `string` | `Repo` or `RepoAndOutrightPurchase`, based on reported executions |
| `SubmittedRepo`, `AcceptedRepo`, `MaturedRepo` | `float64` | Value of submitted orders, accepted orders, and repos that reached maturity. All are flows |
| `OutstandingRepo` | `float64` | Reported unmatured repo balance, a stock |
| `RepoMaturityDays` | `int64` | Published term of the repo in days |
| `MinimumRepoRate`, `MinimumAcceptedRepoRate` | `float64` | The printed minimum repo rate and the separate minimum rate on accepted repos |
| `SubmittedOutrightPurchase`, `AcceptedOutrightPurchase` | `float64` | Separate outright-purchase auction flows |

Amounts use **trillion IRR** and rates use **percentage points**. The first
33 PDFs omit the minimum accepted rate, so those cells are `NaN`. In auctions
34 and 35 the separately printed accepted minimum is lower than the printed
minimum repo rate. Both figures are preserved. For outright purchases, a
zero represents an explicit no-bids statement, and `NaN` represents an
unreported outcome. The only reported outright executions are auctions
24 and 25. Daily standing lending appears in its own report table and is
outside the auction series.
[Auction 24](https://www.cbi.ir/page/36156.aspx) ·
[Auction 25](https://www.cbi.ir/page/36180.aspx) ·
[Auction 34](https://www.cbi.ir/page/37313.aspx) ·
[Auction 35](https://www.cbi.ir/page/37367.aspx)

Ten catalog dates differ from the printed auction date. The catalog field
is unlabeled, so `JalaliCatalogDate` records it as displayed. A distinct
publication date was not established. The archive uses the PDFs' operation
dates for sorting and filtering. [Auction 31](https://www.cbi.ir/page/37004.aspx)

`attrs` contains the source and returned date ranges, any missing auction
numbers, units, checksum and per-auction provenance. `CoverageComplete` is
true when the requested dates are within the verified range and the source
inventory has no missing numbered auctions. It can be true for a range with
no auction dates. `UpdateStatus="NotChecked"` describes the fixed archive.

### Maintaining the OMO archive

1. Save the original CBI catalog and auction PDFs and record their SHA-256
   hashes. Match links, catalog dates, printed operation dates, and auction
   numbers before extracting the results. Keep originals outside the repo.
2. Read the repo results from the first auction table on page 1. Check the
   PDF's rendered digits where right-to-left extraction splits decimals.
   Record the separate outright-purchase result or explicit no-bid statement
   where available. Leave unavailable cells blank. Keep the standing-lending
   table separate. Compare accepted orders with submitted orders and record
   rate discrepancies without substituting values.
3. Update `fima/data/cbi_omo.csv` with verified results and LF line endings.
   Update `fima/data/cbi_omo.json` with the checksum, coverage, original file
   hashes and table locations. Run deterministic tests and the installed-wheel
   check with networking disabled. The redistribution scope covers normalized
   statistics and provenance. Publisher permission for original reports has
   not been verified.

Use ordinary TLS-verified requests at least 21 seconds apart if checking CBI
programmatically. Stop automated retrieval if CBI rejects access and obtain
the files manually.
