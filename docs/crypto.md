# Cryptocurrency data

`fima.Crypto` provides four functions using only CoinPaprika's free, keyless
HTTPS API. All four are also exported from `fima`. No account, API key, paid
host or alternative provider is used. Importing the module makes no requests.

## Source and rights

Data source: [CoinPaprika](https://coinpaprika.com/developers).
When displaying or using these data, retain the linked credit
**[Powered by CoinPaprika](https://coinpaprika.com)**. Every returned frame has
`Source`, `SourceURL`, `Attribution`, `DataLicense` and UTC `RetrievedAt` attrs.
Retrieval time is separate from source observation/update time.

The [free plan](https://coinpaprika.com/api/pricing) is restricted to
personal/non-commercial use. fima's MIT software license does **not** grant
commercial or redistribution rights to provider data. Follow the
[API terms](https://coinpaprika.com/terms-api); do not redistribute bulk data
or build a competing aggregation service without provider permission.
Tests use synthetic records; no bulk provider observations are packaged.

Limits verified on 2026-11-30: 20,000 requests/month per IP, 10 requests/second,
2,000 ticker assets, one year of daily price history and updates within
10 minutes. Limits can change. Catalogue membership does not guarantee free
ticker/history availability. There is no local quota tracker or persistent
cache: reuse results and avoid rapid polling. Calls may fail at provider limits.

## Functions and columns

```python
from fima import get_crypto_coins, get_crypto_tickers, get_crypto_global

coins = get_crypto_coins(search="bitcoin", active_only=True)
bitcoin = get_crypto_tickers(coin_id="btc-bitcoin")
ethereum = get_crypto_tickers("eth-ethereum")
supported_tickers = get_crypto_tickers()
market = get_crypto_global()
```

### `get_crypto_coins(search: str | None = None, active_only: bool = True)`

Returns the `/coins` catalogue. `search=None` returns all selected records;
a nonempty search matches name/symbol substrings or the exact identifier,
case-insensitively and literally. `active_only=True` selects records whose
source active flag is true; False also includes inactive/unknown flags.
Symbols may repeat: always use `CoinID` for subsequent requests.

| Column (in order) | Type | Source and meaning |
| --- | --- | --- |
| CoinID | string | `id`: provider asset identifier |
| Symbol | string | `symbol`: display symbol, not unique |
| Name | string | `name`: asset name |
| Rank | Int64 | `rank`: provider rank (inactive records may have zero) |
| IsActive | boolean | `is_active`: provider can calculate current price/volume |
| Type | string | `type`: source coin/token classification |

Reference: [coin catalogue](https://docs.coinpaprika.com/api-reference/coins/list-coins).

### `get_crypto_tickers(coin_id: str | None = None)`

`coin_id=None` requests `/tickers`; an exact provider ID requests
`/tickers/{coin_id}` and returns one row. Symbols are never resolved to IDs;
an unknown identifier produces a provider error. IDs are opaque: some have
no hyphen or begin with one. Use the catalogue's exact value.
Requests explicitly use `quotes=USD`.

| Column (in order) | Type | Source and meaning |
| --- | --- | --- |
| CoinID | string | `id`: exact asset identifier |
| Symbol | string | `symbol` |
| Name | string | `name` |
| PriceUSD | Float64 | `quotes.USD.price`: USD per asset unit |
| MarketCapUSD | Float64 | `quotes.USD.market_cap`: provider market capitalization in USD |
| Volume24hUSD | Float64 | `quotes.USD.volume_24h`: 24-hour traded **value** in USD, not coin quantity |
| CirculatingSupply | Float64 | `circulating_supply`, if supplied: asset quantity, never USD |
| LastUpdated | datetime64[ns, UTC] | `last_updated`: source update timestamp converted to UTC |

The [ticker reference](https://docs.coinpaprika.com/api-reference/tickers/get-ticker-for-a-specific-coin)
lists `circulating_supply`, but both directly verified free ticker responses
omitted it. The column remains unknown (`pd.NA`) when absent; IDs with an omitted
field are listed in `MissingCirculatingSupply` attrs. There is no substitution
from total/max supply and no market-cap/price calculation. A future supplied
field maps directly. Required price/cap/volume fields disappearing is a schema
error, whereas explicit null/empty-string values remain missing.

Prices are aggregated reference prices, subject to provider delays, rather
than executable exchange quotes. Source market caps and volumes are preserved,
without recalculation or rounding. `Currency="USD"` attrs apply to monetary
columns; supply is quantity. Fractional-second timestamp precision is retained.

### `get_crypto_history(coin_id: str, start_date: str, end_date: str)`

Both dates are required, strictly Gregorian `YYYY-MM-DD`, and **inclusive** in
UTC. An exact CoinPaprika ID is required. Example using recent completed dates:

```python
from datetime import datetime, timedelta, timezone
from fima import get_crypto_history

end = datetime.now(timezone.utc).date() - timedelta(days=1)
history = get_crypto_history("btc-bitcoin", (end - timedelta(days=6)).isoformat(), end.isoformat())
print(history.attrs["Coverage"])
```

| Column (in order) | Type | Source and meaning |
| --- | --- | --- |
| CoinID | string | Exact requested identifier; the historical payload has no asset ID |
| Timestamp | datetime64[ns, UTC] | `timestamp`: source observation instant, retained rather than relabeled |
| PriceUSD | Float64 | `price`: observed USD reference price |
| MarketCapUSD | Float64 | `market_cap`: observed source capitalization in USD |
| Volume24hUSD | Float64 | `volume_24h`: observed trailing 24-hour traded value in USD |

The [historical ticks endpoint](https://docs.coinpaprika.com/api-reference/tickers/get-historical-ticks-for-a-specific-coin)
is requested with `interval=24h`, `quote=usd`, `limit=1000`. These are daily
observations, **not OHLCV candles**, closing prices or calendar-day turnover.
No prices/caps are derived. The observed API end boundary was exclusive;
fima requests the next midnight for completed end dates (current UTC instant
for today). It validates the returned interval and never silently crops data.

The adapter conservatively accepts the last **365 UTC dates including today**
(today minus 364 days through today). This stays within the documented one-year
free coverage without requesting an older partial boundary day. Older/future
dates and reversed ranges raise `ValueError` before HTTP; ranges are never
silently shortened. Provider enforcement can still return HTTP 402. Today's
observation can be absent or provisional. No coverage before an asset's first
observation is promised.

`Coverage` attrs expose `StartDate`, `EndDate`, `EarliestAcceptedDate`,
`ReturnedDates`, `MissingDates`, `NullDates`, `Status` and `Warnings`:

- A successful empty array returns the typed empty frame and `Status="NoData"`.
- Omitted UTC dates remain absent and produce `Status="Incomplete"` with a
  metadata warning. Gaps may reflect asset inception, source gaps or provider
  coverage; the adapter cannot determine which. Even edge gaps are reported.
- Explicit null values retain their rows and appear in `NullDates`. A `Complete`
  status means all requested dates were returned, not all metrics are non-null
  or independently verified. Always inspect both missing and null dates.
- Duplicate timestamps, multiple observations in a UTC day and out-of-range
  observations raise `RuntimeError`. No resampling, filling or deduplication.

`Interval="24h"` and `Currency="USD"` attrs describe the request. The result
limit exceeds the whole accepted range, so pagination/truncation is unnecessary.

### `get_crypto_global()`

No parameters; returns one row from `/global`.

| Column (in order) | Type | Source and meaning |
| --- | --- | --- |
| TotalMarketCapUSD | Float64 | `market_cap_usd`: source sum of cryptocurrency market caps |
| TotalVolume24hUSD | Float64 | `volume_24h_usd`: source sum of cryptocurrency 24-hour traded values |
| BitcoinDominancePercent | Float64 | `bitcoin_dominance_percentage`: Bitcoin cap as percentage of source total; 56 means 56% |
| ActiveCryptocurrencies | Int64 | `cryptocurrencies_number`: source count with up-to-date prices, not total catalogue size |

These are [CoinPaprika aggregates](https://docs.coinpaprika.com/api-reference/global/get-market-overview-data),
not independently established totals across every worldwide venue. Source
`last_updated` is Unix **seconds** and is preserved as UTC `SourceLastUpdated`
attrs (None when source-null), separate from `RetrievedAt`. No metrics are invented.

## Missing data and errors

Strings, integer counts, booleans and financial numbers use pandas nullable
`string`, `Int64`, `boolean` and `Float64` dtypes. Explicit JSON nulls and the
documented empty-string missing markers become `pd.NA`/`NaT`; valid zeros stay
zero. Nonmissing malformed values and nonfinite/negative quantities fail.
USD numeric values are retained at normal pandas Float64 precision, without
unit conversion or deliberate rounding. Output order is fixed by the tables.
History is sorted by timestamp; catalogue/tickers retain source order. Duplicate
CoinIDs are errors even if filtering would have hidden them.

`ValueError` identifies invalid user arguments and unsupported history windows.
`RuntimeError` identifies transport/provider/schema errors. HTTP 400/401/403/404
are failures, not empty data. HTTP 402 reports unavailable free access, without
paid routing or upgrade recommendations. HTTP 429 and transient 500/502/503/504,
connection failures and timeouts get at most two retries. Retry-After seconds
or HTTP dates are respected; waits over ten seconds fail with a retry-later
message rather than retrying early. TLS errors and malformed JSON are not retried.

Each call uses verified TLS, connect/read timeouts of at most 10/20 seconds,
a 100-second checked request budget, at most three scope-preserving HTTPS
redirects and a 24 MiB decoded-payload cap. A single blocking read can extend
past the checked budget by its finite read timeout. HTTP bodies are not copied
into public exceptions. Access restrictions are never bypassed.

## Verification

Contract audit on 2026-11-30: all five approved endpoints returned JSON/200 via
direct verified HTTPS, without redirects. Catalogue and bulk ticker schemas,
single Bitcoin identity, absent supply, exclusive history end and global field
types were checked. Only synthetic fixtures are committed. Live tests compare
mapped values against the exact responses used by each call, without persisting
observations.

```powershell
.venv/Scripts/python.exe -m pytest test/test_crypto.py -q
$env:FIMA_CRYPTO_LIVE = "1"
.venv/Scripts/python.exe -m pytest test/test_crypto_integration.py -m integration -x -q
```

Live tests require the explicit environment opt-in as well as the integration
marker. A blocked/failed call fails the test and stops further endpoint calls;
it is never reported as a successful provider verification.
