# IME market data

[Public API](api.md#fimaime) | [Data conventions](data-conventions.md) | [Source audit](ime-audit.md)

`fima.IME` downloads published Iran Mercantile Exchange reports. Start with a
short, explicit Jalali interval, then use the fields in that report to select
a producer, contract, or instrument. Archive coverage varies by report.

| Need | Report and selector |
| --- | --- |
| Physical or export trades | [Physical trades and producers](#physical-trades-and-producers) or [export history](#futures-and-export-report-histories), then select the exact `ProducerName` |
| Derivatives watches | [Futures market watch](#futures-market-watch) or [commodity options market watch](#commodity-options-market-watch) |
| Derivatives history | [Futures history](#futures-and-export-report-histories) or [option history](#option-contract-history) with an exact `ContractCode` |
| Deposit certificates or parallel salaf | [Daily histories](#certificate-and-standard-parallel-salaf-histories), then select by `Symbol` or `Code` |
| Legacy gold and silver certificates | [Supported CDC selectors and coverage](#legacy-gold-and-silver-cdc) |

## Futures market watch

`get_ime_futures_market_watch(*, contract_code=None)` retrieves the current
[official board](https://cdn.ime.co.ir/) snapshot in a public HTTPS session.
Use the full board to discover exact `ContractCode` values and `ContractID`.

```python
from fima import get_ime_futures_market_watch

watch = get_ime_futures_market_watch()
print(watch[["ContractCode", "LastPrice", "TradeVolume", "OpenInterest", "UpdatedAt"]])
if not watch.empty:
    contract = get_ime_futures_market_watch(contract_code=watch.iloc[0]["ContractCode"])
```

Prices are in Iranian rials per `PriceUnit`. `ContractSize` is the size in
that unit. `OpeningPrice` is the first execution price. Trade and order-book
volumes are contract counts. `TransactionCount` is the number of executions.
`TradeValue` is in rials, converted from the board's thousand-rial amounts.
The response preserves five bid and ask slots, open interest, the provider's
expiry flag, and the dated previous settlement price.

`UpdatedAt` and `OrdersAt` are source timestamps in Asia/Tehran.
`FirstTradeTime` and `LastTradeTime` are the source's local times of day.
The retrieval time in UTC is available as `watch.attrs["retrieved_at"]`.
Unpopulated fields are missing. A row can have an order book or a dated
settlement on a day without a reported execution. The source supplies no
reliable market-status flag or guaranteed quote delay.

Unknown exact codes raise `ValueError`. Transport failures, empty boards and
malformed responses raise `RuntimeError`. Valid-looking omitted contracts
cannot be independently detected because this feed gives no separate row
total.

## Commodity options market watch

`get_ime_options_market_watch(*, contract_code=None)` reads one snapshot from
the public IME options board in a short-lived Chromium session. It returns one
row per call or put. The optional `contract_code` is an exact, case-sensitive
`ContractCode` from the same board. The watch includes the most recent
snapshot the exchange sends, including outside trading hours. For daily
observations, use [option contract history](#option-contract-history).

Use installed Chrome or Edge, or install Playwright Chromium with
`python -m playwright install chromium`. [Official IME board](https://cdn.ime.co.ir/)

```python
from fima import get_ime_options_market_watch

watch = get_ime_options_market_watch()
print(watch[["ContractCode", "OptionType", "CommodityGroup", "StrikePrice",
             "ExpirationJalaliDate", "LastPrice", "TradeVolume", "OpenInterest"]])
contract = get_ime_options_market_watch(contract_code=watch.iloc[0]["ContractCode"])
```

| Fields | Meaning |
| --- | --- |
| `ContractCode`, `ContractID`, `ContractDescription`, `OptionType`, `CommodityGroup` | Published identifiers, description, call or put side, and the board's underlying group code. |
| `StrikePrice`, `ExpirationJalaliDate`, `ExpirationGregorianDate` | Published strike and expiry. The Gregorian column represents the same date as the board's Jalali date. |
| `OpeningPrice`, `HighPrice`, `LowPrice`, `LastPrice` | First, highest, lowest and last execution prices. Premiums, strikes and order prices are in rials per `PriceUnit`. `ContractSize` gives the number of those units per contract. `PriceUnit` retains source codes such as `GoldBar`, `SilverBar` and `CopperCthd`, or `unit` for a fund unit. |
| `TransactionCount`, `TradeVolume`, `TradeValue`, `OpenInterest` | Number of executions, volume in contracts, the published trade value converted from thousand rials to rials, and the board's open positions. |
| `BidPrice1`–`BidPrice3`, `AskPrice1`–`AskPrice3`, `BidVolume1`–`BidVolume3`, `AskVolume1`–`AskVolume3` | The bid and ask prices and quantities in the three slots displayed by IME. |
| `UpdatedAt`, `OrdersAt`, `FirstTradeTime`, `LastTradeTime` | Pair update time and separate leg order time in Asia/Tehran, plus source trade times of day. Retrieval time in UTC is in `watch.attrs["retrieved_at"]`. |

Nulls stay missing and published zeros stay zero. A row can have open
interest without a reported trade. Order slots may be empty after the
session even when an earlier order timestamp remains. IME supplies no
separate instrument total or guaranteed quote delay, so the result covers
the contracts supplied by the board at retrieval time.

Invalid or absent exact codes raise `ValueError`. Browser failures,
unavailable and empty snapshots, and invalid source data raise `RuntimeError`.
[Source verification](ime-audit.md#commodity-options-market-watch-verification)

## Futures and export report histories

```python
get_all_ime_futures_trades(
    only_active=False, start_date=None, end_date=None,
    _chunk_size=100, _offset=0, _timeout=(10, 45),
)
get_all_ime_export_trades(
    start_date=None, end_date=None, _chunk_size=100,
    _offset=40, _timeout=(10, 45),
)
```

Both existing APIs remain available from `fima` and `fima.IME`, with unchanged
positional arguments and financial mappings. Use inclusive Jalali intervals
(`YYYY-MM-DD` or `YYYY/MM/DD`). Missing/earlier start dates clamp to the legacy
floors 1387-01-01 (futures) and 1387-12-01 (export); end defaults to today.
These floors do not establish verified inception or exhaustive archive coverage.
Reversed ranges retain `None`, and valid empty reports retain empty DataFrames.
`_chunk_size` is a nonnegative integer, with zero requesting one day per window;
`_offset` remains unused for compatibility. No current-day finality is implied.

Futures use the [official futures report](https://www.ime.co.ir/fut-report.html).
`only_active` selects currently active contracts, including for historical
requests; it does not reconstruct a point-in-time active universe. Pages must
satisfy the source `total`; duplicate `ContractCode`/`JalaliDate` observations,
changed totals and missing/repeated pages raise. A 10,000-page safety bound
raises rather than truncates. The source has no Gregorian trading-date field
in this report; none is invented.

`TradeVolume` and `OpenInterest` retain source contract counts; `TradeValue`,
`OpeningPrice`, `LastPrice`, `HighPrice`, `LowPrice`, `LastSettlementPrice` and
`TodaySettlementPrice` retain native rials and distinct financial meanings.
Instrument quotation conventions and multipliers are not inferred or converted.
`SettlementPricePercent` and weekly/monthly percentage fields remain reported
values. `OpenInterestChange` retains the raw source value without resolving the
page's ambiguous percentage label. Customer counts and retail/institutional
volumes/values remain separate. The provider legitimately omits some trade,
price and activity metrics: omissions remain absent/NaN, not fabricated zeros.
`ContractCode` is a string; `JalaliDate` and `DeliveryJalaliDate` are canonical
Jalali strings. Delivery date is not the record's trading date.

Exports use the [official export report](https://www.ime.co.ir/export-stat.html).
The established whole-window request is retained because small second-page
requests returned HTTP 500 during the bounded audit. Every window must contain
exactly its reported total; a truncated response raises with advice to request
a smaller interval. There is no speculative pagination fallback or automatic
retry. Export `ID` is a string observation identity, while `Symbol` and
`ProducerName` identify the reported product/producer. Duplicates across windows
are rejected. `JalaliDate` and `DeliveryJalaliDate` remain distinct.

Export `ClosingPrice`/`LowPrice`/`HighPrice`, `SupplyVolume`, `TradeVolume`,
`TradeValue`, `SupplyBasePrice`, `Demand`, `Currency`, `Unit` and `FXRate` retain
their existing source mappings. There is no universal rial, toman, kilogram or
tonne conversion. The quantity `Unit` alone does not establish price quotation
units; do not assume `TradeValue == ClosingPrice * TradeVolume`. Missing FX
rates remain missing. Existing producer wrappers inherit fail-closed download
behavior without changed signatures.

```python
from fima import get_all_ime_futures_trades, get_all_ime_export_trades

futures = get_all_ime_futures_trades(start_date='1404-01-01', end_date='1404-02-01')
exports = get_all_ime_export_trades(start_date='1405-08-16', end_date='1405-08-17')
```

Invalid dates/window sizes raise `ValueError`. HTTP/TLS/timeouts, invalid JSON,
malformed envelopes/required fields, invalid identities/dates/numbers and
incomplete reports raise chained `RuntimeError`, without printing and returning
partial data. Dates and financial parsing are validated before returning.
Completeness is relative to provider totals, not proof of missing trading days,
immutable snapshots or provider-record accuracy. Opt-in comparisons validate
real futures pages and export date windows against complete official responses;
deterministic CI uses synthetic source-shaped records.

## Option contract history

```text
get_all_ime_option_trades(
    option_type='All', only_active=False, start_date=None, end_date=None,
    _chunk_size=100, _offset=0, _timeout=(10, 45), *, contract_code=None,
)
```

Available from `fima` and `fima.IME`. Downloads official daily statistics from
[IME's options statistics page](https://www.ime.co.ir/optionboard.html).
Existing positional arguments and financial mappings are retained.

| Parameter | Meaning |
| --- | --- |
| `option_type` | Exactly `'All'`, `'Call'` or `'Put'`; source-side selection |
| `only_active` | Boolean; source's **currently** active contracts, even for past dates; not a historical point-in-time active universe |
| `start_date`, `end_date` | Inclusive Jalali `YYYY-MM-DD` or `YYYY/MM/DD`; start defaults/clamps to `1395-01-01`, end defaults to yesterday in the local system date |
| `_chunk_size` | Nonnegative integer; window spans this many days plus its inclusive first day; zero requests one day per window |
| `_offset` | Legacy unused argument, retained; pagination always starts at zero |
| `_timeout` | Requests connect/read timeouts, default `(10, 45)` seconds |
| `contract_code` | Optional nonempty exact, case-sensitive `ContractCode`; applied locally **after** all windows pass validation; unknown code returns typed empty schema |

Legacy behavior remains: reversed ranges return `None`; with `only_active=True`
and start today, start becomes yesterday. Explicit end dates are not clamped.
These rules do not establish finalized current-day statistics.

```python
from fima import get_all_ime_option_trades

# Includes active contracts reporting zero trades.
history = get_all_ime_option_trades(
    only_active=True, start_date='1405-08-16', end_date='1405-08-17',
)
contracts = history[['ContractID', 'ContractCode', 'ContractDescription']].drop_duplicates()

# Code observed in the official report; later active status may differ.
gold_option = get_all_ime_option_trades(
    start_date='1405-08-16', end_date='1405-08-17', contract_code='GBAB05C1800',
)
print(gold_option[['JalaliDate', 'LastPrice', 'TradeVolume', 'TradeValue', 'OpenInterest']])
```

Complete returned schema, in source order:

| Columns | Type / meaning |
| --- | --- |
| `ID` | String observation ID; duplicates rejected |
| `ContractID`, `ContractCode` | String official contract identifiers |
| `ContractDescription` | Source description; strike, underlying and multiplier are not inferred |
| `IsActive` | Nullable boolean; active requests reject false/missing flags |
| `TradeVolume`, `TradeValue` | Numeric source contract count and transaction value in rials |
| `HighPrice`, `LowPrice`, `LastPrice`, `OpeningPrice` | Numeric source-quoted rials; opening is first trade, not previous close; no multiplier conversion |
| `OpenInterest` | Numeric reported open contracts |
| `OpenInterestChange` | Raw `ChangeOpenInterest`; page label conflicts with values, so no percentage/count reinterpretation |
| `ActiveCustomers`, `ActiveBrokers`, `CBuy`, `CSell` | Numeric source customer/broker/buyer/seller counts, not quantities |
| `InstitutionalBuyVolume`, `InstitutionalBuyValue`, `InstitutionalSellVolume`, `InstitutionalSellValue` | Institutional contract counts and rial values |
| `RetailBuyVolume`, `RetailBuyValue`, `RetailSellVolume`, `RetailSellValue` | Individual contract counts and rial values |
| `LastSettlementPrice`, `TodaySettlementPrice` | Numeric previous/today settlement in source rials; distinct from last trade and equity closing price |
| `SettlementPricePercent` | Numeric source percentage-point settlement change, unchanged |
| `JalaliDate`, `GregorianDate` | Trading date as ASCII Jalali `YYYY-MM-DD` and normalized `datetime64[ns]`; calendars must agree |
| `DeliveryJalaliDate` | Source `DeliveryDate`, labelled exercise date on this page |
| `CreateDateTime` | Record-creation timestamp with fractional seconds; timezone unspecified; not a live quote timestamp |

Rows sort by trading date ascending; within-date order is unspecified. Valid
empty responses retain schema. Source precision and zero are retained; no toman
conversion, normalized premiums, IV, Greeks, bid/ask or synthetic observations
are added. Cross-underlying premium comparisons require official contract
specifications for quotation units and multipliers.

`ValueError` reports invalid inputs. `RuntimeError` reports HTTP/TLS/timeouts,
invalid JSON/envelopes, missing fields, changing totals, missing/repeated pages,
duplicate identities, conflicting/out-of-range dates or malformed data, with
chained underlying exceptions. Each window requests pages of at most 1,000
records until its reported total is satisfied; short pages do not imply
completion. A 10,000-page bound raises instead of truncating. No automatic retry
loop is added. Requests uses short-lived sessions and TLS verification.
Financial parsing precedes local selection, which cannot hide failed pages.

Completeness is against reported counts, not proof of every historic trading
day or an immutable source snapshot. Missing dates are not filled. Integration
comparisons must be explicitly selected; routine CI uses mocked source records.

## Certificate and standard parallel salaf histories

```text
get_all_ime_cd_trades(
    start_date=None, end_date=None, _chunk_size=100, _offset=30,
    _timeout=(10, 45), *, ticker=None, instrument_code=None,
)
get_all_ime_salaf_trades(
    start_date=None, end_date=None, _chunk_size=100, _offset=30,
    _timeout=(10, 45), *, ticker=None, instrument_code=None,
)
```

These existing APIs use [IME financial transaction statistics](https://www.ime.co.ir/standard-transactions.html),
with certificate market `c=1` or salaf market `c=0`. They do not use the separate
continuous-certificate CDC consumer and do not establish copper/GoldBar CDC
history coverage. See unresolved [#62](https://github.com/hemoboghosian/fima/issues/62)
and [#139](https://github.com/hemoboghosian/fima/issues/139).

Both APIs are exported from `fima` and `fima.IME`. Optional `ticker` matches the
exact, case-sensitive source `Symbol`; `instrument_code` matches exact string
`Code` (source `Namad`, usually ISIN-like). Select at most one. No Persian/Arabic
letter normalization or fuzzy search is performed. Prefer the stable code when
similar/reused display symbols could be ambiguous. Ticker selection returns all
matching codes in the interval; it does not invent a unique identity.

Dates are inclusive Jalali `YYYY-MM-DD` or `YYYY/MM/DD`. Missing or earlier start
clamps to `1394-03-01` for certificates and `1393-05-01` for salaf. These are
legacy request floors, **not verified inception dates or complete-history claims**.
End defaults to today according to the system date. Explicit end dates are not
clamped; reversed ranges retain `None`. Use explicit short intervals by default
in your own programs. `_chunk_size`, `_offset`, `_timeout`, validation/errors,
page bounds and TLS rules follow the options contract above. The source table's
symbol sort (`sort=LVal18AFC`) is used for pagination; within-day output order
remains unspecified. Each market response is fully validated before local
ticker/code selection, even though the website also has server-side selectors.

```python
from fima import get_all_ime_cd_trades, get_all_ime_salaf_trades

saffron = get_all_ime_cd_trades(
    start_date='1405-08-16', end_date='1405-08-17', ticker='زعف0510پ20',
)
print(saffron[['Code', 'JalaliDate', 'ClosingPrice', 'TradeVolume', 'TradeValue']])

# Verified copper salaf instrument; this is not a copper deposit certificate.
copper_salaf = get_all_ime_salaf_trades(
    start_date='1405-08-16', end_date='1405-08-17', instrument_code='IRBKKATD05A7',
)
```

Complete returned schema:

| Column | Type / meaning |
| --- | --- |
| `ID` | Source string `id`; observed repeated `1`, not a unique observation/instrument ID |
| `Code` | Stable string `Namad`, combined with trading date for uniqueness |
| `Symbol`, `Description` | Source ticker and instrument description |
| `JalaliDate`, `GregorianDate` | Trading date as ASCII `YYYY-MM-DD` and normalized `datetime64[ns]`; calendars must agree |
| `ClosingPrice`, `LastPrice` | Numeric source closing and last traded prices, distinct quotations in rials per traded security/certificate |
| `TransactionCount` | Numeric executed transaction count (`ZTotTran`) |
| `TradeVolume` | Numeric traded security/certificate quantity (`QTotTran5J`), not transaction count or universal kg/gram quantity |
| `TradeValue` | Numeric transaction value in rials (`QTotCap`), not nominal outstanding value |
| `LowPrice`, `HighPrice`, `YesterdayPrice` | Numeric minimum/maximum/previous-day source prices, rials |
| `LastPriceChange`, `ClosingPriceChange` | Numeric absolute source changes, rials |
| `LastPricePercentageChange`, `ClosingPricePercentageChange` | Raw source percentage-point changes; observed zeros despite nonzero absolute changes are preserved, not recomputed |

The page explicitly labels **all monetary amounts as rials**. No toman/thousand-
rial conversion is applied. TradeVolume retains instrument-specific units. For
the observed saffron certificate, the specification gives one gram/certificate;
this does not generalize to other certificates or financing instruments. The
statistics handler does not supply certificate size, contract multiplier,
opening price, delivery/expiry dates or underlying weight units: no columns for
these are invented. Closing price need not equal TradeValue/TradeVolume exactly,
and source floating-point serialization limits recoverable precision.

Typed empty results retain all 18 columns, including string `ID`/`Code` and
Gregorian datetime dtype. Missing days are not synthesized. Failed windows and
invalid/missing/duplicate observations now raise instead of silently returning
partial history. Live checks compare actual fields and inclusive dates across
multiple real pages for both categories; a provider HTTP 500 was correctly raised
during investigation and the unchanged comparison passed on a bounded retry.

## Discover contracts and financial instrument codes

```python
from fima import get_all_ime_cd_trades, get_all_ime_option_trades

certificates = get_all_ime_cd_trades("1405-08-16", "1405-08-17")
print(certificates[["Symbol", "Code", "Description"]].drop_duplicates())
if not certificates.empty:
    code = certificates.iloc[0]["Code"]
    selected = get_all_ime_cd_trades("1405-08-16", "1405-08-17", instrument_code=code)

options = get_all_ime_option_trades(start_date="1405-08-16", end_date="1405-08-17")
print(options[["ContractCode", "ContractDescription"]].drop_duplicates())
```

Choose the intended description/identity; the first row here only illustrates
code reuse. `Code` is not row `ID`; ticker can match several codes across history.
For salaf use the same short-report discovery with `get_all_ime_salaf_trades`.
For futures inspect `ContractCode`/description in a short futures report and
filter locally; there is no futures contract selector argument. Report membership
does not establish an exhaustive instrument catalog or contract multiplier.

## Physical trades and producers

`get_all_ime_physical_trades(start_date=None, end_date=None, ...)` takes inclusive
Jalali YYYY-MM-DD or YYYY/MM/DD. Start defaults/clamps to 1385-01-01, end to today,
and future end dates clamp to today. Reversed/empty intervals give an empty,
possibly columnless DataFrame. The floor is not independently verified inception.

Important columns: `GoodsName`, `Symbol`, `ProducerName`, `ClosingPrice` (source
weighted price), low/high prices, supply/demand, `TradeVolume`, `TradeValue`,
`Currency`, `Unit`, trading/delivery/settlement Jalali dates. Quotation, quantity
and value bases can differ, including thousand-rial physical trade-value displays.
Keep native units; do not assume price times volume equals value or that export
and physical quotations share a scale.

`SettlementJalaliDate` is a `YYYY-MM-DD` Jalali string when reported. For the
physical report's `نسیه` (credit) and `نسیه (مچینگ)` (matched credit) contract
types, IME provides the payment due date as Gregorian `YYYY/MM/DD`. The official
offer notices confirm that `2026/12/30` and `2026/12/31` correspond to `1405-10-09`
and `1405-10-10`. Other contract types keep the existing Jalali convention.
Missing source values remain missing. [IME physical offer notices](https://www.ime.co.ir/arze.html)

Internal compatibility controls remain `_chunk_size=30`, `_max_workers=2`,
`_timeout=(20,120)`, `_max_retries=3`, `_strict=True`, `_verbose=False`,
`_rescue_chunk_size=7`. An explicit empty list in the physical result is a
valid empty window. Every source trading date (`date`, returned as `JalaliDate`)
must be a valid Jalali date within that request's inclusive bounds. Delivery and
settlement dates can fall outside those bounds. A missing, malformed or
out-of-window trading date rejects the entire response. Rescue requests use
their own bounds. A malformed settlement date or a credit payment due date
before the row's trading date also rejects the response and enters bounded
rescue. Only validated responses contribute trades. The provider
can still omit in-range observations. Default strict mode raises `RuntimeError`
if any window still fails.
`_strict=False` returns the successful windows with a `RuntimeWarning` if
some windows fail, and raises `RuntimeError` if every window fails.

```python
from fima import (
    get_all_ime_physical_trades, get_all_physical_producer_products,
    get_producer_physical_trades,
)

trades = get_all_ime_physical_trades("1405-07-20", "1405-07-21")
producers = get_all_physical_producer_products(all_ime_physical_trades=trades)
print(producers)
if not producers.empty:
    producer = producers.iloc[0]["ProducerName"]
    selected = get_producer_physical_trades(producer, all_ime_physical_trades=trades)
```

Producer matching is exact. The product aggregator returns `ProducerName` and
sorted distinct `Products` lists; supplied-frame aggregation uses all supplied
rows without applying date arguments. The producer-trades function does apply
inclusive local date bounds to supplied data. Unknown producers print/return empty.

For exports, discover exact `ProducerName` from a short `get_all_ime_export_trades`
result and pass it to `get_producer_export_trades(producer, start_date, end_date)`.
Reuse a bounded export report to discover its producer/product combinations:

```python
from fima import get_all_ime_export_trades, get_all_export_producer_products

export_trades = get_all_ime_export_trades(start_date="1405-08-16", end_date="1405-08-17")
export_catalog = get_all_export_producer_products(all_ime_export_trades=export_trades)
print(export_catalog[["ProducerName", "Products"]])
```

The keyword-only `all_ime_export_trades` parameter uses only those observations,
without downloading again or mutating the frame. This catalog describes only
the supplied interval/filter, not all historical producers or products. Exact
producer names are preserved and sorted; `Products` contains sorted distinct
goods names per producer. Null producers are omitted. For supplied frames,
null goods are omitted and a producer with only null goods has `Products=[]`;
empty strings remain literal names. A typed empty frame with `ProducerName`
and `GoodsName` returns empty `ProducerName`/`Products` columns. Missing required
columns raise `ValueError`, even for empty frames; non-DataFrame input raises
`TypeError`. Goods must be sortable/hashable as in the legacy aggregation.

The existing no-argument `get_all_export_producer_products()` still downloads
default export history from 1387-12-01 to today before grouping. It remains an
expensive catalog call. Download failures and legacy aggregation errors
propagate, including errors from mixed null/text goods and columnless empty
reports. Columnless empty/reversed export results can cause legacy producer
wrappers to raise KeyError/TypeError.

## Continuous deposit certificate market watch

`get_ime_cdc_market_watch(*, symbol=None)` reads one snapshot from the
[official board](https://cdn.ime.co.ir/) in a short-lived Chromium session.
The function checks all returned symbols against the official CDC catalog
before applying an optional exact `symbol` filter.

```bash
python -m playwright install chromium
```

An installed Google Chrome or Microsoft Edge can also provide the browser.

```python
from fima import get_ime_cdc_market_watch

watch = get_ime_cdc_market_watch()
print(watch[["Symbol", "LastPrice", "TradeVolume", "TransactionCount", "UpdatedAt"]])
copper = get_ime_cdc_market_watch(symbol="CopperCthd")
```

Prices are in Iranian rials per certificate, and `TradeValue` is in rials
after converting the board's thousand-rial amounts. The current catalog
provides `CertificateSize` and `CertificateSizeUnit`, including 0.001 coin
per `GoldCoin` certificate. `ContractID` is the published market-watch ID.
The historical API selects instruments by exact `Symbol`.

`TransactionCount` counts executions. `TradeVolume` and the three bid and
ask volume levels count certificates. `TotalTradableAssets` preserves the
exchange figure labeled total tradable assets. Outstanding certificate
totals are unavailable from this source.

`UpdatedAt` and `OrdersAt` are source timestamps in Asia/Tehran.
`FirstTradeTime` and `LastTradeTime` are local times of day. The prior
closing price carries its own settlement date. Missing values and explicit
zeros stay distinct, including for quiet instruments with a populated
book. Use the timestamps to assess freshness. The source supplies no
reliable market-status flag or guaranteed quote delay.

Unknown exact symbols raise `ValueError`. Browser failures, a missing full
snapshot and mismatches with the catalog raise `RuntimeError`.

## Continuous deposit certificate history

The CDC catalog comes from the official IME specifications page.
`get_ime_cdc_instruments()` returns the exact `Symbol`, the provider's
`InstrumentName`, and the current `CertificateSize` and `CertificateSizeUnit`.
These symbols select instruments in IME's continuous certificate statistics.
Use the standard certificate, salaf and futures functions for their respective
markets. [Official CDC symbols](https://ime.co.ir/CDCsymbols.html)

History uses a headless browser. Install its binary once with
`python -m playwright install chromium`, or use an installed Google Chrome or
Microsoft Edge. On Linux, Chromium may also need system libraries. History
launches the browser when called, and catalog discovery uses HTTPS without a
browser. [Playwright browser requirements](https://playwright.dev/python/docs/browsers)

```python
from fima import get_ime_cdc_history, get_ime_cdc_instruments

instruments = get_ime_cdc_instruments()
print(instruments[["Symbol", "InstrumentName"]])

copper = get_ime_cdc_history("CopperCthd", "1405-09-29", "1405-09-30")
print(copper[["JalaliDate", "ClosingPrice", "TradeVolume", "TradeValue"]])
```

Use the exact case of the catalog symbol and inclusive Jalali dates in
`YYYY-MM-DD` or `YYYY/MM/DD` format. Histories are ordered by date and include
`Symbol`, `JalaliDate`, `GregorianDate`, the opening, high, low, last, previous
closing and closing prices, `ClosingPricePercentageChange`, `TradeVolume`,
and `TradeValue`. `PriceCurrency` is IRR. `PriceUnit` and `VolumeUnit` are
certificate, and traded value is in rials. Prices and volumes retain their
published scale. [Official transaction statistics](https://cdc.ime.co.ir/Main/TransactionStatistics)

`CertificateSize` and `CertificateSizeUnit` describe the physical amount
behind the quotation for a row when known. Gold bars use 0.1 g, silver bars
use 1 g, and copper cathodes use 1 kg. GoldCoin uses one whole coin before
`1405-09-14` and 0.001 coin from that date. A price series crossing that date
has a quotation-unit change. Other historical certificate sizes stay missing
where only the current catalog terms are verified. The current catalog terms
are also available in the history frame's attributes. [Contract details](https://cdc.ime.co.ir/Main/ContractDetails) ·
[Updated GoldCoin terms](https://ime.co.ir/GoldC.html)

The site limits the selected range to six months and exports the current page.
Fima uses smaller consecutive date windows, checks the selected tab and dates,
and matches each workbook's dates and financial values to the displayed page.
The total must reconcile across all pages. The numeric identifier in an export
filename is used to check consistency across downloads. The public identifier
is the catalog symbol.

A verified empty interval returns an empty frame. A source row with zero
volume and a carried-forward closing price is kept as reported. Unknown
symbols and invalid dates raise `ValueError`. Browser failures, rejected
filters and stale or incomplete results raise `RuntimeError`. Historical
availability depends on IME's records for that instrument. [CDC coverage investigation](https://github.com/hemoboghosian/fima/issues/139)

### Recover previously empty archive days

1. Stop the archive writer and back up the SQLite database. Use SQLite's backup
   operation or make a copy after all connections close.
2. On a working copy, identify the affected CDC report keys and dates whose
   coverage status is successful with a zero row count. Check that the records
   table actually has no records for each report and day.
3. Use `get_ime_cdc_history` to stage the affected symbol and date ranges.
   Compare the dates, counts and units before importing. Keep empty responses
   distinct from zero-volume rows and failed requests.
4. Merge verified rows using the exact CDC symbol and trading date, and update
   coverage only after the rows are committed. Preserve existing nonempty and
   standard certificate records. Avoid a broad refresh of the live archive
   because an empty fetch can replace previously stored rows.

## Legacy gold and silver CDC

`get_gold_and_silver_cd_trades(contract_type, start_date=None, end_date=None,
_timeout=(10,45))` accepts the legacy selectors `gold_coin_cd`, `gold_bar_cd`
and `silver_bar_cd`, with configured filters `CD1GOC0001`, `CD1GOB0001` and
`CD1SIB0001`, respectively. Current legacy filter coverage and units remain
unverified. [Gold/silver filter investigation](https://github.com/hemoboghosian/fima/issues/62)
· [Current CDC consumer investigation](https://github.com/hemoboghosian/fima/issues/139)

Dates here require Jalali YYYY-MM-DD, unlike other slash-capable IME functions.
Start defaults/clamps to 1401-12-01, end defaults to today, and reversed ranges
return `None`. An unknown `contract_type` raises `KeyError`.

Every observation must supply a `ContractCode` that exactly matches the
configured filter. `ContractID` is carried through when present and has no
verified mapping to the filter. The Jalali `PersianDate` and Gregorian `DT`
must be valid, agree on the source calendar day, and fall within the inclusive
effective trading interval. Delivery dates can fall outside that interval.
Financial values retain their source units.

The reader checks for repeated observations within and across pages, ignoring
the display row number `ROW`. Distinct observations on the same day are
preserved. Every page must report the same `TotalCount` and the final row count
must match it. Request failures, unverifiable observations, repeated
observations and incomplete histories raise `RuntimeError`, including when the
failure occurs on a later page. A successful zero-total response returns the
typed date, volume and value columns. An empty response describes the result
from the tested legacy filter, whose market coverage remains unverified.
Do not substitute copper salaf, futures or standard certificates for CDC history.
