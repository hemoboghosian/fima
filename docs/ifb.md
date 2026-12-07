# IFB data

[API](api.md) | [Data conventions](data-conventions.md) | [Source audit and priorities](ifb-audit.md)

`fima.IFB` retrieves published data from Iran Fara Bourse. Import the functions
from `fima` or `fima.IFB`. Choose the series or report that matches your task.

| Task | Start with |
| --- | --- |
| Market snapshot or market capitalization | [Market map](#metric-selected-market-map-snapshot), [aggregates](#aggregate-snapshots), or [symbol drill-down](#symbol-drill-down) |
| Market capitalization over time | [Official historical market values](#official-historical-market-values) |
| Debt and yields | [Bond YTM by instrument](#historical-bond-ytm), [fitted yield curves](#official-fitted-ytm-curves), or [bond snapshots](#legacy-bond-snapshots-and-rate-proxy) |
| Market indices and sukuk trades | [Index and sukuk histories](#legacy-index-and-sukuk-histories) |
| Official files or financing detail | [Statistical reports](#periodical-statistical-report-catalog) or [financing and crowdfunding catalogs](#legacy-catalogs) |

## Metric-selected market-map snapshot

```python
from fima import get_ifb_market_map

values = get_ifb_market_map()  # metric="market_value"
print(values[["InstrumentID", "Ticker", "Market", "MetricValue", "ClosingPrice"]])
volume = get_ifb_market_map("trade_volume", market="ETF")
selected = get_ifb_market_map("trade_value", ticker="بپاس", market="بازار دوم")
```

`get_ifb_market_map(metric="market_value", ticker=None, market=None) -> pd.DataFrame`
loads the official [market map](https://ifb.ir/DataReporter/MarketMap.aspx), then
POSTs its published `{type:N}` body to `/DataReporter/MarketMap.aspx/getData` in
the same ordinary session. `metric` accepts exactly:

| Metric | Code | `MetricValue` unit / dtype |
| --- | --- | --- |
| `trade_volume` | 1 | Native instrument quantity (shares, units or contracts), nullable `Int64`; not outstanding share count |
| `trade_value` | 2 | Rials, `decimal.Decimal` / object |
| `transaction_count` | 3 | Number of transactions, nullable `Int64`; not instrument count |
| `market_value` | 4 | Instrument market value in rials, `decimal.Decimal` / object; includes debt and funds, not equity-only capitalization |

All ten columns are always present, including for an empty result:

| Column | Source / meaning / dtype |
| --- | --- |
| `InstrumentID` | `id`, IFB website ID as pandas string; **not** TSETMC `insCode` |
| `Ticker` | `label`, exact source ticker, pandas string; can differ between metrics and need not be unique |
| `InstrumentName` | `title`, source instrument name, pandas string |
| `Market` | `market`, source classification, pandas string; not normalized across sources or metrics |
| `MetricValue` | `value`, selected measure with units/types above; missing is `pd.NA`, valid zero remains zero |
| `ClosingPrice` | `close`, closing price in rials, nullable `Int64`; not the last-traded price |
| `ClosingPercentageChange` | `data`, closing-price change in **percentage points**, nullable `Float64`; `2.5` means `2.5%` |
| `EPS` | `eps`, source earnings per instrument unit in rials, signed nullable `Int64`; earnings period/accounting basis is unverified |
| `PE` | `ptoe`, source price/earnings ratio, nullable `Float64`; the page displays zero as `--`, so zero becomes `pd.NA`; negative ratios are retained |
| `DetailURL` | Official `/Instruments.aspx?id=...` link, pandas string |

The source supplies no last price, industry, observation date or quote timestamp.
There is no date filter. `ticker` and `market` are nonempty exact source strings
or `None`, combined with AND and applied locally **after** validating every row.
No match returns a typed empty table; a bad row outside a filter still fails.
Tickers, market labels and names are stripped of surrounding whitespace only.
Distinct IDs with the same ticker are preserved; duplicate IDs fail. No ticker
suffix is removed or used to guess instrument identity.

Monetary `MetricValue` numbers are decoded directly from JSON to `Decimal`,
including scientific notation and fractional serialized amounts. This preserves
the **wire token's precision**, not an assertion of exact underlying integer
rials: IFB may already have rounded floating-point values before serialization.
No binary-float intermediate, rounding, toman conversion, B/M scaling or
substitution from another source is applied. For exact integer market values
with industry/subindustry classification, use
[`get_ifb_symbol_market_values`](#symbol-drill-down).

Source EPS zero is preserved, but is not proof of zero earnings: the source
does not identify its missing-value convention or earnings period. It may differ
from TSETMC estimated EPS. Null financial fields remain missing, negative EPS
and P/E remain negative, and unusual closing changes are not clamped or repaired.
`PE` is retained from IFB rather than recomputed from a different EPS source.

**Coverage:** all records in the selected `d` collection, matching the page's
full table. The chart deliberately uses only its first 100. No pagination,
independent total count or specification of hidden exclusions is published.
A syntactically valid shorter provider list cannot be detected as incomplete
against an unavailable total; the API makes no all-IFB coverage guarantee.
Malformed/truncated JSON, changed envelopes/fields and duplicate IDs fail.
On 2026-11-09, metrics 1–3 initially shared 761 IDs with zero selected measures;
later each returned 750 IDs with nonzero observations. Metric 4 returned 1,177
IDs and 1,176 tickers across 11 classifications, including bonds absent from the
other metrics. These counts are observations, not future expected totals.
Do not combine separate calls into a simultaneous four-metric quotation.

Attrs: `SourceURL`, `EndpointURL`, `Snapshot=True`, `Metric`, `MetricCode`,
`MetricUnit`, `PriceUnit="IRR"`, `EPSUnit="IRRPerInstrumentUnit"`, unfiltered
`SourceRowCount`, `Coverage="SelectedMetricResponse"`, and
`MonetaryPrecision="SerializedJSONNumbers"`. No source timestamp is invented.

Invalid arguments or malformed/changed source schemas raise `ValueError`.
`requests` network, TLS, timeout and HTTP exceptions propagate. A validated
`{"d":[]}` is a valid empty selected collection, distinct from missing/null `d`
or an error HTML page. HTTPS verification stays enabled; requests use finite
timeouts, at most one transient retry, no retry for 403/429/500, and session
cleanup. Page bootstrap is required by the verified sequence; no WAF workaround
or alternate provider is used.

The general SignalR watch and IFB derivatives watch are not new public APIs.
Repeated initial collections, deltas and a same-cursor reconnect were observed,
but authoritative coverage, quote timestamps, deletion and recovery after missed
messages remain follow-up work in
[#129](https://github.com/hemoboghosian/fima/issues/129). Existing
`Options.download_market_watch(market="IFB")`, chain and history functions retain
their contracts. See the [Phase #122 audit](ifb-audit.md#phase-122-market-map-and-watch-investigation--2026-11-09)
for the financial comparisons and provider limitations, and the
[Phase #129 validation](ifb-audit.md#phase-129-signalr-financial-and-lifecycle-validation--2026-11-09)
for the decision to defer a separate watch/order-book API. A transport reconnect
returned a delta, not a fresh snapshot; opening prices were zero even for traded
instruments. Neither observation is silently converted into a financial guarantee.

## Aggregate snapshots

```python
from fima import get_ifb_market_values

industries = get_ifb_market_values()  # group_by="industry"
markets = get_ifb_market_values(group_by="market")
print(industries.head())
print(markets[["Market", "MarketValue", "SymbolCount", "PercentageShare"]])
```

`get_ifb_market_values(group_by="industry")` accepts `"industry"` or `"market"`.
It returns the full source breakdown, including small industries hidden in the
chart's “Other” slice. No snapshot history or historical industry weights are
implied.

| Field | Meaning and type |
| --- | --- |
| `Industry` / `Market` | Provider's Persian classification label, trimmed of surrounding/repeated whitespace; exactly one column according to `group_by` |
| `MarketValue` | Published aggregate value, nullable `Int64`, **rials**, not billions of rials |
| `SymbolCount` | Published number of symbols, nullable `Int64`; not a unique-company count |
| `PercentageShare` | Published contribution in percentage points; `6.24` means `6.24%`; no inferred decimal fraction conversion |

Source GETs: [industry](https://ifb.ir/SepratedByIndustry.aspx) and
[market](https://ifb.ir/DataReporter/GroupByMarket.aspx). The industry URL's
spelling is intentional and follows the official navigation.

Amounts come from full numeric source values, never rounded B/M display labels.
Industry aggregate values come from the full inline data array, verified against
all group headings and constituent counts. Market aggregate values come from
exact HTML title attributes; the final source total row is excluded from the
rows and retained in `attrs["TotalMarketValue"]` / `attrs["TotalSymbolCount"]`.
Reported totals/shares are preserved even when they do not reconcile exactly.

Both universes include debt and investment funds. `MarketValue` is the IFB
measure; it is not uniformly equity-company market capitalization or a verified
free-float-adjusted measure. The industry and market pages publish different
universes: 1,177 versus 1,125 symbols in the 2026-11-08 audit. Do not combine
their totals or treat them as interchangeable denominators.

Snapshot attrs: `SourceURL`, `Snapshot=True`, `Unit="IRR"`,
`ProviderUpdateLabel`. The generic page label has day/month/weekday/time **without
a year** and is not established as a dataset-specific valuation timestamp.
It is preserved as text (or `pd.NA` if absent). No observation date, live-data
freshness guarantee, or date filter is invented.

## Symbol drill-down

```python
from fima import get_ifb_symbol_market_values

symbols = get_ifb_symbol_market_values()
print(symbols[["InstrumentID", "Ticker", "Market", "Industry", "MarketValue"]].head())

# Copy exact labels/tickers from the returned table; Arabic/Persian spelling
# variants are not fuzzy-matched or guessed.
chosen = symbols.iloc[0]
selected = get_ifb_symbol_market_values(
    ticker=chosen["Ticker"], market=chosen["Market"], industry=chosen["Industry"]
)
```

`get_ifb_symbol_market_values(ticker=None, market=None, industry=None)` retrieves
the complete [industry-page](https://ifb.ir/SepratedByIndustry.aspx) constituent
table before filtering. Each selector is an exact nonempty source string; all
supplied selectors combine with AND. No match returns a typed empty DataFrame.
This is a snapshot, not a symbol history or the market-map endpoint's universe.

| Field | Meaning and type |
| --- | --- |
| `InstrumentID` | Public **IFB website ID**, pandas string, leading zeros preserved; not a TSETMC instrument code |
| `Ticker` | Source trading-symbol label, including source suffixes (for example a trailing `1`); text |
| `InstrumentName` | Published security/company description; text |
| `MarketValue` | Exact source symbol value in rials, nullable `Int64` |
| `Market` | Source market segment label; text |
| `Industry` | Source industry label; text |
| `SubIndustry` | Source subindustry label; text; an unpublished blank stays blank |
| `DetailURL` | Official public IFB instrument link identifying this record; text |

Snapshot attrs have the same meanings as above. Values are not reconstructed
from TSETMC prices/shares. There is no historical date selector because this
source does not publish a historical industry constituent table.

## Official historical market values

```python
from fima import get_ifb_market_value_history

# Every observation supplied by all three official CSV archives.
history = get_ifb_market_value_history()
print(history[["JalaliDate", "GregorianDate", "MarketRegime", "TotalMarketValue"]].tail())

# Inclusive local filters applied AFTER obtaining and validating full exports.
month = get_ifb_market_value_history("1405-07-01", "1405-07-30")
gregorian = get_ifb_market_value_history("2026-10-01", "2026-10-31", jalali=False)
```

`get_ifb_market_value_history(start_date=None, end_date=None, *, jalali=True)`
accepts either or both inclusive `YYYY-MM-DD` bounds. `jalali=False` selects
Gregorian **input** dates; both date columns always appear in the result.
An empty filtered window returns the same typed schema.

| Field | Meaning and type |
| --- | --- |
| `JalaliDate` | Source observation date, ASCII `YYYY-MM-DD` text |
| `GregorianDate` | Same date converted to pandas `datetime64[ns]`, no invented time/zone |
| `MarketRegime` | `ColoredBase`, `LetterBase`, or `LegacyBase`, indicating the source classification table |
| `TotalMarketValue` | Published total across the source markets; may be missing even when components exist |
| `FirstMarketValue`, `SecondMarketValue` | Published first/second market values |
| `ModernFinancialInstrumentsMarketValue` | Published modern financial instruments market value (including debt/funds) |
| `YellowBaseMarketValue`, `OrangeBaseMarketValue`, `RedBaseMarketValue` | Separate colored-base values, only in `ColoredBase` |
| `SMEMarketValue` | Export's `SME` field in colored/letter regimes; current HTML calls this market نوآفرین. This does not establish an unchanged historical eligibility universe |
| `ABaseMarketValue`, `BBaseMarketValue`, `JBaseMarketValue` | Separate letter-base A/B/J values, only in `LetterBase` |
| `AuctionBaseMarketValue`, `NegotiatedBaseMarketValue` | Original auction/negotiation base-market values, only in `LegacyBase` |

All value columns are nullable **`Int64` rials**, preserving individual rials
above JavaScript's exact-integer range and missing source values as `pd.NA`.
Columns inapplicable to a regime are missing, never zero. The CSV colored
export's stale `Paye A/B/J` headers are interpreted only after validating the
actual yellow/orange/red HTML grid headings. These series are not spliced into
one purportedly equivalent base-market classification.

The [official source page](https://ifb.ir/DataReporter/GroupByMarket.aspx) exposes
three whole-file CSV downloads through ordinary WebForms exports. The function
uses one session, the page's current hidden state, then all three export buttons;
it does not return the ten-row HTML first page or crawl hundreds of grid pages.
Every displayed first-page date must appear in the corresponding CSV. Headers,
row widths, dates, regime bounds, integer values and duplicate dates are checked.
The completeness boundary is **all records in all three official exports**;
there is no independently verified guarantee that IFB itself has published every
trading day. No absent dates are filled or reconstructed.

Observed archive coverage on 2026-11-08:

| Regime | Source dates | Export records |
| --- | --- | --- |
| `ColoredBase` | 1398-06-25 through 1405-08-17 | 1,783 |
| `LetterBase` | 1395-12-23 through 1398-06-24 | 602 (601 unique dates) |
| `LegacyBase` | 1393-07-14 through 1395-12-22 | 592 |

Exact repeated records are normalized once, with the removed count recorded in
`attrs["DuplicateRowCount"]`; conflicting records on one date raise an error.
The source repeats 1396-08-15 identically, so the audited combined result has
2,976 unique observations. Fourteen early letter-regime total and J-base values
are missing and stay missing. Source totals can differ from summed components
or HTML values by small amounts; the original CSV integers are retained.
The current observation can change during the session; the provider page itself
warns that today's value may vary before 16:00. These are date observations, not
certified final closes.

History attrs: `SourceURL`, `Snapshot=False`, `Unit="IRR"`,
`ExportRowCounts` (per-regime records before filtering/deduplication) and
`DuplicateRowCount`. Counts are provenance for the fetched exports, not the
number of rows in a date-filtered result.

## Errors and provider constraints

- Invalid selectors/bounds and malformed, changed or incomplete schemas raise
  `ValueError`. Missing tables/empty exports that contradict visible source rows
  are failures, not successful empty datasets.
- `requests.RequestException` subclasses propagate for HTTP/network failures.
  Connect/read timeouts are 10/30 seconds; transient 502/503/504 and connect
  failures have at most one retry. 401/403/429 are not retried. Certificate
  verification stays enabled. Sessions close on success and failure.
- There are no import-time requests, cache, browser dependency, alternate
  provider fallback or access-control workaround. If IFB is unreachable, no
  valid snapshot/history is claimed.
- Existing Options APIs remain the route for IFB derivative chains/watches and
  instrument histories. TSETMC symbol capitalization is a separate calculation
  using its closing prices and share counts; it does not replace these IFB totals.

## Historical bond YTM

### Discover historical YTM instruments

`get_ifb_bond_yield_instruments()` lists the official historical YTM selector
in provider order. The DataFrame has two pandas string columns, `Ticker` and
`InstrumentID`. Different IDs can share a ticker. Keep the chosen ID as a
string so any leading zeros are preserved.

```python
from fima import get_ifb_bond_yield_history, get_ifb_bond_yield_instruments

instruments = get_ifb_bond_yield_instruments()
matches = instruments.loc[instruments["Ticker"].eq("اخزا204"), "InstrumentID"]
print(matches.tolist())
instrument_id = matches.item()  # This example expects exactly one match.
history = get_ifb_bond_yield_history("1405-08-01", "1405-08-17", instrument_id=instrument_id)
```

If several IDs match, inspect them and pass the intended ID explicitly. The
catalog covers the historical YTM selector only, which lists a subset of IFB
bonds. A listed instrument may have no observations in your date range.

```python
from fima import get_ifb_bond_yield_history

history = get_ifb_bond_yield_history("1405-07-01", "1405-08-17", ticker="اخزا204")
print(history[["InstrumentID", "LastTradeJalaliDate", "ClosingPrice", "TradeVolume", "YTM"]].tail())

# IFB website ID, distinct from TSETMC's instrument code. Both calendars appear
# in output regardless of the input calendar selected here.
gregorian = get_ifb_bond_yield_history(
    "2026-10-01", "2026-11-08", instrument_id="33029", jalali=False
)

# Inspect all distinct official observations, including explicitly flagged
# contradictions. Default behavior raises on such dates.
archive = get_ifb_bond_yield_history(
    "1402-01-01", "1405-08-17", instrument_id="33029", on_conflict="preserve"
)
print(archive.loc[archive["HasConflictingObservation"]])
```

`get_ifb_bond_yield_history(start_date, end_date, ticker=None, *, instrument_id=None,
jalali=True, on_conflict="raise")` obtains a verified selected instrument's complete
official [YTM history export](https://ifb.ir/YTM.aspx). Both inclusive date bounds
are required, as `YYYY-MM-DD` strings. The source requires explicit dates; no
default one-month window is silently called complete history.

Supply an exact nonempty ticker or string IFB `instrument_id`. If both are
provided, both must identify the same current selector option. Ambiguous names
raise `ValueError` with the candidate IDs. For example, the provider's
`اراد157` label maps to two IDs.
Unknown/unlisted instruments raise an error rather than returning another bond.
This API deliberately does not reconstruct IDs for the all-instrument export,
whose older labels can be absent from the current instrument selector.

| Column | Meaning/type |
| --- | --- |
| `InstrumentID` | Verified public IFB website instrument ID, pandas string |
| `Ticker` | Exact provider instrument label, whitespace trimmed; text |
| `LastTradeJalaliDate` | Published last-trading date, ASCII `YYYY-MM-DD` |
| `LastTradeGregorianDate` | Same date as pandas `datetime64[ns]` |
| `IssueJalaliDate`, `IssueGregorianDate` | Provider issue date in each calendar; missing stays missing |
| `MaturityJalaliDate`, `MaturityGregorianDate` | Provider maturity date in each calendar; missing stays missing |
| `ClosingPrice` | Published historical closing price, numeric **rials per security**; not last-traded or Nelson settlement price |
| `TradeVolume` | Published number of securities traded, nullable `Int64`; zero remains zero |
| `YTM` | Published **effective annual yield to maturity in percentage points**; 43.68 means 43.68%, not 0.4368 |
| `HasConflictingObservation` | Boolean; true for every distinct observation on a conflicting last-trade date |

The date filter applies to the published **last-trading date**, not an inferred
quote timestamp, settlement date or curve-calibration date. Rows are ascending
by that date. Missing numeric values remain missing; source negative/extreme
yields are not silently clamped. The table does not expose historical coupon
rates, simple returns, YTC, accrued interest, clean/dirty classifications or fees.
Do not equate these with YTM or infer them from its magnitude.

The official definition describes effective annual dated-cash-flow discounting:
for a discount treasury, `(face / price) ** (365 / days) - 1`; for a coupon bond,
all dated payments and principal enter the annual cash-flow equation. Independent
source comparisons reproduced a treasury's 43.68% and a coupon bond's 39.93%
against a 23% nominal coupon. These are interpretation checks; fima returns the
provider's historical YTM without recomputing or correcting it. See the
[financial investigation](ifb-audit.md#issue-120-fixed-income-investigation--2026-11-08)
for verified instruments, payment schedules and official definition links.

Retrieval uses one ordinary WebForms session: GET, filter POST with current
hidden fields/cookies, then the full export POST. The source's `.xls` download is
a seven-column HTML table. The API verifies filter state, instrument IDs in
displayed rows, column schemas, date/identity bounds, all visible records and
presence of later records when the grid advertises pagination. It rejects
truncated exports and normal/error HTML substituted for downloads. A confirmed
empty filtered grid returns the typed schema without requesting the misleading
empty export, which the provider serves as a normal page.

Completeness means **all records in the selected official filtered export**,
not proof that IFB publishes every trading day or that the current selector
covers every expired instrument. A broad all-instrument investigation observed
29,663 source records across 784 ticker labels, dated 1401-10-26..1405-08-16.
The source contains exact repeats and conflicting values. Selected treasury
33029 had 456 source records, starting 1403-06-05; coupon 40578 had only one
observed trading date, 1404-10-22. These are observed coverage limits, not fixed
promises or invented daily continuity.

Identical repeated rows are normalized and counted in `attrs["DuplicateRowCount"]`.
With default `on_conflict="raise"`, different source observations for one selected
instrument/date raise `ValueError`. With `"preserve"`, all distinct observations
remain, every affected row is flagged, and `attrs["ConflictingDates"]` lists the
dates. No authoritative revision is chosen and volumes must not be summed across
contradictory records as though they were separate trading sessions.

Other attrs: `SourceURL`, `Snapshot=False`, `PriceUnit="IRR"`,
`YieldUnit="PercentagePoints"`, `VolumeUnit="Securities"`, `ExportRowCount`
(before duplicate normalization). Valid empty windows have zero counts.
Invalid inputs, source validation errors, ambiguous identity, changed schemas,
incomplete exports and default conflicts raise `ValueError`. HTTP/network errors
propagate as `requests.RequestException` subclasses. Connect/read timeouts are
10/30 seconds with at most one transient 502/503/504/connect retry; no access
denial/rate-limit retry or TLS bypass. Importing the API makes no HTTP requests.

Existing `get_all_bonds_without_coupons`, `get_all_bonds_with_coupons` and
`get_risk_free_rate` retain their signatures, source behavior and units. The
scalar risk-free estimate remains decimal and is not redefined as a curve rate.

## Official fitted YTM curves

```python
from fima import get_ifb_yield_curve

curve = get_ifb_yield_curve(category="treasury")
print(curve[["ComparisonLabel", "TenorDays", "YTM"]])
government = get_ifb_yield_curve("government")
nongovernment = get_ifb_yield_curve("nongovernment")
```

`get_ifb_yield_curve(category="treasury")` retrieves all published fitted nodes
for one category from the official [Nelson page](https://ifb.ir/NelsonIndex.aspx).
Categories are exactly `"treasury"`, `"government"`, `"nongovernment"`; there is
no arbitrary date filter. This is a comparison **snapshot**, not daily history.

| Column | Meaning/type |
| --- | --- |
| `CurveCategory` | Requested category, text |
| `ComparisonLabel` | Exact Persian source comparison label, text |
| `ComparisonEnglishLabel` | Exact English source label, including provider spelling, text |
| `TenorDays` | Remaining maturity in days, positive nullable `Int64` |
| `YTM` | Published fitted effective annual YTM in **percentage points**, numeric; null remains missing |

Provider series/node order and unrounded values are retained. For example,
39.93909524597416 means approximately 39.94%, not 3,993.91%. Published negative
values are retained. These are theoretical fitted **yield-to-maturity** nodes,
not individual executed yields, spot rates or forward rates. No interpolation,
curve fitting, parameter estimation or risk-free-rate substitution is performed.

The three source comparisons are `زمان فعلی` / `Corrent Date`, `یک ماه قبل` /
`Last Month Date`, and `شش ماه قبلی` / `Last Six months Date`. These relative labels
do not establish exact calibration dates or a freshness guarantee. No dates are
invented. Counts observed on 2026-11-08 were 37 treasury, 42 government and 53
nongovernment nodes; node counts/tenors can change. All three series must exist
in a nonempty response. Each node's labels, positive integral tenor, unique
tenor within its series and finite numeric-or-null yield are validated.

Requests reproduce the page's ordinary no-body JSON POST to
`HistoricalInstrumentData.asmx/GetITBtNelsonIndex` (treasury),
`GetGovermentNelsonIndex` (government), or `GetNonGovermentNelsonIndex`
(nongovernment). Completeness means every node in that official response, not a
verified archive or all underlying calibration observations. A valid `{"d":[]}`
returns a typed empty table; malformed JSON, missing/partial series, repeated
tenors and changed schemas raise `ValueError`. HTTP/network errors propagate.
The same finite timeouts, bounded retries and TLS verification described above
apply. No requests occur at import.

Attrs: `SourceURL` (exact method), `SourcePageURL`, `Snapshot=True`,
`TenorUnit="Days"`, `YieldUnit="PercentagePoints"`.
Settlement prices, accrued interest, duration/convexity and underlying scatter
observations are excluded: their units and calibration provenance need further
verification in [issue #125](https://github.com/hemoboghosian/fima/issues/125).
Existing bond and scalar risk-free APIs remain unchanged.

## Periodical statistical-report catalog

```python
from fima import get_ifb_periodical_reports

reports = get_ifb_periodical_reports("1405-07-01", "1405-08-17")
print(reports[["ReportID", "Title", "PeriodEndJalaliDate", "UploadJalaliDate", "ExcelURL"]])
annual = get_ifb_periodical_reports(
    "1300-01-01", "1405-08-17", reporting_period="annual"
)
selected = get_ifb_periodical_reports(
    "2026-10-23", "2026-11-08", report_type="trading",
    reporting_period="daily", title="قیمت", breakdown="market", jalali=False,
)
```

Exact signature:
`get_ifb_periodical_reports(start_date, end_date, *, report_type=None,
reporting_period=None, title=None, breakdown=None, jalali=True, max_pages=20)`.
Imports work from both `fima` and `fima.IFB`. This additive API discovers reports;
it does not extract their financial contents or download files automatically.

Both inclusive bounds must be ASCII `YYYY-MM-DD` strings. They select the
**reporting-period end**, not upload/publication date. `jalali=False` selects
Gregorian input; both calendars always appear in output. Explicit windows keep
requests bounded; use separate narrower windows if a query exceeds the page limit.

Optional filters are submitted to the official search form together:

| Parameter | Accepted values and source codes |
| --- | --- |
| `report_type` | `None` = all; `"trading"` = 1 / آمار معاملات; `"descriptive"` = 2 / گزارش آماری توصیفی; `"ranking"` = 5 / رتبه‌بندی |
| `reporting_period` | `None` = all; `"daily"` = 10; `"weekly"` = 20; `"monthly"` = 30; `"annual"` = 40 |
| `title` | `None` or a nonblank string of at most 40 characters; provider title/description search, without local fuzzy matching |
| `breakdown` | `None` or one of `"market"`, `"industry"`, `"symbol"`, `"investor_type"`, `"trade_side"`, `"channel"`, `"broker"`; selects one source checkbox |
| `jalali` | Boolean, default `True` |
| `max_pages` | Integer 1..100, default 20, at 50 records per page **per validation pass**; limit errors never return partial data |

Breakdown meanings are بازار, صنعت, نماد, حقیقی و حقوقی, خرید و فروش,
برخط و ایستگاه, کارگزاری respectively. A report may have several classifications;
the single selected classification must occur among them. Combined-checkbox
AND/OR semantics are not exposed. Source category/classification labels are
preserved in the result, with whitespace trimmed/normalized.

| Column | Meaning/type |
| --- | --- |
| `ReportID` | Official report identifier from its visible file links; pandas string, leading zeros preserved; not an instrument ID or file-version hash |
| `Title` | Published توضیحات title/description; pandas string |
| `ReportType` | Published Persian report-type label; pandas string |
| `ReportingPeriod` | Published daily/weekly/monthly/annual label; pandas string |
| `PeriodEndJalaliDate` | Published منتهی به date, ASCII `YYYY-MM-DD`; pandas string |
| `PeriodEndGregorianDate` | Same date as pandas `datetime64[ns]` |
| `Breakdown` | Full published classification text, not a single inferred market/industry; pandas string |
| `UploadJalaliDate` | Published تاریخ بارگزاری date, ASCII `YYYY-MM-DD`; pandas string |
| `UploadGregorianDate` | Same upload date as pandas `datetime64[ns]` |
| `ExcelURL`, `PDFURL` | Absolute verified-structure HTTPS links **advertised visibly** for that report; pandas string, unavailable formats `pd.NA` |

The catalog supplies no period-start date or exact publication timestamp. A
report uploaded before its nominal period end is preserved: this occurs in
annual reports. Distinct IDs are retained even for matching titles/periods;
neither revision precedence nor immutable file versions are inferred. File URLs
are metadata, not a guarantee that their bytes will remain available or unchanged.
Hidden Word/other links are not advertised as available formats.

Retrieval follows the public [catalog](https://ifb.ir/datareporter/periodicalreport.aspx):
GET, search POST with current hidden fields/cookies and selected 50-row page
size, then only advertised `grdPRs` / `Page$N` links. Every sequential page and
row ordinal, identity, filter state, date/category, header, visible file URL and
pager is validated. Numbered-block pagination is supported. A second complete
search/traversal must reproduce all records, order and pager metadata. Any
detected change fails explicitly; there is no silent truncation, title-based
deduplication, retry loop around changing data, or unrestricted archive crawl.

Completeness means **all pages matching the requested source filter in two
matching bounded traversals**. IFB publishes no independent total-record count
or atomic catalog snapshot; this does not prove every report ever published,
detect changes after retrieval, or guarantee immutable historical files. The
annual filter observed on 2026-11-09 contained all 36 reports, period ends
1388-12-29..1404-12-29. See the [source audit](ifb-audit.md#issue-121-periodical-report-investigation--2026-11-09)
for coverage, downloads and financial checks.

The explicit `.داده ای یافت نشد` grid in both passes returns a typed empty table.
Missing grids/forms/required metadata and provider errors are failures. Invalid
inputs, malformed/changed schemas, duplicate IDs, repeated/missing pages,
changed catalogs and page-limit exhaustion raise `ValueError` with IFB context.
HTTP/network errors propagate as `requests.RequestException` subclasses.
Connect/read timeouts are 30/30 seconds. Connect failures and 502/503/504 have at
most one retry; read failures and 401/403/429 are not retried. Requests are
sequential with a 0.25-second pause before each POST; TLS verification remains on.
Sessions close on success/failure and imports make no requests.

Attrs: `SourceURL`, `Snapshot=True`, `RecordCount`, `PageCount` (zero for empty
results), `ValidationPasses=2`, `FilterDateField="PeriodEndJalaliDate"` and
`Filters` containing `StartJalaliDate`, `EndJalaliDate`, `ReportType`,
`ReportingPeriod`, `Title`, `Breakdown` (English filter selectors, `None` for all).

Four representative visible Excel/PDF pairs were verified as actual XLSX/PDF,
but historical formats and worksheet structures are not uniform. No individual
download helper or generic parser is added in this batch. In particular, report
cells can mix rial scales, quantity units, percentage fractions/points, hidden
sheets, cached formulas and formula errors. Catalog availability must not become
a fabricated financial time series. Further family-specific financial extraction
and revision provenance are tracked in [#127](https://github.com/hemoboghosian/fima/issues/127).

## Legacy bond snapshots and rate proxy

`get_all_bonds_without_coupons(deprecated=True)` and
`get_all_bonds_with_coupons(deprecated=True)` return current source yield tables,
not historical cash-flow schedules. Here `deprecated=True` means **include matured
instruments**; `False` excludes source rows marked matured. It is not a Python
deprecation flag.

Common fields are `Ticker`, `LastPrice` (source rials), `LastTradeJalaliDate`,
`MaturityJalaliDate` and `YTM` (percentage points). Discount bonds additionally
return `SimpleReturn`, also percentage points. Matured yields can be missing.
Non-200 responses/missing tables print and return `None`; connection, parsing
and schema exceptions may propagate. No source error is newly reclassified here.

`get_risk_free_rate()` excludes matured discount bonds, selects tickers containing
`سخاب`/`اخزا`, selects their latest available last-trade date, and returns the
unweighted mean YTM divided by 100. `.30` is a 30% decimal annual proxy; an empty
selection can produce NaN. It is not a tenor-matched risk-free curve and performs
no rate-compounding conversion. See [Options model assumptions](options.md#analytics)
before using it in continuous-discounting calculations.

For selected historical YTM, use the [historical YTM catalog](#discover-historical-ytm-instruments)
to find the exact ticker and IFB instrument ID for the history API.

## Legacy index and sukuk histories

The five `get_ifb_*_index_historical_data()` functions take no arguments and return
`IndexValue`, `GregorianDate`, `JalaliDate`. They respectively select equal-weight
total, equal-weight price, price, total and total-sukuk indices. Source ordering
is retained. Sort dates before analysis. Results contain only published levels
and dates.

`frame.attrs["Retrieval"]["Status"]` is `Success` for a populated response,
`Empty` for a valid empty series, or `Failed` for a request or response failure.
The first four endpoints return the series in `d` (`{"d": []}` when empty).
The total sukuk endpoint wraps the selected first series in `d` (`{"d": [[]]}`
when empty). Successful empty frames retain the three index columns.

A failure returns the legacy columnless frame and emits one `RuntimeWarning`
naming the reader and the failure. Inspect `FailureReason` in the same metadata
for a short reason such as `HTTP 503`, `invalid JSON`, or `invalid index record`.
Market observations remain unknown when retrieval fails.

```python
from fima import get_ifb_total_sukuk_index_historical_data

index_history = get_ifb_total_sukuk_index_historical_data()
retrieval = index_history.attrs["Retrieval"]
if retrieval["Status"] == "Failed":
    print("Retry the index request:", retrieval["FailureReason"])
elif retrieval["Status"] == "Empty":
    print("IFB returned a valid empty series.")
else:
    print(index_history.sort_values("GregorianDate").tail())
```

These diagnostics describe the original request's outcome. Establish historical
archive completeness separately. Preserve missing dates as gaps. Some pandas
transformations, serialization formats and exports may drop `DataFrame.attrs`.

`get_sukuk_daily_trades_based_on_bs()` gives `TradeSide` Buyer/Seller and sector
amounts `Government/CentralBank/Funds/Banks/Others`.
`get_sukuk_daily_trades_based_on_ct()` gives `OpenMarketOperations`,
`GovernmentSubscription`, `Others`. Both return descending `JalaliDate` strings,
take no date filters and retain legacy amount parsing. A universal rial/billion-
rial scale is unverified for these APIs; do not assume counts or scale by magnitude.
Empty/missing/repeated pages can terminate traversal without proving completeness.

## Legacy catalogs

| Function | Selection and output |
| --- | --- |
| `get_all_standard_financing_instruments()` | Ticker, IFB TickerID/DetailURL, IssueVolume, AcceptVolume, ParValue, CouponPercent, issue date and market-making fields |
| `get_all_special_financing_instruments()` | Separate financing universe; nominal coupon type and description instead of an inferred numerical coupon |
| `get_ticker_info(ticker)` | Exact ticker from these catalogs → `(Section/Label/Value text table, payment table)`; payments use PaymentJalaliDate/PaymentAmountPerUnit |
| `get_all_crowdfunding_plans(include_descriptions=True, _max_workers=8)` | Plan/company/NationalID/domain/status/start/end dates; optional extra description downloads can leave missing descriptions |
| `get_all_crowdfunding_platforms()` | Platform/operator/institute, licensing dates, status, phone and domain |

```python
from fima import get_all_standard_financing_instruments, get_ticker_info

instruments = get_all_standard_financing_instruments()
if not instruments.empty:
    selected = instruments.iloc[0]  # Illustrates selection from this catalog only.
    info, payments = get_ticker_info(selected["Ticker"])
    print(info)
    print(payments)
```

Financing ticker ambiguity prints and returns `(None, None)`. Metadata display
values intentionally remain text; payment amounts remain source numeric values
without inferred fees or clean/dirty-price treatment. Payment/catalog pagination
uses legacy stop conditions, not independent completeness validation. Empty
catalogs/payments can lack columns; malformed/network/date errors may propagate.
The platform request uses page size 100 without independently verified pagination.
These contracts differ from the seven newer validated APIs above and from Options
`ticker_info`, which returns option metadata rather than financing payments.
