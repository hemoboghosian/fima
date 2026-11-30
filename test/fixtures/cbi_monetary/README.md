# Synthetic CBI monetary workbook fixtures

These two BIFF8 workbooks are fabricated test inputs, not official CBI data.
All stock columns deliberately contain liquidity 102, money 40 and quasi-money
62, with simple internally consistent deposit components. No downloaded report,
source paragraph, macro or historical dataset is included. `monthly.xls` uses
the month/year header layout; `year_end.xls` uses the Esfand year-only layout
and zero summary month headers. Both include misleading percentage/change and
stray cells to test stock-section identification.

They were generated once using xlwt already present in the development
environment. Tests only read the committed synthetic files with the existing
xlrd dependency; xlwt is not needed or added as a dependency. `MANIFEST.in`
prunes tests, so these fixtures are not shipped in either distribution.
