# Public-data migration

## Unreleased TSETMC intraday identity

Existing `get_index_last_intraday_data(index)` calls now raise `ValueError`
when TSETMC omits observation identity. By default, every observation must
carry the requested instrument code. Applications that explicitly accept
the provider's all-null identity response can pass the additive keyword-only
argument `allow_unverified_identity=True`. Read the `RuntimeWarning` and
preserve the `Retrieval` attrs separately if your pandas workflow or storage
format drops them. The trading date is source-reported and the result is
unverified. See the [TSETMC examples](tsetmc.md#intraday-index-identity).

## fima 0.14.0 IFB additions

Seven IFB APIs add market-value snapshots/history, selected bond YTM history,
official fitted YTM comparison nodes, report catalogs and market-map snapshots.
Existing signatures and outputs are unchanged. Market-value tables/history use
nullable `Int64` rials; monetary market-map metrics use `Decimal` to preserve
serialized JSON precision without claiming exact underlying rials. Missing
observations remain missing, IFB IDs are strings, and market regimes remain separate.
See the [IFB guide](ifb.md) for exact schemas and source coverage.

## fima 0.10.0 public structured keys

These **breaking output-key corrections** are published in fima 0.10.0. Python
function names and selectors are unchanged; no `raw` parameter or second raw API
is added.

- `get_tsetmc_fund_details()` now returns semantic public keys instead of a raw
  provider dict. All explicit mappings in the TSETMC snapshot table under
  [Funds](#funds) apply: `mfName` -> `FundName`, `regNo` -> `RegistrationNumber`,
  `fixIncome` -> `FundTypeID`, `fundType` -> `ProviderFundTypeCode`, etc. Distinct
  NAV/total concepts and provider type fields remain distinct.
- `stats` -> `Stats`; its five verified record keys become `recordDate` ->
  `UpdateGregorianDate`, `navSub` -> `SubscriptionNAV`, `navRed` -> `RedemptionNAV`,
  `navStat` -> `StatisticalNAV`, `netAsset` -> `TotalNAV`. This also applies to
  nested `Stats` records in `get_tsetmc_funds()` snapshot cells.
- Other explicit detail mappings retain the existing snapshot names:
  `units` -> `Units`; `custodian`/`custodianEN` -> `Custodian`/`CustodianEN`;
  `guarantor`/`guarantorEN` -> `Guarantor`/`GuarantorEN`;
  `manager`/`managerEN` -> `Manager`/`ManagerEN`;
  `investmentManager`/`investmentManagerEN` -> `InvestmentManager`/`InvestmentManagerEN`;
  `marketMaker`/`marketMakerEN` -> `MarketMaker`/`MarketMakerEN`;
  `auditor`/`auditorEN` -> `Auditor`/`AuditorEN`;
  `webSite`/`webSiteEN` -> `WebSite`/`WebSiteEN`;
  `guaranteedEarningRate` -> `GuaranteedEarningRate`;
  `estimatedEarningRate` -> `EstimatedEarningRate`.
- Unverified source fields go inside `ProviderMetadata`, not mechanically
  capitalized top-level fields. This includes `fundProfits`, future fields,
  `unitsSub`, `unitsRed`, `retInvNo`, `insInvNo`, `retInvPercent`, `insInvPercent`,
  `naturalPercent`, `legalPercent`; unknown fields in `Stats` get their own
  record-level `ProviderMetadata`. Values remain intact and are not reinterpreted.
  Snapshot consumers must therefore replace old `FundProfits`/`UnitsSub`/`UnitsRed`/
  investor-field/future-field column access with explicit provenance access when
  needed. For example, `row["ProviderMetadata"]["fundProfits"]`.
- TGJU instrument/market DataFrame attrs rename `page` -> `Page`, `has_more` ->
  `HasMore`. The Python `page=` parameter and pagination behavior are unchanged.

Detail/history scalar types, ISO date strings, numeric registration values,
history ordering, nulls and financial values are preserved. Recognized snapshot
scalar fields retain their existing dtype conversion; metadata remains raw.
Do not assume that `pd.DataFrame(details["Stats"])`
applies snapshot dtype conversion. No duplicate old/wrong aliases are returned.

The only intentional provider-native-key containers are TSETMC fund
`ProviderMetadata`, TGJU `ProviderMetadata`/`ProviderInstrument`, and Funds
`ProviderAssets` source labels (whose values use `Value`/`Weight`). The Options
Greek Series already uses `Delta`, `Gamma`, `Theta`, `Vega`, `Rho`; tuple returns
contain DataFrames or scalars and introduce no provider-key contract.

## Published 0.9.0

These changes are **breaking output contracts** introduced in fima 0.9.0. No
function or public parameter has been renamed. Do not retain old and new columns
in the same frame. Unlisted fields retain their meanings/units.

## TSETMC and Options

| Old public name | New public name | Scope |
| --- | --- | --- |
| ClosePrice | ClosingPrice | Price tables and adjustment input |
| FirstPrice | OpeningPrice | Daily prices and adjustment input |
| MinPrice / MaxPrice | LowPrice / HighPrice | Daily prices and adjustment input |
| AdjustedClosePrice / AdjustedFirstPrice / AdjustedMinPrice / AdjustedMaxPrice | AdjustedClosingPrice / AdjustedOpeningPrice / AdjustedLowPrice / AdjustedHighPrice | Adjusted history |
| NotAdjustedClosePrice | UnadjustedClosingPrice | TSETMC price adjustments |
| TransactionNo / TransactionsNo | TransactionCount | TSETMC daily/company tables and adjustment input |
| Volume / Value | TradeVolume / TradeValue | TSETMC trade/company tables |
| TransitionsNo | TradeNumber | TSETMC intraday sequence, **not a count** |
| SharesNo | NumberOfShares | Shareholder and market-cap tables |
| Name | InstrumentName or ShareholderName | TSETMC instrument or shareholder tables |
| JDate / GDate | JalaliDate / GregorianDate | Columns, indexes, adjustment input |
| Value / MinValue / MaxValue | IndexValue / LowIndexValue / HighIndexValue | TSETMC index tables |
| HourMinute | Time | TSETMC index snapshot |
| Date / Quantity / Volume / Value | JalaliDate / TransactionCount / TradeVolume / TradeValue | Option/underlying daily history |
| Volume-C, Volume-P | CallTransactionCount, PutTransactionCount | Option watch/chain; old volume was actually count |
| Quantity-C, Quantity-P | CallTradeVolume, PutTradeVolume | Option watch/chain; old quantity was contract volume |
| *-C / *-P / *-UA | Call* / Put* / Underlying* | All option watch/chain columns, applying base renames above |
| Name / Type | InstrumentName / OptionType | Vertical option watch |
| UATicker / LastPrice-UA / Type | UnderlyingTicker / UnderlyingLastPrice / OptionType | ticker_info |
| BeginDate / EndDate | BeginJalaliDate / EndJalaliDate, or BeginGregorianDate / EndGregorianDate | Option watch/chain, selected by existing j_date |
| MaturityDate | MaturityJalaliDate | Option ticker_info |

The suffix rule also covers Ticker, InstrumentCode, Status, TradeValue,
NotionalValue, OpenPositions, ClosingPrice, LastPrice, YesterdayPrice, BidPrice,
BidVolume, AskPrice, AskVolume, URL, and optional BSMPrice/Volatility/Greeks/
ImpliedVolatility columns. The underlying-extraction function strips the new
Underlying prefix and returns the same canonical base names.

Jalali date columns/indexes now contain canonical strings instead of jdatetime
objects. Option Gregorian event dates are datetime64[ns] instead of Python date
objects. Time is HH:MM:SS text instead of datetime.time/packed integers.
InstrumentCode columns are pandas string dtype, preserving source leading zeros.
Prices, quantities, share counts, index levels and client fields parse formatted
numbers; integer/float inference is retained rather than forcing every quantity
to nullable integers. Empty known daily-history schemas have numeric columns.
Option ticker_info's initially object-typed financial fields become numeric.
DataFrame RiskFreeRate, Volatility and ImpliedVolatility change from decimal
fractions to percentage points; scalar analytical API units stay decimal.

Behavioral corrections: official client `I` fields map to Retail and `N` to
Institutional; index high/low source mappings are corrected; options map keys
rather than JSON object positions; Mibian receives r_f*100; historical volatility
uses the trailing window in date order with sqrt(252) annualization. Zero
volatility pricing uses discounted intrinsic value, and expiry pricing avoids
undefined divisions. Option history supports either inclusive date bound and
returns ascending dates. Provider zero opening prices remain zero; index and
market-cap calculations are not redefined.

Evidence: official TSETMC [frontend](https://tsetmc.ir/), option/closing/client API
responses inspected during the audit, and [Mibian source](https://github.com/yassinemaaroufi/MibianLib/blob/master/mibian/__init__.py).

### Legacy Options API

The changes above were published in **0.9.0**, not 0.13.0. The options module is
identical in those two release tags. The [options guide](options.md) lists the
current functions, complete watch columns and provider/error behavior.

Published **0.3.1 -> 0.4.0** also changed `ticker_info`: it previously returned
the selected vertical market-watch row and accepted `j_date=True`; it became a
seven-field metadata lookup and lost that parameter. This behavioral/signature
break was not described in the 0.4.0 release notes. It is separate from the
documented 0.9.0 column migration. To obtain the old full-row information with
current column names:

```python
from fima import download_market_watch

watch = download_market_watch(stack="Vertical")
if watch is None:  # Possible in released 0.13.0 on provider/parsing failure.
    raise RuntimeError("Download failed; inspect the printed provider error.")
selected = watch.loc[watch["Ticker"].eq(ticker)].reset_index(drop=True)
```

Here `ticker` is the exact option ticker selected from a current chain. The
current metadata lookup does not contain all the former watch-row fields;
there is no safe rename that invents missing trade/bid/ask information.
The 0.13.1 metadata fix restores the optional `j_date` selector, but retains
the current metadata schema. Published 0.4.0 through 0.13.0 accept only `ticker`.

`download_chain_contracts` also changed its default from `bsm=True` in 0.3.1 to
`False` in 0.4.0. Request `bsm=True` explicitly if old code requires model columns;
this also requires underlying history and risk-free-rate provider access.

For watch/chain code, examples of the exact 0.9.0 mappings are
`Ticker-C` -> `CallTicker`, `Name-C` -> `CallInstrumentName`,
`ClosePrice-C` -> `CallClosingPrice`, `Value-C` -> `CallTradeValue`,
`Ticker-UA` -> `UnderlyingTicker`, `ClosePrice-UA` -> `UnderlyingClosingPrice`.
The same side rule applies to puts. Critically, `Volume-C` ->
`CallTransactionCount`, while `Quantity-C` -> `CallTradeVolume`; daily-history
`Quantity` -> `TransactionCount` and `Volume` -> `TradeVolume`. These labels
are context-dependent and must not be replaced by a global Volume alias.
Jalali dates now contain strings rather than `jdatetime.date` objects; date
comparison code must migrate as well as column indexing.


## Funds

| Old public name | New public name | Scope |
| --- | --- | --- |
| Name / FundType / RegNo | FundName / FundTypeName / RegistrationNumber | Fipiran catalog |
| StatisticalNav | StatisticalNAV | Fipiran catalog; same per-unit statistical NAV concept |
| InceptionDate / UpdateDate | InceptionJalaliDate / UpdateJalaliDate | Fipiran catalog |
| DividendFrequency (Month) | DividendFrequencyMonths | Fipiran catalog |
| Upper5%Stocks / Upper5%Bonds | TopFiveStocks / TopFiveBonds | Allocations/concentration; **five holdings, not five percent** |
| * Weight | *Weight | All allocation/catalog columns, after the TopFive rename |
| Others Weight / Bank CDs Weight | OtherAssetsWeight / DepositWeight | Catalog; deposit subtype is not inferred |
| JDate / Date | JalaliDate | Website NAV / allocation histories |
| Subscription / Redemption / Statistical | SubscriptionNAV / RedemptionNAV / StatisticalNAV | Website histories, always per unit |
| SubscriptionPerUnit / RedemptionPerUnit / StatisticalPerUnit | SubscriptionNAV / RedemptionNAV / StatisticalNAV | Leveraged Mabna |
| CommonSubscriptionPerUnit | OrdinarySubscriptionNAV | Leveraged Mabna |
| SpecialSubscription / SpecialRedemption / SpecialStatistical | PreferredSubscriptionNAV / PreferredRedemptionNAV / PreferredStatisticalNAV | Leveraged Tadbir |
| TotalPrefferedUnits | TotalPreferredUnits | Leveraged Mabna spelling correction |
| TotalNAV | TotalSubscriptionNAV | Ordinary Mabna subscription-basis total (source buy-commission valuation) |
| total_net_asset_value_with_buy_commission_and_discount / total_net_asset_value_with_sell_commission_and_discount | TotalSubscriptionNAV / TotalRedemptionNAV | Leveraged Mabna, where supplied |
| Non-English additional asset columns | ProviderAssets nested mapping | Unknown source labels/values preserved as metadata |

All remaining source snake_case fields in leveraged Mabna frames use PascalCase
formed from the same words. No semantic renaming is inferred for unknown fields.
The legacy Tadbir `Common` remains distinct and its subtype remains unspecified.

TSETMC snapshot renames in 0.9.0 (details were raw then; the 0.10.0 correction
above applies the verified names to ordinary detail/history objects too):

| Source/public old key | New column |
| --- | --- |
| regNo / mfName / mfNameEng | RegistrationNumber / FundName / FundEnglishName |
| name / nameEN | ProviderName / ProviderNameEN |
| fixIncome / fundType / fundSize | FundTypeID / ProviderFundTypeCode / ProviderFundSize |
| recordDate / initiationDate | UpdateGregorianDate / InceptionGregorianDate |
| navSub / navRed / navStat / netAsset | SubscriptionNAV / RedemptionNAV / StatisticalNAV / TotalNAV |
| portfolioFiveBest / portfolioStock / portfolioBond | TopFiveStocksWeight / StocksWeight / BondsWeight |
| portfolioDeposit / portfolioOther / portfolioCash | DepositWeight / OtherAssetsWeight / CashWeight |
| dividentIntervalPeriod | DividendFrequencyMonths |
| day1Return / day7Return / day30Return / day90Return / day180Return / day365Return / dayFirstReturn | DailyReturn / WeeklyReturn / MonthlyReturn / QuarterlyReturn / SemiAnnualReturn / AnnualReturn / ReturnFromInception |

In published 0.9.0, other snapshot keys capitalized their existing initial letter
and nested payload keys stayed raw. The 0.10.0 section supersedes that
fallback for unknown fields and known nested NAV records. The
source group `fixIncome` is not interchangeable with source `fundType` or with
Fipiran identifiers. Type-discovery FundTypeID values are also strings; numeric
and named function arguments remain accepted. Fipiran adds FundTypeID alongside
the mapped display name, and preserves unknown InvestmentType source labels
instead of calling every non-Negotiable value Open-Ended.

Dtypes: website/catalog Jalali dates are strings; TSETMC Gregorian dates are
`datetime64[ns]`; registration/instrument/group/type/SEO IDs are strings. NAVs,
amounts, weights, returns and dividend months parse numeric strings. Dividend
months no longer mix numbers and '-'; zero stays numeric zero. Missing weights
and optional asset values no longer become invented zeros. The provider's
RankLastUpdate timestamps preserve supplied offsets (mixed semantics may require
object dtype); no timezone is invented.

Rayan (including aggregate histories), Noavaran and Nika no longer multiply
per-unit NAV by unit counts. TotalNAV retains the provider's separate aggregate
value. Mabna totals explicitly state subscription/redemption valuation basis.
No cross-provider aggregate valuation equivalence is asserted. Unknown asset
labels and legacy Common NAV subtype are preserved without guessed translations.
Malformed TSETMC fund JSON now includes provider context with either supported
JSON backend; invalid JSON/records are still errors.

NAV evidence includes live Rayan per-share keys, Noavaran
[report](https://sepordeh.ebidar.com/), Nika's [unit-price display](https://atiyeh.mofidfund.com/)
and API, and Mabna [fund reports](https://kianfunds10.ir/). Certificate failures
and redirect/error pages at other fund sites remain provider/environment limits.


## TGJU, IFB, IME and institutions

| Old public name | New public name | Scope |
| --- | --- | --- |
| Name | InstrumentName | TGJU tables, parsed details dict and history attrs |
| Date / JDate | GregorianDate / JalaliDate | TGJU history |
| Open / Low / High / Close | OpeningPrice / LowPrice / HighPrice / ClosingPrice | TGJU snapshots/history (Close only history) |
| Change / ChangePercent | PriceChange / PercentageChange | TGJU snapshots/history |
| UpdateTime (mixed display text) | UpdateLabel | TGJU widget display; new UpdateTime contains only parsed clock times |
| Date / JDate / GDate | JalaliDate / JalaliDate / GregorianDate | IFB and IME calendars |
| Buyer/Seller | TradeSide | IFB sukuk buyer/seller table |
| LastTradedPrice / LastTradedDate / MaturityDate | LastPrice / LastTradeJalaliDate / MaturityJalaliDate | IFB bonds |
| StartDate / EndDate | StartJalaliDate / EndJalaliDate | IFB plans |
| ActivityStartDate / LicenseExpiryDate | ActivityStartJalaliDate / LicenseExpiryJalaliDate | IFB platforms |
| IssueDate / PaymentDate | IssueJalaliDate / PaymentJalaliDate | IFB financing/payment tables |
| EquallyWeightedTotalIndex / EquallyWeightedPriceIndex / PriceIndex / TotalIndex / TotalSukukIndex | IndexValue | IFB index histories; function still identifies the index |
| ClosePrice / FirstPrice / MinPrice / MaxPrice | ClosingPrice / OpeningPrice / LowPrice / HighPrice | IME price tables |
| ContractSize | TradeVolume | IME physical: previously mislabeled source Quantity |
| Quantity / Price / Supply | TradeVolume / ClosingPrice / SupplyVolume | IME export |
| TransactionValue / TotalPrice / Value / TradesValue | TradeValue | IME physical/export/CD/salaf/derivatives as applicable |
| Volume / TradesVolume | TradeVolume | IME CD/salaf/derivatives |
| TotalTransitions | TransactionCount | IME CD/salaf source ZTotTran |
| ClosePriceChangePrice / ClosePricePercentageChange | ClosingPriceChange / ClosingPricePercentageChange | IME CD/salaf |
| ChangeOpenInterest | OpenInterestChange | IME futures/options |
| DeliveryDate / SettlementDate | DeliveryJalaliDate / SettlementJalaliDate | IME physical/export/derivatives |
| DeliveryGDate / DeliveryJDate | DeliveryGregorianDate / DeliveryJalaliDate | IME gold/silver |
| Broker | BrokerName | IME physical; same provider field as export brokerage |
| Producer | ProducerName | IME producer/product tables |
| Name / NationalId | InstitutionName / NationalID | Institutions |

TGJU Gregorian dates change from Python dates to datetime64[ns]; Jalali dates
change from jdatetime objects to canonical strings. Known numeric columns stay
numeric even when empty/all missing; UpdatedAt is pandas datetime and HasSnapshot
is boolean. UpdateLabel keeps incomplete source date labels without guessing a
year. UpdateTime is HH:MM:SS or missing. Raw ProviderMetadata/ProviderInstrument
payloads remain untouched; provider OHLC/change contradictions remain unchanged.

IFB Gregorian index dates change from Python dates to datetime64[ns]; all listed
Jalali event dates become canonical strings. Index levels, last prices and amount
columns are numeric, including Persian digits/separators. YTM and SimpleReturn
change from decimal fractions to percentage points (CouponPercent already uses
points). The scalar risk-free function still returns a decimal rate. TickerID,
NationalID and PhoneNumber are strings. The heterogeneous long display-value
table remains textual; no financial type is guessed for its arbitrary labels.

IME Jalali dates become canonical strings. For physical credit and matched-credit
contracts, the verified Gregorian payment due date is converted to the existing
`SettlementJalaliDate` string. Other physical settlement dates use the existing
Jalali convention. Missing values stay missing, and malformed dates use the
physical report's failed-window and rescue handling.

Other Gregorian date columns become datetime64[ns]. CreateDateTime keeps the
complete pandas timestamp instead of discarding time. Quantities, prices and percentages parse
formatted numbers; ID/ContractID/ContractCode/Code/Symbol are strings. IsActive,
Fipiran IsCompleted and TSETMC Canceled use nullable boolean values (including
explicit false and missing). Institutions' NationalID/SEORegisterNo/CEOMobileNo
are strings, preserving source leading zeros. No source units are converted.

The named physical mapping fixes key-order dependence and the misleading
ContractSize label. Valid empty IME gold/silver CDC responses now return an empty
typed core schema. Gregorian/Jalali conversions, market-cap multiplication and
other raw provider price calculations are not redefined. IME evidence is the
[official physical report](https://www.ime.co.ir/offer-stat.html), current named
JSON records and representative export/derivatives responses.

Unverified provider semantics/coverage remain separate follow-ups: [fund fields #59](https://github.com/hemoboghosian/fima/issues/59) and [IME CDC #62](https://github.com/hemoboghosian/fima/issues/62). Existing provider anomalies remain tracked in #49 (TGJU), #42 (TSETMC funds), #38/#33 (TSETMC history/adjustment validation), and #26/#27/#28 (fund-provider limitations/identity).
