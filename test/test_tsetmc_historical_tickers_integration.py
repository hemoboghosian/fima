import pytest

from fima import TSETMC, get_historical_tickers, get_ticker_historical_data


@pytest.mark.integration
def test_1395_archive_includes_tse_ifb_base_and_sme():
    frame = get_historical_tickers('1395-12-27', '1395-12-30')
    expected = {
        '48010225447410247': ('IRO1BANK0001', 'TSE'),
        '4247709727327181': ('IRO3KARZ0001', 'IFB'),
        '56574323121551263': ('IRO7PKBP0001', 'IFB'),
    }
    observed = frame.set_index('InstrumentCode')
    for code, (instrument_id, market) in expected.items():
        assert observed.loc[code, 'InstrumentID'] == instrument_id
        assert observed.loc[code, 'Market'] == market
        assert observed.loc[code, 'LastTradeJalaliDate'] == '1395-12-28'
    assert observed.loc['56574323121551263', 'MarketBoard'] == 'Base Market'
    assert not frame['InstrumentID'].str.startswith('IRO3MSZ9').any()
    sme = get_historical_tickers('1395-10-06', '1395-10-06', tse=False).set_index('InstrumentCode')
    assert sme.loc['1050751214677134', 'InstrumentID'] == 'IRO5PSGS0001'
    assert sme.loc['1050751214677134', 'MarketBoard'] == 'SME Market'


@pytest.mark.integration
@pytest.mark.parametrize(('day', 'code', 'close', 'shares'), [
    ('1395-11-18', '60095061789823130', 5070, 1_250_000_000),
    ('1395-04-26', '62716223221896257', 500, 1_325_000_000),
    ('1395-05-25', '37272387813342140', 7600, 115_699_500),
])
def test_discovered_code_reads_official_price_and_dated_market_cap(monkeypatch, day, code, close, shares):
    observed = get_historical_tickers(day, day)
    assert observed['InstrumentCode'].eq(code).any()
    prices = get_ticker_historical_data(ticker_instrument_code=code)
    assert prices.loc[day, 'ClosingPrice'] == close

    def one_live_price_date(*, ticker_instrument_code):
        assert ticker_instrument_code == code
        # Bound the live check to one dated share request instead of the full
        # history. Both the price and the shares still come from TSETMC.
        return prices.loc[[day]].copy()

    monkeypatch.setattr(TSETMC, 'get_ticker_historical_data', one_live_price_date)
    caps = TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=code, _max_workers=1)
    assert caps.loc[day, 'ClosingPrice'] == close
    assert caps.loc[day, 'NumberOfShares'] == shares
    assert caps.loc[day, 'MarketCap'] == close * shares
