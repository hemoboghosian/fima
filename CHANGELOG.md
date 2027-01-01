# Changelog

## Unreleased

- Add `get_ime_options_market_watch(*, contract_code=None)` for the official
  IME commodity options board. It reports individual calls and puts, contract
  terms, session trades, open interest, three order levels and source timestamps.
  [Commodity options market watch](docs/ime.md#commodity-options-market-watch)
- Document TSETMC's market-watch migration, the verified bid and ask fields,
  and the data sources used by Fima. [TSETMC market-watch audit](docs/tsetmc.md#market-watch-migration)

## 1.8.0 (2026-12-27)

Five new offline CBI functions add 225 verified observations. The existing
82 monetary aggregate observations bring the combined archive to 307.

- `get_cbi_cpi()` and `get_cbi_ppi()` each provide 68 monthly observations
  from `1400-01` through `1405-08` on base 1400 = 100. Rates retain their
  published values and missing cells. [CBI price indices](docs/cbi.md#consumer-and-producer-price-indices)

- `get_cbi_monetary_base()` provides 13 period-end observations from
  `1404-01` through `1405-06`, with gaps from `1404-07` through `1404-11`.
  The archive records CBI's reclassification and report provenance.
  [CBI monetary base](docs/cbi.md#monetary-base)

- `get_cbi_quarterly_gdp()` provides 40 quarters from `1395-Q1` through
  `1404-Q4`, including GDP, GDP excluding oil and major-sector value added at
  current and constant 1400 basic prices. CBI marks 1404 as preliminary.
  [CBI quarterly GDP](docs/cbi.md#quarterly-gdp)

- `get_cbi_open_market_operations()` provides 36 consecutive numbered
  auctions from `1405-01-17` through `1405-09-16`. Later auctions lie outside
  the verified snapshot. [CBI open market operations](docs/cbi.md#open-market-operations)

- `get_cbi_monetary_aggregates()` includes the 82 previously published
  observations through `1405-06`. Older monthly coverage is sparse.
  [CBI monetary aggregates](docs/cbi.md#historical-snapshot)

The bundled archives are fixed snapshots. Package updates add new verified
observations, and each archive reports its available coverage and provenance.

## 1.7.1 (2026-12-26)

- Add CBI monetary stocks for `1405-01` through `1405-04` and the verified
  `1403-01`, `1403-02`, and `1403-04` comparatives. The offline snapshot now has
  82 observations, including all 18 months from `1404-01` through `1405-06`.
  Provenance records the conflicting
  Khordad and Tir liquidity figures in CBI's monetary developments notes.
  [CBI archive verification](docs/cbi.md#historical-snapshot)

## 1.7.0 (2026-12-24)

- Add `get_ime_cdc_market_watch(*, symbol=None)` for the
  [IME continuous deposit certificate board](docs/ime.md#continuous-deposit-certificate-market-watch).
  Verified coverage includes all 14 currently listed instruments. The snapshot
  includes prices, certificate volume, transaction count, turnover, bid and
  ask levels, and IME's total tradable assets. Install a browser with
  `python -m playwright install chromium` or use installed Chrome or Edge.
- Add `get_ime_futures_market_watch(*, contract_code=None)` for the
  [IME futures board](docs/ime.md#futures-market-watch), with prices, contract
  volume, transaction count, turnover, order-book levels and open interest.
- Both snapshots preserve source timestamps and keep missing observations
  distinct from zero. Each call returns one snapshot. IME gives no guaranteed
  quote delay.

## 1.6.0 (2026-12-23)

- Discover the official IME continuous deposit certificate catalog and download
  daily history through the public statistics browser. The reader reconciles
  paginated XLSX exports with the displayed totals and preserves the GoldCoin
  quotation-unit change. [Setup, data contract and archive recovery](docs/ime.md#continuous-deposit-certificate-history)

## 1.5.0 (2026-12-13)

- Add opt-in `exact_symbol=True` to `get_tgju_history` for canonical TGJU
  symbols verified against their public profiles. The same history validation
  applies, and name and category discovery remain the default.

## 1.4.0

- Bundle 75 verified Central Bank of Iran observations of liquidity, money,
  and quasi-money from 1375-12 through 1405-06. Read the snapshot offline with
  `CBI.get_cbi_monetary_aggregates()`. Dates are Jalali period ends and stocks
  are in trillion Iranian rials. Earlier monthly coverage is sparse.
- Retain coverage gaps, report/vintage provenance, and the existing
  `source_dir` workbook reader and function signature. New observations
  require a package update. No live updater or original reports are shipped.
  [CBI guide and source references](docs/cbi.md#historical-snapshot)

## 1.3.2 (2026-12-07)

- Validate `dEven` against the requested trading session when TSETMC includes it
  in a historical share-count response. When TSETMC omits `dEven`, the snapshot
  relies on the date in the request.
- Reject invalid share counts and unsuccessful HTTP responses. Keep the official
  unadjusted closing price and leave `NumberOfShares` and `MarketCap` missing
  when the share count cannot be verified.

## 1.3.1 (2026-12-07)

- Shorten the Persian README for GitHub and PyPI with install and upgrade
  commands, quick examples, and a direct link to each provider guide.
- Improve provider and public API navigation. Clarify report identifiers,
  financial units, and coverage for current constituents, historically traded
  equities, and Tehran Stock Exchange Database reports.
- Add a Documentation link to the package metadata.

This documentation-only patch preserves runtime behavior, the public API,
and dependencies.

## 1.3.0 (2026-12-07)

### Historical equity discovery

- Add `get_historical_tickers(start_date, end_date, *, tse=True, ifb=True)`
  for ordinary equities observed trading in TSETMC's archive. Coverage
  includes TSE, IFB, IFB Base Market, and IFB SME Market. Using period
  observations reduces survivorship bias in historical research.
- The verified 1395 comparison found 571 ordinary equities across 242
  trading sessions, including 202 codes absent from the current selected
  index constituents returned by `get_tickers()`.
- Preserve exact instrument codes, archive instrument IDs, and archive
  labels. Pass the exact `InstrumentCode` to the existing price and
  market-capitalization history functions.
- The archive covers traded instruments. Suspended and non-trading listed
  instruments require separate listing records. The daily archive has no
  separate `cIsin` field or finer historical board classifications.

## 1.2.0 (2026-12-06)

### Tehran Stock Exchange Database

Import `TSE` from `fima` for daily historical reports published by the Tehran
Stock Exchange Database. History functions take inclusive Jalali date bounds
and return pandas DataFrames with Jalali and Gregorian dates.

| Function | Data |
| --- | --- |
| `get_market_trading` | Historical trading value, volume and execution count for five stock segments |
| `get_market_liquidity` | Individual and institutional gross buy, gross sell and net buy values for ordinary stock trading |
| `get_market_size` | Daily market capitalization, share count and symbol count |
| `get_index_history` | Daily index levels for 12 named TSE indices |
| `get_industries` | Industry codes and Persian labels for the trading report |
| `get_industry_trading` | Daily ordinary stock trading statistics for one industry |
| `get_instruments` | Exact instrument codes and tickers for the ordinary shares and rights report |
| `get_instrument_trading` | Daily ordinary trading statistics for one share or rights instrument |
| `get_regions` | Regional and channel codes and Persian labels |
| `get_regional_trading` | Daily buy and sell values, volumes and execution counts for one regional selector |

Identifiers remain strings and monetary values use unscaled Iranian rials
(IRR). The module preserves source zeros and missing observations, and checks
the number of historical observations against the official table before
returning a series.

Coverage varies by report and selector. The tested brokerage histories were
empty. Fundamentals, additional market cuts and non-daily periods remain
outside the supported reports. [TSE guide](docs/tse.md)

```python
from fima import TSE

trades = TSE.get_market_trading("1405-09-01", "1405-09-11")
```

## 1.1.0

### Fixes

- **Fipiran** queries the ordinary and market-maker fund catalogs and checks
  their advertised counts. Fund and NAV lookup preserve distinct compartments
  and listed instruments. Incomplete responses raise an error, and unpublished
  NAV values remain missing. [Fund guide](docs/funds.md)
- **World Bank** reconciles a valid empty exact lookup with the WDI catalog to
  distinguish an unknown indicator from inconsistent provider metadata.
  **TGJU** history lookup skips unrelated null identifiers while checking the
  requested instrument's identity and ambiguity.
  **CBI** preserves the published Esfand rate and its base-year change note in
  `attrs["BaseYearChangeNotes"]`.

### Retrieval options

- Pass `filings=` to `get_codal_data` to reuse verified filing rows without
  repeating issuer-wide discovery. Fima validates the correction chain and
  records that correction freshness is unverified.
- Use `retrieve_codal_batch` to cap HTTP requests and resume from an in-memory
  checkpoint that retains completed work. Batches stop on throttling or verification
  challenges and honor a usable `Retry-After`. [Codal guide](docs/codal.md)
- Pass inclusive Jalali `start_date` and `end_date` bounds to TSETMC client-type
  history to request only the required trading sessions. Source dates, monetary
  units, and per-date failure diagnostics are preserved. [TSETMC guide](docs/tsetmc.md)

### Compatibility and provider limits

Existing imports, call patterns, and default retrieval ranges remain supported.
The new options on existing functions are keyword-only. Codal still controls
access and verification, and historical NAV coverage depends on the fund
provider. Provider outages and missing observations can still limit coverage.
Codal publication-date filtering and integrated multi-period discovery are
deferred until complete coverage of filings and late corrections can be verified.

## 1.0.0 (2026-12-03)

### TSETMC intraday migration

`get_index_last_intraday_data(index)` now requires a matching instrument code
on every observation by default and raises `ValueError` when the provider
omits identity. To accept an all-null identity response for one source-reported
session, pass `allow_unverified_identity=True`. Keep the `RuntimeWarning` and
the DataFrame's `attrs["Retrieval"]` with the result. The trading date is
source-reported, and the index identity remains unverified. See the
[migration guide](docs/data-migration.md#fima-100-tsetmc-intraday-identity).

### Changes since 0.23.0

- Preserve exact TSETMC constituent instrument codes in `get_tickers` and
  `get_index_companies` when the source includes large integers and missing
  codes. Distinct instruments remain distinct during publisher enrichment and
  constituent history lookup.
- Convert IME physical credit and matched-credit payment due dates from Gregorian
  to the existing `SettlementJalaliDate` column. Preserve source rows and native
  financial values. Invalid settlement dates enter the physical report's bounded
  window rescue.
- Preserve discovery rows in `get_tickers(details=True)` when a ticker matches
  multiple instrument codes across the selected TSE and IFB constituents. Skip
  the publisher lookup, report the ticker and candidate codes, and leave the
  supplementary fields missing. Validate each publisher response before
  assigning any fields, including its display ticker when supplied.
- Resolve exact TSETMC index names to one valid instrument code for history and
  constituent requests. Reject daily observations with missing, invalid or
  contradictory codes and apply the intraday identity policy described above.
- Reject legacy IME gold/silver certificate observations with a missing or
  contradictory contract code, missing or inconsistent trading dates, or a
  trading date outside the inclusive request bounds. Reject repeated
  observations within and across pages while preserving valid empty results
  and source financial values.
- Validate each IME physical trade's source trading date against the inclusive
  window requested. Invalid responses enter bounded rescue. Unresolved windows
  raise in strict mode or produce the existing partial-history warning when
  other windows succeed in non-strict mode.
- Establish the 1.0.0 [public API and compatibility policy](docs/api.md).
  Check all documented import paths, re-export identities, signatures,
  resolved type hints and the Codal exception in the checkout and in a fresh
  wheel. Classify the release as Production/Stable.
- Default `get_tickers(tse=True, ifb=True, details=False)` to both exchanges.
  Existing explicit selections, selected index-constituent endpoints, identifiers,
  schemas and Codal details behavior are preserved. Both markets disabled still
  prints the diagnostic and returns an empty frame without HTTP. The selected
  constituent universe is not an exhaustive instrument master; `details=True`
  adds a potentially expensive metadata request for each ticker.
- Include every tracked public Markdown guide in clean source distributions.
  Validate source/documentation bytes, offline file links, artifact exclusions
  and standalone sdist wheel builds in PR CI and before trusted publishing.
  Runtime wheels retain only the package and required metadata.
- Allow keyword-only `all_ime_export_trades` reuse in
  `get_all_export_producer_products()` without HTTP or input mutation. Catalogs
  describe only supplied observations; the no-argument history download remains.
  Valid empty supplied frames retain `ProducerName`/`Products`; null goods are
  omitted and missing required columns raise an error.
- Require certificate-verified HTTPS for Funds catalog, discovery and history
  requests. Keep the existing HTTPS hostname alternatives and reject redirects
  to HTTP before sending them. Catalog website hosts retain their existing format.
- Scope financial-institution HTTPS system trust to the directory host.
  Importing fima and retrieving institutions leave the application's SSL
  settings untouched. Requests CA overrides and certificate and hostname
  verification still apply.
- Report per-date retrieval outcomes in TSETMC shareholder and client-type
  histories. One warning identifies omissions and DataFrame metadata lists
  the affected trading dates.
- Distinguish successful empty results from source failures in the five legacy
  IFB index histories. Failures warn and retain the columnless empty frame.
- Warn when Options market or stack selectors are unsupported. The watch
  still falls back to `All` or `Horizontal`, respectively. Underlying asset
  discovery applies the market selector only when it downloads a watch.
- Accept an explicit `ticker_instrument_code` in TSETMC intraday trades,
  historical market caps, shareholders and client-type trades. The exact code
  takes precedence over the ticker name. Check provider response identities
  where available before returning data.
- Add `get_cbi_currencies()` to list the separate CBI exchange and ETS
  historical selectors, with base codes, labels and selector denominations.
- Add `get_ifb_bond_yield_instruments()` to list the historical IFB YTM
  selector with exact string IDs. History errors report candidate IDs when a
  ticker is ambiguous and point callers to the catalog.
- Validate IME physical report windows before accepting them as empty. Strict
  downloads raise after failed rescue attempts. Non-strict downloads warn
  when returning partial data and raise when every window fails.
- Reject failed or incomplete legacy IME gold/silver CDC responses by checking
  provider status, totals and pagination. Valid zero-total results keep their
  typed empty schema.
- Raise `NotImplementedError` for Rahkar daily NAV until the source fields'
  financial meanings can be verified. Rahkar asset allocation remains available.
- Raise `ValueError` with candidate details when an exact Fipiran fund name
  matches distinct or insufficiently identified catalog rows. Both daily
  history readers check before contacting a fund website and accept equivalent
  duplicates when the catalog establishes one fund identity.
- Use the full underlying ticker for option metadata and history. Fetch option
  watch and chain analytics by the underlying instrument code when available,
  and reject ambiguous ticker matches and contradictory instrument IDs.
- Reject ambiguous exact TSETMC ticker matches and report the candidate
  instrument codes. Verify each daily price row against the requested code.
  An empty instrument search returns `None` from `get_ticker_historical_data`.
- Add `get_cbi_monetary_aggregates(start_period=None, end_period=None, *,
  source_dir=None)` for validated local CBI XLS reports, inclusive Jalali
  filtering, accounting/revision checks, gap metadata and source provenance.
  No historical observations are bundled; online Excel updates remain unavailable.

## 0.23.0

### New module: Crypto

- Add `get_crypto_coins()`, `get_crypto_tickers()`, `get_crypto_history()`,
  and `get_crypto_global()`, available from both `fima` and `fima.Crypto`.
  CoinPaprika's free, keyless API provides cryptocurrency discovery, current
  aggregated USD market data, historical daily price, market capitalization
  and trailing 24-hour traded value, and global cryptocurrency statistics.
- Identify assets by exact CoinPaprika `CoinID`, since symbols are not unique.
  Source timestamps are preserved in UTC, separately from retrieval time.
  Nullable values remain missing; historical coverage metadata distinguishes
  omitted dates from returned nulls, without filling or recalculating data.
- Free historical requests are limited to the last 365 UTC dates including
  today; availability varies by asset and provider limits. Daily historical
  observations are not OHLCV candles, closing prices or calendar-day turnover.
  Aggregated reference prices are not executable exchange-specific quotations.
- Retain the linked "Powered by CoinPaprika" attribution. The provider's free
  data plan is restricted to personal/non-commercial use; fima's MIT software
  license does not grant commercial or redistribution rights to provider data.
  See the [Crypto guide](docs/crypto.md) for schemas, financial definitions,
  coverage limitations, error handling and provider terms.

## 0.22.0

### New in OECD

- Use `get_oecd_datasets`, `get_oecd_indicators`, and `get_oecd_countries`
  for offline discovery, and `get_oecd_series` for bounded monthly retrieval
  from the official OECD SDMX API. All four functions are available from
  `fima` and `fima.OECD`.
- This experimental MVP supports only seven indicator-country pairs: USA
  ten-year Treasury yields; USA National/all-items/unadjusted COICOP1999 CPI
  index, year-on-year change and month-on-month change; and Canada's separate
  National/all-items/unadjusted COICOP2018 CPI index and two change profiles.
  Other countries, components, frequencies and OECD datasets are unsupported.
- The 14-column series table preserves source values, observation statuses
  and financial definitions. Treasury yields are monthly averages of daily
  annualized yields: 4.06 means 4.06% per annum, with source multiplier zero.
  CPI index levels use 2015=100; inflation changes are source supplied.
  Missing CPI multipliers remain unknown, without rescaling or calculation.
- Metadata retains provenance, source definitions and attribution requirements,
  and distinguishes null values from omitted periods. Delivery is not
  independently counted and observed windows do not establish complete
  histories. Values and source definitions can revise; OECD and contributor
  data rights are separate from fima's software licence. See the
  [OECD guide](docs/oecd.md) for accepted IDs, schemas and required notices.
- Retrieval requires a permitted direct, non-VPN/non-anonymized connection;
  API availability can vary by network. Respect OECD's 60-downloads/hour
  limit across shared-IP users and processes; fima limits each process to
  30 requests/hour, including metadata and failures. Access restrictions and
  rate limits stop retrieval without retries, redirects or alternate routes.
  One controlled direct live run verified USA yields/CPI1999 for January-March
  2024 and Canada CPI2018 for January-March 2026 on 2026-11-29, using nine
  requests. This does not guarantee future availability or broader coverage.

## 0.21.0

### New in WORLD_BANK

- Use `get_world_bank_sources`, `get_world_bank_countries`, and
  `get_world_bank_indicators` to discover the supported World Development
  Indicators (WDI) source, find economies and aggregates, and search indicator
  codes and definitions. `get_world_bank_series` retrieves annual history for
  one indicator across up to 20 geographies. fima calls the official World
  Bank API and reconciles paginated results automatically. An API key and
  manual downloads are unnecessary.
- Retrieval validates source, indicator, geography, and year scope. It
  preserves native financial values, including percentages in percentage
  points, and reports units when supported by provider evidence. Results
  include indicator definitions, observation status and footnotes when
  supplied, and coverage that distinguishes returned nulls from omitted
  years. The World Bank source update date and UTC retrieval time are
  recorded separately.
- Coverage is limited to annual observations from WDI (source 2). Other World
  Bank databases are unsupported. Results reflect the current snapshot, which
  can revise historical observations. Historical publication vintages are
  outside the API's scope. Coverage varies by indicator and geography, and
  units may be missing when provider metadata is uncertain or inconsistent.
  Retrieval depends on the World Bank API's availability. See the
  [World Bank guide](docs/world-bank.md).

## 0.20.0

### New in DAMODARAN

- Use `get_damodaran_datasets` to discover official NYU Stern workbooks and
  `get_damodaran_data` to download country risk premiums, industry betas, and
  industry cost of capital. Industry data covers Global and US markets.
  Discovery includes selected archived editions. A standard installation
  includes `xlrd` for XLS and `openpyxl` for XLSX.
- Retrieval validates the source layout, edition, and revision. It preserves
  published values, financial units, missing values, and edition-specific
  industry classifications. Publisher revision dates and download times are
  recorded separately.
- Coverage is limited to three verified dataset families and selected editions.
  Company-level commercial data and automatic historical industry crosswalks
  are outside the API's scope. New workbook layouts require verification, and
  availability depends on NYU Stern. See the [Damodaran guide](docs/damodaran.md).

## 0.19.1

- A standard `pip install fima` now installs Playwright. The
  `fima[codal-browser]` extra remains available for compatibility. For manual
  CAPTCHA completion, fima prefers installed Google Chrome and falls back to
  Playwright-managed Chromium. If neither browser is available, install Chrome
  or run `python -m playwright install chromium` in the same Python environment.
  See the [CODAL guide](docs/codal.md) for browser setup.
- Reuse validated CODAL report taxonomy for up to ten minutes from the fetch,
  including across fresh Python processes. This reduces unnecessary taxonomy
  requests when resolving Persian report names and keeps category IDs,
  letter-type IDs, and textual filing codes distinct.
- HTTP 429 errors explain CODAL's rate limit and show `Retry-After` when
  provided. Retrieval stops immediately, and a valid `Retry-After` blocks new
  CODAL requests in the same process until the deadline. Browser verification
  cannot bypass this rate limit. Availability depends on CODAL, and completing
  a real CAPTCHA followed by live retrieval remains unverified.

## 0.19.0

- Add `get_codal_data`, `search_codal_filings`, `fetch_codal_report`, and
  `list_codal_report_types` for discovering and downloading supported CODAL
  reports from Python. Use Persian report names such as «گزارش عملکرد ماهانه»,
  «گزارش فعالیت ماهانه», «صورت‌های مالی», «صورت سود و زیان»,
  «صورت وضعیت مالی», and «صورت جریان وجوه نقد». fima resolves CODAL category
  and letter-type IDs and finds report URLs automatically.
- Select filings by issuer and Jalali reporting period, with statement-sheet
  selection for financial reports. Search retains original and corrected
  filings and raises an error if pagination cannot complete. Automatic
  retrieval validates the issuer, period, statement, separate scope, and
  revision history before selecting a report. Supported normalized templates
  preserve exact values, original units and scales, and source provenance
  including SHA-256. See the [CODAL guide](docs/codal.md) for template coverage.
- Pass `interactive=True` to let a person complete a supported CAPTCHA on
  CODAL's own page in a visible browser. Install the optional
  `fima[codal-browser]` extra for Playwright and use installed Google Chrome or
  Playwright Chromium. CAPTCHA completion is manual. HTTP 429 stops retrieval,
  and a valid `Retry-After` blocks further CODAL requests in the same process
  until the deadline.
- Previous live tests verified automatic retrieval, including a successful
  call with `interactive=True` where CODAL did not present a CAPTCHA. Local
  Chrome tests verified the browser handoff and continuation. Completing a
  real CAPTCHA and then retrieving the report remains unverified end to end.
  CODAL availability can vary.

## 0.18.0

- Add offline `get_codal_report` and `get_codal_tables` to read filing metadata
  and extract tables from saved structured CODAL HTML with an embedded
  datasource. Sheet coverage distinguishes loaded sheets from sheets that
  still need their own saved files.
- Add `get_codal_monthly_activity` for the production-and-sales grid in
  one-month manufacturing Monthly Activity Product V3 and V4 filings. Add
  `get_codal_financial_statements` for balance sheets, income statements and
  cash flows from verified six- and twelve-month separate industrial filings.
  Both preserve reported values, units and scales.
- See [the CODAL guide](docs/codal.md) for supported templates and save
  instructions. The maintainer verified browser HTML Only and Complete HTML
  saves for filing 1106536, income statement sheet 1, with 92 normalized
  observations from each format. Automated CODAL access is unavailable in this
  release and remains tracked in [#177](https://github.com/hemoboghosian/fima/issues/177).

## 0.17.1

- Preserve financial schemas across pandas 2 and 3: object-typed option
  moneyness with `pd.NA`, numeric Tadbir allocation values/percentage points,
  and nanosecond IFB/IME dates and timestamps, including empty results. Keep
  financial classifications, values, identities and public APIs unchanged.
- Mitigate Soup Sieve descendant-selector backtracking on provider HTML while
  preserving Python 3.10, extraction scope, financial values and pagination.
  The compatible dependency remains advisory-affected; see docs/security.md.

## 0.17.0

- Add offline `calculate_contract_metrics` for Vertical option watches: quote
  status, absolute/relative bid-ask spread, intrinsic/time value, expiration
  breakeven, multiplier-aware contract premium and volume/open-interest ratio.
  Price bases and missing-value rules are explicit; negative time value is kept.
- Add offline `calculate_expiration_payoff` for Call/Put and Long/Short scenario
  prices, with a required contract multiplier. Separate full-position economic
  payoff, entry premium cash flow and gross profit before costs.
- Validate implied-volatility premiums against European no-dividend bounds and
  independently reprice solutions. Refine rounded/unverified candidates with
  finite numerical budgets, including valid high IV. Invalid/unverified results
  remain missing; eligible zero-volatility boundary premiums return zero IV.
- Preserve unknown watch/chain moneyness as `pd.NA` when underlying last price or
  strike is missing, nonfinite or nonpositive. Valid ITM/ATM/OTM classifications,
  schemas, existing signatures and financial units are retained.
- Document discovery workflows and the intentional corrections to invalid-data
  outcomes. No dividend model is added; existing rate-proxy and historical-
  volatility eligibility conventions remain. Quotes do not guarantee freshness
  or execution. Economic expiration payoff excludes actual settlement mechanics,
  fees, financing, margin, allocation and default.

## 0.16.1

- Complete public API usability guidance for all 85 existing functions. Improve
  82 interfaces through public docstrings and verified annotations, including
  finite Literal choices, corrected boolean hints and accurate optional returns.
  Preserve dynamic identifiers and permissive legacy argument behavior.
- Refresh the primarily Persian README and provider guides with discovery-led
  workflows, financial units, calendar/coverage/error guidance and model
  assumptions. Correct the string-date adjustment example and stale TGJU names.
- Add structural import/signature compatibility and deterministic documentation
  example checks. Public parameters/defaults, return schemas, calculations,
  financial meanings, providers, networking and dependencies remain unchanged.

## 0.16.0

- Add official IMF DataMapper v2 annual WEO dataset/indicator/geographic
  discovery and selected time series. Preserve native units, source identities,
  edition/revision/projection metadata, missing values and explicit coverage;
  document client-side filtering and unknown actual/estimate/projection status.
  Add deterministic contracts, separate live comparisons and IMF usage terms.
  Existing provider behavior and dependencies are unchanged.

## 0.15.0

- Add public KILID area discovery, native monthly toman/USD/18-karat-gold
  listing-price histories, per-metric listing-statistic snapshots and geographic
  comparisons. Validate source identity, period/denomination, units, complete
  published month bounds and comparison rows; preserve source-missing values,
  modeled/imputed classifications, separate reporting periods and contradictory
  metadata. Add deterministic source fixtures, opt-in live numerical comparisons
  and an access/methodology guide. Listing medians are not completed transaction
  prices; public access is not a redistribution license. Existing provider
  behavior and dependencies are unchanged. The maintainer chose to publish the
  public-data client while retaining the documented uncertainty about affirmative
  data-reuse licensing; this is not legal clearance or KILID endorsement.

## 0.14.2

- Make existing IME futures and export histories reject failed date windows,
  malformed responses, inconsistent totals, duplicate observations and invalid
  dates instead of returning partial history as success. Validate futures
  pagination; retain the export provider's working whole-window requests and
  reject truncated reports. Preserve public signatures, native financial fields,
  source-omitted futures metrics, export currency/quantity units and valid empty
  results. Failures now raise chained `RuntimeError`; invalid dates/window sizes
  raise `ValueError`. No new APIs; valid-call signatures, date defaults,
  successful values/dtypes and native financial units remain compatible.

The release also includes documentation-only CDC investigation PR #143;
no CDC runtime API was added. Deferred investigations #139/#62 remain open.
The inherited selective sdist documentation contract remains tracked in #133;
the clean sdist includes the eight explicitly declared guides.

## 0.14.1

- Make existing `get_all_ime_cd_trades` and `get_all_ime_salaf_trades` validate
  complete paginated histories and fail on missing/failed windows. Add optional
  exact `ticker` or `instrument_code` selection after full validation. Preserve
  source rials, instrument quantities, reported percentage zeros, positional
  arguments and date defaults; document nonunique row IDs and CDC limitations.

- Make `get_all_ime_option_trades` reject failed/inconsistent history pages
  instead of returning partial results. Validate totals, identities and trading
  calendars; retain typed empty results. Add keyword-only exact `contract_code`
  selection after full validation. Preserve existing positional arguments,
  financial mappings and date defaults. Document official source overlap,
  historical versus live data and unresolved CDC filters.

Failed HTTP/TLS/timeout requests, malformed responses and incomplete histories
now raise `RuntimeError` with the underlying cause instead of returning partial
data as success. Invalid selectors raise `ValueError`. Existing valid-call
positional arguments, date defaults, public imports and financial units remain
unchanged; the new selectors are optional and keyword-only.

The release includes the IME guide/source audit and the already merged IFB
SignalR validation/deferral documentation (#134), without IFB runtime changes.
CDC investigations #62/#139 and IFB investigations #125/#127/#129 remain open.
The sdist includes the eight guides explicitly listed in `MANIFEST.in`;
the inherited selective offline-documentation limitation remains in #133.

## 0.14.0

- Add `get_ifb_market_map` for full metric-selected IFB snapshot responses,
  with four verified measures, IFB identities/classifications, closing price,
  percentage change and source EPS/P/E. Preserve serialized monetary precision
  with Decimal; document metric-dependent coverage and absent quote timestamps.
  Validate entire responses before exact local filters; keep SignalR/derivative
  follow-up separate and preserve all existing APIs.
- Add `get_ifb_periodical_reports` for bounded IFB report discovery with source filters, string report
  IDs, separate reporting/upload dates and visible Excel/PDF links. Require two
  matching complete traversals; reject incomplete or changing catalogs.

- Add `get_ifb_yield_curve` for official fitted YTM comparison nodes for treasury, government and
  nongovernment, preserving source values, tenor days and relative labels.

- Add `get_ifb_bond_yield_history` for complete filtered historical YTM exports with verified instrument
  selection, explicit date bounds, effective annual percentage-point yields,
  typed empty responses and source conflict handling. Preserve existing bond
  snapshots and the decimal scalar risk-free estimate.

- Add `get_ifb_market_values`, `get_ifb_symbol_market_values` and
  `get_ifb_market_value_history` for verified snapshots and all three
  official historical CSV archives. Preserve exact integer rials, source
  universe/total differences, missing historical values and separate market
  regimes. Validate constituent counts, identities and export schemas; surface
  provider failures. Include a full Data Center audit and an IFB usage guide.

All seven APIs are additive. Existing signatures, provider behavior, dependency
requirements and the decimal scalar risk-free estimate are preserved. Coverage
is bounded to the verified source tables/exports; no missing observations,
calibration dates or whole-market completeness are invented. Fitted curves retain
relative comparison labels. Reports are metadata catalogs, not parsed financial
series. Market-map universes depend on the metric and supply no quote timestamp.
Nelson bond-observation semantics, report-content extraction and SignalR/
derivatives validation remain deferred in #125, #127 and #129 respectively.

## 0.13.2

- Retry transient TGJU GET disconnects and timeouts once using the existing
  two-attempt request budget. Preserve the failing request URL and timeout
  subtype, retry the same history page, and keep incomplete downloads as errors.
  Persistent TGJU/network failures remain errors; a successful live full-history
  download has not been verified from the restricted development environment.

## 0.13.1

Fix independently reproduced options compatibility and error-handling issues
found while investigating a user report. The original application's exact
outage was not reproduced; this release does not claim to resolve that outage.

- Use absolute README documentation links for PyPI and document verified options
  API/schema migrations, current columns, provider failures and the 0.13.1 fixes.
- Parse both compact and slash-separated TSETMC option expiry dates in
  `ticker_info()`, reject unknown option types and surface metadata HTTP errors.
  Restore its optional `j_date` selector on the current metadata output.
- Options market-watch and chain downloads now propagate request, HTTP, JSON,
  schema and analytical failures instead of printing an error and returning
  `None`. Valid empty provider lists return the public empty table schema,
  including requested analytical columns, without fetching unneeded inputs.

## 0.13.0

### Funds coverage and identity

- Substantially improve complete-history coverage for `get_daily_navs()` and
  `get_daily_asset_allocation()`, especially sector funds. In the fixed 516-row
  non-market-maker audit, correct NAV coverage increased from 320 to 389 and
  allocation coverage from 348 to 418; sector coverage increased from 36 to 59
  of 62 known-reachable funds for both histories.
- Correct 18 known wrong-child cases using verified registration, instrument
  identifiers, canonical parent selection and exact numbered legal compartments
  across Tadbir, Rayan and Mabna. Shared tickers do not substitute child histories.
- Preserve Tadbir's published date filters and basket identity across allocation
  pagination, and resolve verified fund-domain migrations without changing the
  raw catalog or weakening target identity and HTTPS checks.
- Check actual published reports instead of refusing entire fund categories;
  support verified legal-name variants and Nika's historical allocation contract
  with disjoint date windows, effective dates and source amounts/weights.

### Compatibility and provider limitations

- Public signatures and documented data contracts remain compatible. Provider
  conflicts, unavailable sources, incompatible periodic reports and incomplete
  history remain explicit failures; no failed page/window is silently omitted.
- Nika supplied no complete allocation history in the 13-fund live validation.
  The known Tadbir NAV and Kian allocation conflicts remain unresolved. Provider
  availability and valid HTTPS certificates are still required; not all funds
  are downloadable. See the [Funds guide](docs/funds.md) and
  [complete audit](https://github.com/hemoboghosian/fima/issues/82#issuecomment-6383302421).

## 0.12.0

### Added

- Extend `fima.CBI` with `get_cbi_inflation_rates()` for complete dynamically
  discovered monthly years and the published annual table, preserving period
  labels, percentage-point values and base-year notes without invented dates.
- Add separate `get_cbi_exchange_rates()` and `get_cbi_ets_rates()` APIs using
  official advanced-search XML exports, latest-day defaults and explicit bounded
  history. Preserve Iranian-rial quote values and foreign denominations; ETS
  combines cash/transfer modes with faithful `BuyRate`/`SellRate` columns.
- Add deterministic/live validation, exports and CBI documentation for units,
  historical rate regimes, source-provided repeated dates and access limitations.
  No calendar filling, rate conversion or daily crawling is performed.

## 0.11.0

### Added

- New public `fima.CBI` module and package-level `get_cbi_policy_rates()` for
  official CBI policy-rate history across every dynamically advertised year.
  Sequential ASP.NET postbacks refresh hidden state; validated semantic headers
  map interbank, repo cut-off, standing lending and standing deposit rates.
- Normalized Jalali/Gregorian dates and numeric percentage-point rates, exact
  deduplication and chronological ordering. Failed years or HTTP-200 CBI access
  rejections raise clear errors rather than returning partial data.
- Deterministic CBI tests, separate live validation, public-import verification
  and a [CBI guide](docs/cbi.md) documenting intermittent provider restrictions.

## 0.10.0

### Breaking public structured keys

- Normalize TSETMC fund-detail keys and nested `Stats` NAV records, sharing
  verified snapshot meanings (`FundName`, `RegistrationNumber`, NAVs, totals,
  returns and type codes). Snapshot `Stats` cells use the same nested keys.
- Preserve unknown/ambiguous fields only inside explicit `ProviderMetadata`,
  including `fundProfits` and unverified investor/unit-subtype fields. Do not
  invent semantics or return duplicate source-key aliases. Detail/history
  scalar values/types and ordering remain unchanged.
- Rename TGJU pagination attrs to `Page`/`HasMore`. Public call parameters and
  pagination behavior are unchanged. Existing explicit TGJU provenance and
  Funds unknown-asset metadata remain documented exceptions.
- See [the complete breaking-key migration](docs/data-migration.md#fima-0100-public-structured-keys).
  The 0.9.0 DataFrame naming, dtype, date, percentage and calculation conventions
  remain in effect.

## 0.9.0

### Breaking public data contracts

This minor release intentionally changes public DataFrame schemas, dtypes,
percentage scales and some calculations. Read the [exhaustive migration
guide](https://github.com/hemoboghosian/fima/blob/v0.9.0/docs/data-migration.md)
before upgrading. Public Python function and parameter names are unchanged.

- Standardize parsed DataFrame columns to PascalCase, Gregorian dates to pandas
  datetime, and Jalali dates to `YYYY-MM-DD` strings.
- Normalize numeric and identifier dtypes, preserving missing values, valid
  zeros and source leading zeros. DataFrame percentages use percentage points;
  analytical scalar rates and volatility retain decimal units.
- Correct TSETMC individual/institutional mappings and index high/low fields.
- Correct Options/IME transaction-count and trade-volume mappings using named
  source fields instead of JSON positions.
- Correct Funds NAV semantics: per-unit NAVs remain separate from total assets
  and explicitly named subscription/redemption valuation totals.
- Correct Mibian risk-free-rate scaling, trailing annualized volatility, and
  zero-volatility/expiry pricing limits.
- Preserve complete IME timestamps and interpret TGJU display-date labels
  without inventing a year or treating dates as clock times.

See [data conventions](docs/data-conventions.md) for units and exceptions.
Unverified fund-provider semantics [#59](https://github.com/hemoboghosian/fima/issues/59)
and IME CDC coverage [#62](https://github.com/hemoboghosian/fima/issues/62)
remain unresolved; no speculative provider corrections are included.

## 0.8.0

### TGJU

- افزودن پنج تابع عمومی برای کشف گروه‌ها و نمادها، آخرین داده‌های بازار،
  تاریخچهٔ روزانه و مشخصات نماد با نام فارسی، انگلیسی یا `Symbol`.
- دریافت داده از نقاط دسترسی عمومی TGJU بدون توکن، با صفحه‌بندی، مهلت محدود،
  بررسی گواهی و حفظ واحدها و داده‌های مفقود؛ بدون وابستگی یا تأیید رسمی TGJU.
- آزمون‌های قطعی مستقل از شبکه، آزمون زندهٔ جداگانه و راهنمای فارسی در
  `docs/tgju.md`.

## 0.7.0

### Added

- `get_tsetmc_funds(fund_type)` returns the public TSETMC fund-group snapshot
  as a DataFrame with original provider columns and row order.
- `get_tsetmc_fund_details(...)` returns the complete fund object, including
  nested histories. Both functions are exported from `fima` and `fima.Funds`.
- TSETMC group selection accepts Persian/English names. The offline
  `get_tsetmc_fund_types()` table makes available names discoverable.
- Fund details can be selected by full fund name, with optional named/numeric
  group restriction. Resolution uses official catalogs, rejects ambiguous or
  missing names and preserves numeric positional and `reg_no=` calls.
- Persian examples document TSETMC identifiers, raw fields, error handling
  and snapshot/history limitations. Existing Funds APIs remain unchanged.

### Provider limitations

- Fund-list and detail dates can disagree, and history order/coverage is not
  guaranteed. The provider returned HTTP 500 for selector 0 and a nonexistent
  registration during investigation; a valid empty list is preserved while
  transport, HTTP and malformed-response errors remain visible.
  Further source investigation is tracked separately in Issue #42.

### Compatibility

- Existing Fipiran/site-based Funds APIs remain unchanged. Numeric TSETMC group
  selectors, positional registration numbers and `reg_no=` remain supported.
- Name lookup checks exact normalized names and rejects ambiguity. Without a
  supplied group it checks all ten known individual catalogs and propagates
  any failed group; supplying `fund_type` narrows the lookup.
- Provider columns, dates, nested values and row order are preserved. No fuzzy
  selection, data imputation, Fipiran identity mapping or TLS bypass is added.

## 0.6.1

### Fixed

- TSETMC adjustment accepts an official zero opening field on traded rows,
  preserving raw/adjusted zero without imputing a price. Closing/reference
  ratio validation and checks for other price fields remain enforced.
- The README's TSETMC explanation is in Persian, with API identifiers and
  formulas preserved and the zero-opening behavior documented.

### Compatibility and provider limitations

- Existing imports, signatures, default raw output, adjustment factors and
  non-price fields remain compatible. Negative/missing/nonfinite opening
  prices and invalid closing/reference ratio inputs still raise `ValueError`.
- Official responses can disagree on opening fields and row coverage; a zero
  opening is preserved without fetching or guessing a replacement. Further
  source investigation is tracked in Issue #38, and economic/event validation
  remains in Issue #33. HTTPS verification stays enabled.

## 0.6.0

### Added

- Optional TSETMC reference-price-based backward adjustment via keyword-only
  `get_ticker_historical_data(..., adjust_prices=True)` and the pure
  `adjust_historical_prices` helper. Raw prices, row order, zero-trade records
  and non-price fields are preserved; adjusted prices keep floating precision
  and anchor at the latest supplied observation.
- Deterministic adjustment/validation tests and a separate live smoke test.
  Invalid references, duplicate dates and instrument mixing raise `ValueError`.
  Empty provider histories return a dataframe with the historical schema.

### Compatibility and provider limitations

- Adjustment is opt-in. Existing positional arguments, raw price/reference
  columns, Jalali index, row order and non-price fields remain compatible.
  The pure helper and download option are available from both `fima.TSETMC`
  and the top-level `fima` package.
- The endpoint is the latest supplied observation. Later reference changes
  can revise earlier adjusted levels; filter raw history before adjustment
  to choose an earlier anchor. The result is not a validated total-return
  series or a guarantee of exact rights/cash-subscription treatment.
- Official chart and pinned-library comparisons were verified for one
  instrument with aligned dates/endpoints. Event classifications and archive
  completeness remain uncertain; broader validation is tracked in Issue #33.
  Provider availability and valid HTTPS certificates remain necessary.

## 0.5.2

### Fixed

- Funds history downloads include market-maker funds with supported public data
  instead of rejecting their category. Rayan market-maker NAVs use the published
  aggregate history rather than an unrelated instrument basket.
- Multi-fund websites resolve the requested fund or compartment using published
  names and tickers instead of assuming basket or portfolio 1.
- Tadbir NAV parsing supports current leveraged-fund series and removes exact
  duplicate chart points while continuing to reject conflicting prices.
  Allocation histories retain additional holdings when the provider supplies them.
- Mabna downloads support current portfolio-specific NAV and allocation reports,
  named response fields, and complete pagination while retaining legacy support.
- Each public history download reuses its catalog lookup and HTTP session.

### Compatibility and provider limitations

- Existing public imports, function signatures, core columns, and provider-specific
  units remain compatible. Additional provider series and holdings appear only
  when supplied. Ambiguous identities and conflicting data raise useful errors.
- Provider availability and valid HTTPS certificates remain necessary. The known
  emacofund.ir certificate hostname mismatch is external; TLS verification remains
  enabled. No guarantee is made that every catalog fund exposes downloadable data.
- Aggregate Rayan market-maker allocation, conflicting Tadbir chart prices, and
  renamed fund identities require separate investigation in Issues #26, #27,
  and #28. Nika allocation and unverified Rahkar providers remain unsupported.

## 0.5.1

### Fixed

- Funds catalog filtering excludes market-maker instrument rows while retaining
  market-maker funds and other funds' legitimate compartments.
- `fima.Funds` wildcard imports and runtime discovery expose the three public
  functions through `__all__` and `__dir__`.
- Funds reload regression checks run in an isolated process so deterministic
  public-alias tests pass regardless of test order.

### Compatibility and provider limitations

- Explicit imports, top-level aliases, and public signatures remain compatible,
  including the existing `_set_website_developers` keyword. Private helpers
  remain accessible explicitly; static IDE completion can vary.
- During release preparation, emacofund.ir NAV requests failed certificate
  hostname verification independently of fima. This external provider/environment
  problem prevents access to that site's data; HTTPS verification remains enabled.

## 0.5.0

### Added

- Public Funds API: `get_all_funds`, `get_daily_navs`, and
  `get_daily_asset_allocation`, available from both `fima` and `fima.Funds`.
- Deterministic regression coverage for provider requests, malformed responses,
  chart alignment, history dates, and current and legacy Rayan allocation data.
  Live provider checks remain separate from deterministic CI.

### Fixed

- Fipiran catalog requests use the provider's POST contract, include market-maker
  funds, and normalize website addresses and optional metadata.
- Funds requests verify HTTPS certificates, follow redirects, and use finite
  timeouts. Selected transient GET errors have a bounded retry; transport and
  provider-response failures raise useful exceptions instead of empty results.
- Tadbir charts use named series and align values by reporting date. Duplicate
  chart dates and repeated allocation pages are rejected.
- Pikad NAV parsing selects named fields instead of depending on JSON key order.
- Mabna NAV requests include history through the current UTC time instead of a
  fixed historical cutoff.
- Rayan allocation parsing supports the current public endpoint and lower-camel
  field names while retaining support for the legacy endpoint and schema.
- Release smoke tests verify imports from the wheel installed in a clean
  environment, including the public Funds exports.

### Compatibility and provider limitations

- Public Funds signatures and output column names are preserved. Network and
  HTTP failures raise `requests.RequestException` subclasses; malformed or empty
  provider data raises `ValueError`. Unsupported providers can raise
  `NotImplementedError`.
- Live data depends on each provider's availability, certificates, and current
  API. Provider outages or site migrations can prevent requests from succeeding.
  HTTPS verification is not disabled to accommodate invalid certificates.
- Nika asset allocation remains unsupported. Current Mabna and Rahkar responses
  could not be validated against a working live site during release preparation;
  no speculative replacement endpoints or response schemas were introduced.

## 0.4.0

- Previous published version; the public Funds API was added afterward.
