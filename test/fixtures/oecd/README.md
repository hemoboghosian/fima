# OECD fixtures: narrow, attributed statistical examples

These are permitted small statistical examples reviewed on 2026-11-29, not a
bulk dataset or a licence to redistribute other OECD/contributor products.

- `consumer_prices_coicop1999-data.xml`: exact nine USA National/all-items/NSA
  observations (index, YoY, MoM), January–March 2024, from the official OECD
  GenericData API response retrieved 2026-11-29 08:00:43 UTC.
- `consumer_prices_coicop2018-data.xml`: exact nine Canada observations under
  the separate COICOP2018 flow, January–March 2026, retrieved 08:01:08 UTC.
- `financial_market-data.xml`: **synthetic XML serialization**, with three
  source USA IRLT observations 4.06/4.21/4.21 for January–March 2024 transcribed
  from the reviewed OECD CSV. It is not a captured provider XML response.
- `*-structure.xml`: reduced official structure evidence retaining only the
  reviewed schema, selected code records, flow identity and update stamp.
  Broad codelists, unrelated concept schemes and constraint projections are
  removed. These are reduced fixtures, not byte-identical source downloads.
- `*-reference.csv`: small official, exact scoped metadata responses, preserving
  broad `~` attachments and multilingual source text, retrieved 2026-11-29.

Provider: OECD. Pinned source identities:

- OECD.SDD.STES:DSD_STES@DF_FINMARK(4.0); DSD_STES(4.0).
- OECD.SDD.TPS:DSD_PRICES@DF_PRICES_ALL(1.0); DSD_PRICES(1.0).
- OECD.SDD.TPS:DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL(1.0);
  DSD_PRICES_COICOP2018(1.0).

Exact API requests use `https://sdmx.oecd.org/public/rest/` with the above
pinned identities. CPI keys after country: `M.N.CPI.IX._T.N._Z`,
`M.N.CPI.PA._T.N.GY`, `M.N.CPI.PC._T.N.G1`. Rate key after USA:
`M.IRLT.PA._Z._Z._Z._Z.N`. Actual evidence URLs and dates are also retained
in `fima.OECD`'s reviewed records; tests never download these sources.

Source acknowledgments and conditions:

- OECD, *Financial market* and *Consumer price indices*, accessed 2026-11-29;
  [OECD terms, data section](https://www.oecd.org/en/about/terms-conditions.html).
- USA CPI: Bureau of Labor Statistics, CPI-U, US city average, NSA. OECD
  calculations/re-referencing are distinct from BLS's native base. Published
  BLS statistical outputs are public domain; retain credit. [BLS rights](https://www.bls.gov/opub/copyright-information.htm).
- USA yields: Federal Reserve Board and US Treasury, ten-year constant-maturity
  yields; monthly averages of daily annualized yields. Selected public-domain
  outputs exclude underlying vendor/dealer quote rights. [Board policy](https://www.federalreserve.gov/disclaimer.htm).
- Canada source-chain linkage is an **INFERENCE**, supported by OECD's
  [named national compilation sources](https://www.oecd.org/content/dam/oecd/en/data/methods/CPI-G20-methodology.pdf),
  current Statistics Canada releases and numerical checks; the exact OECD
  `DISS_ORG` field is absent. This assessment covers all-items only.
  Adapted from Statistics Canada, *Consumer Price Index*, January–March 2026.
  This does not constitute an endorsement by Statistics Canada of this product.
  [Statistics Canada Open Licence](https://www.statcan.gc.ca/en/terms-conditions/open-licence).

OECD warns about aggregation/rounding differences for Canada and scope and
aggregation differences for USA COICOP calculations. CPI UNIT_MULT remains
absent/unknown. These fixtures and metadata do not acquire fima's MIT licence.
