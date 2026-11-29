# OECD: seven curated monthly profiles

OECD is the official provider. This experimental module supports **seven
indicator-country pairs**, not OECD-wide coverage. All four functions are
available from `fima.OECD` and the package root. Discovery works offline;
retrieval requires a permitted connection to OECD's official SDMX API.

## Discover accepted values

```python
from fima import get_oecd_datasets, get_oecd_indicators, get_oecd_countries

print(get_oecd_datasets())
print(get_oecd_indicators()[['Indicator', 'Dataset', 'UnitName', 'Classification']])
print(get_oecd_indicators(dataset='consumer_prices_coicop1999', search='inflation'))
print(get_oecd_countries('inflation_yoy_coicop2018', search='Canada'))
```

Copy an exact `Indicator` ID from this table:

| Dataset | Indicator | Only admitted country | Meaning |
| --- | --- | --- | --- |
| financial_market | long_term_interest_rate | USA | Ten-year constant-maturity Treasury yield |
| consumer_prices_coicop1999 | cpi_all_items_coicop1999 | USA | National all-items CPI index |
| consumer_prices_coicop1999 | inflation_yoy_coicop1999 | USA | Twelve-month CPI percentage change |
| consumer_prices_coicop1999 | inflation_mom_coicop1999 | USA | Previous-month CPI percentage change |
| consumer_prices_coicop2018 | cpi_all_items_coicop2018 | CAN | National all-items CPI index |
| consumer_prices_coicop2018 | inflation_yoy_coicop2018 | CAN | Twelve-month CPI percentage change |
| consumer_prices_coicop2018 | inflation_mom_coicop2018 | CAN | Previous-month CPI percentage change |

There are no other countries, aggregates, components, forecasts, short-term
rates or leading indicators. `include_aggregates=True` adds none. Each profile
currently admits one country; list/tuple input does not broaden admission.

## Public signatures and input rules

```python
import pandas as pd

# Signatures for help/reference; these are not alternative implementations.
def get_oecd_datasets() -> pd.DataFrame: ...
def get_oecd_indicators(dataset: str | None = None, search: str | None = None) -> pd.DataFrame: ...
def get_oecd_countries(indicator: str, *, include_aggregates: bool = False, search: str | None = None) -> pd.DataFrame: ...
def get_oecd_series(indicator: str, countries: str | list[str] | tuple[str, ...], start_period: str, end_period: str) -> pd.DataFrame: ...
```

- Dataset and indicator IDs are exact and case-sensitive; no trimming, aliases,
  URLs or raw SDMX keys. `dataset=None` discovers all admitted indicators.
- `search=None` means no filter. Otherwise supply a nonblank string: surrounding
  whitespace is trimmed, and matching is a Unicode case-insensitive **literal**
  substring. Indicators search ID/name/description/dataset/unit; countries
  search code/name. Dataset and search combine with AND; no match is typed empty.
- `include_aggregates` must be exactly `True` or `False`, not `1` or a string.
- `countries` is `'USA'`, `['USA']`, `('USA',)` or the corresponding CAN input
  for CPI2018. The safety bound is 1–20 distinct exact string codes; duplicates,
  sets, generators, nested lists, country names and joined strings are invalid.
- Periods are inclusive ASCII `YYYY-MM`, year 1000–9999, valid month 01–12,
  ordered, at most 600 months and 12,000 country-month cells. No spaces or
  daily/quarterly/Jalali conversion. No frequency argument: every profile is M.
- Local input validation happens before downloads. Invalid values/types raise
  `ValueError` with accepted choices/discovery guidance. Wrong arity or unknown
  keywords raise ordinary `TypeError`. Provider, parsing, deadline, duplicate
  or financial-meaning failures raise contextual `RuntimeError`.

## Retrieve USA Treasury yields

```python
from fima import get_oecd_countries, get_oecd_series

print(get_oecd_countries('long_term_interest_rate'))
rates = get_oecd_series('long_term_interest_rate', 'USA', '2024-01', '2024-03')
print(rates[['Period', 'Value', 'UnitName', 'ObservationStatus']])
print(rates.attrs['Completeness'])
```

The reviewed source values are 4.06, 4.21 and 4.21. **4.06 means 4.06% per annum**,
with source `UNIT_MULT=0`; it is not 0.0406 or a monthly investment return.
The instrument is the USA ten-year constant-maturity Treasury yield curve,
monthly averages of daily annualized yields. OECD measure IRLT is retained.
Adjustment and transformation are `_Z` (not applicable); methodology is National.

## Retrieve USA CPI and inflation

```python
from fima import get_oecd_series

levels = get_oecd_series('cpi_all_items_coicop1999', ('USA',), '2024-01', '2024-03')
yearly = get_oecd_series('inflation_yoy_coicop1999', 'USA', '2024-01', '2024-03')
monthly = get_oecd_series('inflation_mom_coicop1999', 'USA', '2024-01', '2024-03')
print(levels[['Period', 'Value', 'Classification', 'IndexReferencePeriod']])
print(yearly[['Period', 'Value', 'Transformation']])
print(monthly[['Period', 'Value', 'UnitName', 'Adjustment']])
```

CPI profiles are National/all-items, **neither seasonally nor calendar adjusted**
(`Adjustment='N'`). Index levels are index points with the reviewed reference
2015=100, not BLS's native 1982–84 base or Canada's domestic 2002 base. The USA
January 2024 index is 130.1244, YoY 3.090885%, MoM 0.5447504%. YoY (`GY`) is
twelve-month change; MoM (`G1`) is previous-month change, unannualized. No
inflation is calculated by fima. Source decimal precision is retained despite
`DECIMALS=2`; no rounding, rebasing, rescaling or seasonal adjustment occurs.

## Retrieve Canada CPI and inflation

```python
from fima import get_oecd_series

can_levels = get_oecd_series('cpi_all_items_coicop2018', ['CAN'], '2026-01', '2026-03')
can_yearly = get_oecd_series('inflation_yoy_coicop2018', 'CAN', '2026-01', '2026-03')
can_monthly = get_oecd_series('inflation_mom_coicop2018', 'CAN', '2026-01', '2026-03')
print(can_levels[['Period', 'Value', 'IndexReferencePeriod']])
print(can_yearly[['Period', 'Value', 'UnitMultiplier']])
print(can_monthly[['Period', 'Value']])
print(can_yearly.attrs['MetadataWarnings'])
```

January 2026 YoY 2.293862 means 2.293862%; January MoM zero is a valid zero.
COICOP1999 and COICOP2018 are separate OECD classifications/flows; fima never
switches or splices them. Passing USA for a CPI2018 ID raises `ValueError`.

**CPI UnitMultiplier is unknown (`pd.NA`) in the reviewed source responses.**
Allowed-domain membership does not assign an exponent. Independent OECD and
national-source publications corroborate native index/percentage scales;
`SeriesMetadata.ScaleVerification='AuthoritativeNativeScale'` and evidence URLs
record this, with a warning. Do not compute `Value * 10**UnitMultiplier` when
it is unknown. A later explicitly supplied consistent zero is retained as such;
a contradictory multiplier/base fails. This exception applies only to these
six reviewed CPI profiles. Unit PA retains OECD's name Percent per annum for
YoY; the GY transformation determines its twelve-month CPI meaning.

## Exact DataFrame schemas

Columns are ordered as below; all text/IDs use pandas nullable `string`.
`UnitMultiplier` is nullable `Int64`; series `Value` is `float64`. Every result
has a fresh RangeIndex; typed empty results retain columns, dtypes and attrs.

| Function | Ordered columns |
| --- | --- |
| get_oecd_datasets | Dataset, DatasetName, Frequency, SourceURL |
| get_oecd_indicators | Indicator, IndicatorName, Dataset, Frequency, Unit, UnitName, UnitMultiplier, Transformation, Adjustment, Classification, IndexReferencePeriod, Description |
| get_oecd_countries | Country, CountryName, GeographyType, Availability, VerifiedStartPeriod, VerifiedEndPeriod |
| get_oecd_series | Country, CountryName, Indicator, Period, Frequency, Value, Unit, UnitName, UnitMultiplier, Transformation, Adjustment, Classification, IndexReferencePeriod, ObservationStatus |

Discovery sorts by exact Dataset/Indicator/Country ID. Series sorts by caller
country order, then ascending canonical monthly Period. No artificial daily
observation dates. Null source values remain rows with NaN; omitted months stay
absent. Optional absent text is pd.NA. Valid zeros/negative values are preserved.
Equal duplicates also fail. IndexReferencePeriod is '2015' for index levels,
null for inflation/yields. Classification is mandatory for CPI and null for
yields. Status A means SDMX **Normal value**, not unrevised/actual certification.
Missing mandatory CPI status fails; source-permitted absent yield status is null.

## Metadata, revisions and coverage

Exactly seven top-level attrs keys are JSON compatible and copy isolated:

| Key | Contents |
| --- | --- |
| Provider | OECD |
| Request | Requested public arguments and resolved Indicator/Dataset/Frequency/countries |
| Provenance | UTC retrieval, actual URLs and payload SHA256, pinned flow/DSD identity, semantic structure fingerprint, source-update stamp, evidence, citations, rights/notices |
| SeriesMetadata | Country/indicator definition, instrument/maturity, period basis, source institutions, complete fixed dimensions, scale evidence, reference text with original scoped coordinates, exact attributes and attachment relationships |
| Coverage | Each requested country's returned/null/omitted periods and first/last returned month |
| Completeness | Transport/Scope validation, returned count, uncounted provider delivery, observed coverage only |
| MetadataWarnings | Missing CPI exponent, sample-window, contributor, compatibility and completeness limitations |

Source IDs/codes remain values within PascalCase metadata records. Multilingual
reference CSV cells are retained verbatim as inert text (`Language=None` for
the combined cell), including broad '~' attachments; they are never HTML
executed or resolved by last-row-wins. Attribute records separately retain
actual Dataset/Group/Series/Observation serialization and DSD attachment
dimensions, with applicable periods; [] means whole dataset/series scope.

USA evidence windows are 2024-01..03; Canada 2026-01..03. Country availability
is `ObservedInVerifiedWindow`; these are **not historical endpoints or a
three-month retrieval limit**. Other valid windows may be requested but have
no promised availability, continuous history or unchanged definitions. Fresh
structure/source metadata must still match reviewed financial meanings. The
structure fingerprint covers pinned identifiers, dimension order, concept and
codelist references, measure types and attribute relationships. Display labels,
translations and incidental ordering are excluded; returned labels are retained.
Reference CSV is validated for the requested profile, allowing broad `~` or
matching exact attachments and preserving all raw text. It is not compared with
a single dataset-wide reference hash. Source-institution and USA yield-definition
checks retain the reviewed financial anchors while accepting editorial changes.

Successful data uses `Transport='Validated'`, `Scope='Validated'`,
`Delivery='NotIndependentlyCounted'`, `ProviderObservations=None`,
`History='ObservedCoverageOnly'`. A clean EOF can omit complete rows, so even
a full-looking grid does not independently prove complete delivery/history.
Malformed/truncated XML, incorrect identities or unexpected variants fail.
Only exact scoped HTTP 404 text/plain `NoRecordsFound` returns typed empty
series with recorded evidence. Other 404s/errors never become empty data.

Pinned flows: OECD.SDD.STES:DSD_STES@DF_FINMARK(4.0),
OECD.SDD.TPS:DSD_PRICES@DF_PRICES_ALL(1.0), and
OECD.SDD.TPS:DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL(1.0).
Their actual DSD versions are respectively 4.0, 1.0, 1.0. Structure versions
and retrieval times are not publication vintages; constraint ValidFrom is a
source update stamp. Histories can revise. NonProductionDataflow='true' is
preserved; its OECD lifecycle meaning remains unresolved and no SLA is promised.

## Source rights and acknowledgments

Read the [OECD data terms](https://www.oecd.org/en/about/terms-conditions.html),
including contributor rights. fima's MIT licence applies to software, **not
automatically to OECD/source data**. Keep source citation, dataset URL and actual
access date, and preserve required acknowledgments in the shared work itself.

USA yields credit OECD, Federal Reserve Board and US Treasury
([Board policy](https://www.federalreserve.gov/disclaimer.htm)); USA CPI credits
OECD and Bureau of Labor Statistics
([BLS policy](https://www.bls.gov/opub/copyright-information.htm)). Reviewed
public-domain statistical outputs do not include vendor quotes, logos or marks.
OECD warns that USA COICOP calculations differ in scope/aggregation from BLS's
official production system; all-items checks do not validate components.

Canada source-chain linkage is explicitly an **INFERENCE**: OECD's
[named national sources](https://www.oecd.org/content/dam/oecd/en/data/methods/CPI-G20-methodology.pdf),
current Statistics Canada releases and numerical corroboration identify the
National all-items source; exact OECD DISS_ORG is absent. This assessment does
not extend to components. Follow the
[Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence),
including acknowledgment and third-party exceptions. For these OECD-adapted
outputs name the product and actual reference periods, for example:

> Adapted from Statistics Canada, Consumer Price Index, January–March 2026.
> This does not constitute an endorsement by Statistics Canada of this product.

OECD warns Canadian data may differ from official CPI due to aggregation and
rounding. A changed source institution, yield maturity/averaging basis or unreviewed
rights notice requires review and raises an error. See `Provenance.Rights` and the scoped
reference records. No blanket CC BY/MIT data licence is claimed.

## Connection and errors

Use a direct non-VPN/non-anonymized route allowed by OECD. fima preserves normal
Requests environment/proxy handling and does not silently disable `trust_env`;
users must ensure their configured route meets OECD conditions. No bypass of
403, WAF, CAPTCHA or authentication is attempted. The Stage 1C table UI returned
403; UI scraping/alternate origin fallback is not used.

Each series call makes three bounded requests: pinned structure, source
reference CSV and GenericData observations. XML preserves actual attribute
serialization scopes that the tested CSV flattens. No observation cache,
metadata cache, automatic retries, redirect following or chunking. 429/5xx
surface errors; respect any reported Retry-After before a later manual attempt.
401/403/challenges stop the call. A failed required refresh never silently uses
bundled metadata to return live data.

Requests use verified TLS and finite 5-second connect/15-second read timeouts,
a **90-second whole-call deadline** (a blocked HTTP subprocess is terminated),
2 MiB per response and 12,000 observation/reference row limits. All attempted
requests, including metadata/failures, count toward <=30 per rolling hour per
process (ten normal series calls). OECD's published limit is 60 downloads/hour;
coordinate other processes/users sharing your IP. Restarting processes is not
a way around the provider budget. Discovery makes no requests.

## Preserve metadata on export

```python
import json
from pathlib import Path

# Assume can_yearly was retrieved above. CSV alone loses attrs and rights.
output = Path('oecd-example')
output.mkdir(exist_ok=True)
can_yearly.to_csv(output / 'can-inflation.csv', index=False)
(output / 'can-inflation.metadata.json').write_text(
    json.dumps(can_yearly.attrs, ensure_ascii=False, indent=2), encoding='utf-8'
)
```

pandas operations and CSV export may lose attrs; retain the JSON sidecar and
put required attribution in the shared work as well. These are user export
examples, not packaged output files.

## Opt-in live verification

Offline tests never need OECD. On a permitted direct connection, explicitly set
`FIMA_OECD_LIVE=1` and run
`python -m pytest test/test_oecd_integration.py -m integration -x -v -s`.
This requests three representative profiles (nine requests maximum); stop at the
first access restriction. After opting in, failures are reported, not skipped.
Historical values may revise; investigate any numerical difference. Never
report blocked live tests as integration success.
