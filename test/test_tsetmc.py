from datetime import datetime

import jdatetime
import pytest
import requests
from fima.TSETMC import (get_share_changes, get_price_adjustments, get_supervision_lists, get_ticker_historical_shareholders,
                         get_ticker_historical_trades_client_type, get_ticker_historical_market_caps, get_ticker_historical_data,
                         get_ticker_intraday_trades, get_indexes_status, get_index_historical_data, get_index_last_intraday_data,
                         get_index_companies, get_tickers)


pytestmark = pytest.mark.integration

def test_get_share_changes():
    share_changes = get_share_changes()
    assert share_changes is not None
    assert not share_changes.empty
    for column in ['NewNumberOfShares', 'OldNumberOfShares', 'InstrumentName', 'Ticker', 'JalaliDate']:
        assert column in share_changes.columns


def test_get_price_adjustments():
    price_adjustments = get_price_adjustments()
    assert price_adjustments is not None
    assert not price_adjustments.empty
    for column in ['ClosingPrice', 'UnadjustedClosingPrice', 'Ticker', 'InstrumentName', 'InstrumentCode', 'JalaliDate']:
        assert column in price_adjustments.columns


def test_get_supervision_lists():
    supervision_lists = get_supervision_lists()
    assert supervision_lists is not None
    assert not supervision_lists.empty
    for column in ['InstrumentCode', 'Reasons', 'Ticker', 'InstrumentName']:
        assert column in supervision_lists.columns


@pytest.mark.parametrize("ticker", ['فملی', 'شستا'])
def test_get_ticker_historical_shareholders(ticker):
    ticker_historical_shareholders = get_ticker_historical_shareholders(ticker=ticker)
    assert ticker_historical_shareholders is not None
    assert not ticker_historical_shareholders.empty
    for column in ['ShareholderName', 'NumberOfShares', 'SharePercentage', 'JalaliDate']:
        assert column in ticker_historical_shareholders.columns


@pytest.mark.parametrize("ticker", ['فملی', 'شستا'])
def test_get_ticker_historical_trades_client_type(ticker):
    ticker_historical_trades_client_type = get_ticker_historical_trades_client_type(ticker=ticker)
    assert ticker_historical_trades_client_type is not None
    assert not ticker_historical_trades_client_type.empty
    for column in ['InstitutionalBuyVolume', 'RetailBuyVolume', 'InstitutionalBuyValue', 'RetailBuyValue',
                   'RetailBuyCount', 'InstitutionalSellVolume', 'InstitutionalBuyCount', 'RetailSellVolume',
                   'InstitutionalSellValue', 'RetailSellValue', 'RetailSellCount', 'InstitutionalSellCount']:
        assert column in ticker_historical_trades_client_type.columns


@pytest.mark.parametrize("ticker", ['فملی', 'شستا'])
def test_get_ticker_historical_market_caps(ticker):
    ticker_historical_market_caps = get_ticker_historical_market_caps(ticker=ticker)
    assert ticker_historical_market_caps is not None
    assert not ticker_historical_market_caps.empty
    for column in ['ClosingPrice', 'NumberOfShares', 'MarketCap']:
        assert column in ticker_historical_market_caps.columns


@pytest.mark.parametrize("ticker", ['فملی', 'شستا'])
def test_get_ticker_historical_data(ticker):
    ticker_historical_data = get_ticker_historical_data(ticker=ticker)
    assert ticker_historical_data is not None
    assert not ticker_historical_data.empty
    for column in ['PriceChange', 'LowPrice', 'HighPrice', 'YesterdayPrice', 'OpeningPrice', 'ClosingPrice', 'LastPrice',
                   'TransactionCount', 'TradeVolume', 'TradeValue']:
        assert column in ticker_historical_data.columns


@pytest.mark.parametrize('instrument_code', [
    '35425587644337450', '46348559193224090', '2400322364771558',
])
def test_get_adjusted_historical_data_by_instrument_code(instrument_code):
    history = get_ticker_historical_data(
        ticker_instrument_code=instrument_code, adjust_prices=True)
    assert not history.empty
    assert history.index.is_unique
    assert history.loc[max(history.index), 'AdjustmentFactor'] == 1
    assert (history['AdjustmentFactor'] > 0).all()
    for column in ['ClosingPrice', 'LastPrice', 'OpeningPrice', 'LowPrice', 'HighPrice']:
        assert 'Adjusted' + column in history
    assert (history['TransactionCount'] == 0).any()


@pytest.mark.parametrize("ticker", ['فملی', 'شستا'])
def test_get_ticker_intraday_trades(ticker):
    ticker_intraday_trades = get_ticker_intraday_trades(ticker=ticker)
    assert ticker_intraday_trades is not None
    assert not ticker_intraday_trades.empty
    for column in ['TradeNumber', 'Time', 'TradeVolume', 'Price', 'Canceled']:
        assert column in ticker_intraday_trades.columns


def test_get_indexes_status():
    indexes_status = get_indexes_status()
    assert indexes_status is not None
    assert not indexes_status.empty
    for column in ['InstrumentCode', 'Time', 'IndexValue', 'LowIndexValue', 'HighIndexValue', 'PercentageChange', 'Change']:
        assert column in indexes_status.columns


@pytest.mark.parametrize("index", ['شاخص کل', 'شاخص کل فرابورس'])
def test_get_index_historical_data(index):
    index_historical_data = get_index_historical_data(index=index)
    assert index_historical_data is not None
    assert not index_historical_data.empty
    for column in ['IndexValue']:
        assert column in index_historical_data.columns


@pytest.mark.parametrize("index", ['شاخص کل', 'شاخص کل فرابورس'])
def test_get_index_last_intraday_data(index, monkeypatch):
    # Compare both modes against the same live snapshot, even during a session.
    get = requests.get
    responses = {}

    def get_snapshot(url, timeout):
        if url not in responses:
            responses[url] = get(url, timeout=timeout)
        return responses[url]

    monkeypatch.setattr(requests, 'get', get_snapshot)
    code = get_indexes_status().loc[index, 'InstrumentCode']
    url = f'https://cdn.tsetmc.com/api/Index/GetIndexB1LastDay/{code}'
    response = get_snapshot(url, timeout=15)
    response.raise_for_status()
    rows = response.json()['indexB1']
    assert rows

    if all(row['insCode'] is None and row['lVal30'] is None for row in rows):
        with pytest.raises(ValueError, match='unverifiable insCode None'):
            get_index_last_intraday_data(index)
        with pytest.warns(RuntimeWarning, match='could not be independently verified') as caught:
            result = get_index_last_intraday_data(index, allow_unverified_identity=True)
        assert sum(issubclass(item.category, RuntimeWarning) for item in caught) == 1
        gregorian = datetime.strptime(str(rows[0]['dEven']), '%Y%m%d').date()
        assert result.attrs['Retrieval'] == {
            'RequestedIndex': index, 'RequestedInstrumentCode': code, 'SourceURL': url,
            'SourceReportedTradingDate': gregorian.isoformat(), 'IdentityStatus': 'Unverified',
        }
    else:
        assert all(str(row['insCode']) == code for row in rows)
        result = get_index_last_intraday_data(index)
        assert result.equals(get_index_last_intraday_data(index, allow_unverified_identity=True))

    assert len(result) == len(rows)
    assert result.columns.tolist() == [
        'JalaliDate', 'Time', 'IndexValue', 'LowIndexValue', 'HighIndexValue', 'PercentageChange',
    ]
    for pos in (0, len(rows) // 2, len(rows) - 1):
        row = rows[pos]
        date = datetime.strptime(str(row['dEven']), '%Y%m%d').date()
        assert result.iloc[pos].tolist() == [
            jdatetime.date.fromgregorian(date=date).isoformat(),
            datetime.strptime(str(row['hEven']).zfill(6), '%H%M%S').strftime('%H:%M:%S'),
            row['xDrNivJIdx004'], row['xPbNivJIdx004'], row['xPhNivJIdx004'], row['xVarIdxJRfV'],
        ]


@pytest.mark.parametrize(["index", "thirty_days_history"],
                         [('شاخص کل', True),
                          ('شاخص کل', False),
                          ('شاخص کل فرابورس', True),
                          ('شاخص کل فرابورس', False)])
def test_get_index_companies(index, thirty_days_history):
    index_companies, index_companies_past_30_days = get_index_companies(index=index, thirty_days_history=thirty_days_history)
    assert index_companies is not None
    assert not index_companies.empty
    for column in ['InstrumentName', 'InstrumentCode', 'YesterdayPrice', 'OpeningPrice', 'LowPrice', 'HighPrice', 'ClosingPrice',
                   'PriceChange', 'LastPrice', 'TransactionCount', 'TradeValue', 'TradeValue', 'TradeValue', 'TradeValue']:
        assert column in index_companies.columns
    if thirty_days_history:
        assert index_companies_past_30_days is not None
        assert not index_companies_past_30_days.empty
        for column in ['Ticker', 'JalaliDate', 'ClosingPrice']:
            assert column in index_companies_past_30_days.columns


@pytest.mark.parametrize(["tse", "ifb", "details"],
                         [(True, True, True),
                          (True, False, True),
                          (False, True, True,),
                          (True, True, False),
                          (False, True, False),
                          (True, False, False)])
def test_get_tickers(tse, ifb, details):
    tickers = get_tickers(tse=tse, ifb=ifb, details=details)
    if not tse and not ifb:
        assert tickers.empty
    assert tickers is not None
    assert not tickers.empty
    if details:
        for column in ['InstrumentCode', 'InstrumentName', 'Market', 'FiscalYear', 'Auditor', 'Website',
           'Capital', 'ActivitySubject']:
            assert column in tickers.columns
    else:
        for column in ['InstrumentCode', 'InstrumentName', 'Market']:
            assert column in tickers.columns
