"""Explicitly opt-in, bounded OECD checks; stop the run at its first failure.

Set FIMA_OECD_LIVE=1 only on a permitted non-VPN/non-anonymized connection.
Run: python -m pytest test/test_oecd_integration.py -m integration -x -v -s
No access failures are converted into passing/skipped tests after opting in.
Three calls, nine HTTP requests maximum; no retries/redirects.
"""
import os

import pandas as pd
import pytest

from fima import get_oecd_series

pytestmark = [pytest.mark.integration, pytest.mark.skipif(
    os.environ.get('FIMA_OECD_LIVE') != '1', reason='explicit FIMA_OECD_LIVE=1 and permitted direct route required')]


@pytest.mark.parametrize('indicator,country,start,end,values,unit,classification,multiplier', [
    ('long_term_interest_rate', 'USA', '2024-01', '2024-03', [4.06, 4.21, 4.21], 'PA', None, 0),
    ('cpi_all_items_coicop1999', 'USA', '2024-01', '2024-03', [130.1244, 130.9299, 131.7762], 'IX', 'COICOP1999', None),
    ('cpi_all_items_coicop2018', 'CAN', '2026-01', '2026-03', [130.3661, 131.0772, 132.2623], 'IX', 'COICOP2018', None),
])
def test_live_reviewed_profiles(indicator, country, start, end, values, unit, classification, multiplier):
    frame = get_oecd_series(indicator, country, start, end)
    assert frame.Period.tolist() == [start[:5] + m for m in ['01', '02', '03']]
    assert frame.Value.tolist() == pytest.approx(values, abs=0.0001)
    assert frame.Country.tolist() == [country] * 3 and frame.Unit.tolist() == [unit] * 3
    assert frame.Frequency.tolist() == ['M'] * 3
    assert frame.Classification.isna().all() if classification is None else frame.Classification.tolist() == [classification] * 3
    assert frame.UnitMultiplier.isna().all() if multiplier is None else frame.UnitMultiplier.tolist() == [multiplier] * 3
    assert frame.IndexReferencePeriod.isna().all() if unit == 'PA' else frame.IndexReferencePeriod.tolist() == ['2015'] * 3
    assert frame.ObservationStatus.notna().all()
    assert len(frame.columns) == 14 and str(frame.UnitMultiplier.dtype) == 'Int64'
    assert isinstance(frame.index, pd.RangeIndex)
    assert frame.attrs['Completeness']['Delivery'] == 'NotIndependentlyCounted'
    assert len(frame.attrs['Provenance']['RequestURLs']) == 3
    print(indicator, frame[['Period', 'Value', 'Unit']].to_dict('records'), frame.attrs['Completeness'])
