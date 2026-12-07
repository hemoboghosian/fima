from copy import deepcopy

import pandas as pd
import pytest
import requests

import fima
from fima import TSETMC


TSE_INDEX = '32097828799138957'
IFB_INDEX = '43685683301327984'
ARCHIVE = 'closingPriceDailyHistoryWithInstDetails'
BASE_CODE = '00014985138705106402'
START, END = '1395-01-07', '1395-01-08'


def trade(code, instrument, ticker, **changes):
    return dict(insCode=code, instrumentID=instrument, lVal18AFC=ticker,
                lVal30='نام ' + ticker, dEven=0, zTotTran=7.0) | changes


@pytest.fixture
def archive(monkeypatch):
    payloads = {
        f'GetIndexB2History/{code}': {'indexB2': [
            {'insCode': int(code), 'dEven': day} for day in (20160326, 20160327)
        ]} for code in (TSE_INDEX, IFB_INDEX)
    }
    payloads.update({
        'GetInstrmentsHistoryInDay/20160325': {ARCHIVE: []},
        'GetInstrmentsHistoryInDay/20160326': {ARCHIVE: [
            trade(9007199254740993, 'IRO1AAAA0001', 'الف'),
            trade(BASE_CODE, 'IRO7BBBB0001', 'ب'),
            trade('23', 'IRO3CCCC0001', 'ب'),
            trade('24', 'IRO3MSZ95011', 'تسه9501'),
            trade('25', 'IRR3CCCC0101', 'بح'),
            trade('26', 'IRT3CCCC0001', 'صندوق'),
            trade('27', 'IRB3CCCC9501', 'اوراق'),
            trade('28', 'IRO3CCCC0002', 'ب2'),
            trade('29', 'IRO9CCCC0001', 'اختیار'),
            trade('30', 'IRO3DDDD0001', 'غیرفعال', zTotTran=0),
        ]},
        'GetInstrmentsHistoryInDay/20160327': {ARCHIVE: [
            trade(9007199254740993, 'IRO1AAAA0001', 'الف جدید', dEven=20160327),
            trade(BASE_CODE, 'IRO3BBBB0001', 'ب'),
            trade('23', 'IRO3CCCC0001', 'ب'),
            trade('31', 'IRO5EEEE0001', 'کوچک', lVal30=None),
        ]},
    })
    calls = []

    def get(url, *, timeout):
        assert url.startswith('https://cdn.tsetmc.com/api/')
        assert timeout > 0
        route = url.split('/')[-2] + '/' + url.split('/')[-1]
        calls.append(route)
        payload = payloads[route]
        if isinstance(payload, Exception):
            raise payload

        class Response:
            status_code = 200

            def raise_for_status(self):
                pass

            def json(self):
                return deepcopy(payload)

        return Response()

    monkeypatch.setattr(TSETMC.requests, 'get', get)
    return payloads, calls


def test_historical_discovery_preserves_archive_identity_and_classification(archive, monkeypatch):
    def unexpected_current_lookup(*args, **kwargs):
        pytest.fail('Historical discovery tried to look up current constituents')

    monkeypatch.setattr(TSETMC, 'get_tickers', unexpected_current_lookup)
    result = fima.get_historical_tickers(START, END)
    assert set(result['InstrumentCode']) == {'9007199254740993', BASE_CODE, '23', '31'}
    assert list(result) == [
        'InstrumentCode', 'InstrumentID', 'Ticker', 'InstrumentName', 'Market',
        'MarketBoard', 'FirstTradeJalaliDate', 'LastTradeJalaliDate',
    ]
    assert all(dtype == pd.StringDtype() for dtype in result.dtypes)
    base = result.loc[result['InstrumentCode'].eq(BASE_CODE)]
    assert base['InstrumentID'].tolist() == ['IRO7BBBB0001', 'IRO3BBBB0001']
    assert base['Market'].tolist() == ['IFB', 'IFB']
    assert base.iloc[0]['MarketBoard'] == 'Base Market'
    assert pd.isna(base.iloc[1]['MarketBoard'])
    assert len(result.loc[result['Ticker'].eq('ب'), 'InstrumentCode'].unique()) == 2
    renamed = result.loc[result['InstrumentCode'].eq('9007199254740993')]
    assert renamed['Ticker'].tolist() == ['الف', 'الف جدید']
    assert renamed['FirstTradeJalaliDate'].tolist() == [START, END]
    assert renamed['LastTradeJalaliDate'].tolist() == [START, END]
    unchanged = result.loc[result['InstrumentCode'].eq('23')].iloc[0]
    assert (unchanged['FirstTradeJalaliDate'], unchanged['LastTradeJalaliDate']) == (START, END)
    sme = result.loc[result['InstrumentCode'].eq('31')].iloc[0]
    assert (sme['Market'], sme['MarketBoard']) == ('IFB', 'SME Market')
    assert pd.isna(sme['InstrumentName'])


def test_exchange_selection_and_inclusive_dates(archive):
    _, calls = archive
    result = fima.get_historical_tickers('1395/01/07', START, ifb=False)
    assert result['Market'].tolist() == ['TSE']
    assert set(calls) == {f'GetIndexB2History/{TSE_INDEX}', 'GetInstrmentsHistoryInDay/20160326'}


def test_closed_day_returns_typed_empty_result(archive):
    result = fima.get_historical_tickers('1395-01-06', '1395-01-06')
    assert result.empty
    assert all(dtype == pd.StringDtype() for dtype in result.dtypes)


@pytest.mark.parametrize(('payload', 'message'), [
    ({}, ARCHIVE),
    ({ARCHIVE: []}, 'index session'),
    ({ARCHIVE: [trade('23', 'IRO3CCCC0001', 'ب')]}, 'TSE index session'),
    ({ARCHIVE: [trade(9007199254740992.0, 'IRO1AAAA0001', 'الف')]}, 'insCode'),
    ({ARCHIVE: [trade('23', None, 'ب')]}, 'instrumentID'),
    ({ARCHIVE: [trade('23', 'IRO3CCCC0001', 'ب', dEven=20160325)]}, 'dEven'),
    ({ARCHIVE: [trade('23', 'IRO3CCCC0001', 'ب', zTotTran=None)]}, 'zTotTran'),
    ({ARCHIVE: [trade('23', 'IRO3CCCC0001', 'ب')] * 2}, 'duplicate'),
])
def test_invalid_or_incomplete_sessions_fail(archive, payload, message):
    payloads, _ = archive
    payloads['GetInstrmentsHistoryInDay/20160327'] = payload
    with pytest.raises(ValueError, match=f'20160327.*{message}'):
        fima.get_historical_tickers(START, END)


def test_request_failure_propagates(archive):
    payloads, _ = archive
    payloads['GetInstrmentsHistoryInDay/20160327'] = requests.Timeout('20160327')
    with pytest.raises(requests.Timeout, match='20160327'):
        fima.get_historical_tickers(START, END)


@pytest.mark.parametrize('recover', [True, False])
def test_bad_gateway_gets_one_retry(archive, monkeypatch, recover):
    fetch = TSETMC.requests.get
    attempts = []

    def get(url, *, timeout):
        if url.endswith('/GetInstrmentsHistoryInDay/20160327'):
            attempts.append(url)
            if len(attempts) == 1 or not recover:
                response = requests.Response()
                response.status_code = 502
                response.url = url
                return response
        return fetch(url, timeout=timeout)

    monkeypatch.setattr(TSETMC.requests, 'get', get)
    monkeypatch.setattr(TSETMC.time, 'sleep', lambda delay: None)
    if recover:
        assert not fima.get_historical_tickers(START, END).empty
    else:
        with pytest.raises(requests.HTTPError, match='502.*20160327'):
            fima.get_historical_tickers(START, END)
    assert len(attempts) == 2


def test_invalid_index_calendar_fails_before_archive_requests(archive):
    payloads, calls = archive
    payloads[f'GetIndexB2History/{TSE_INDEX}'] = {'indexB2': []}
    with pytest.raises(ValueError, match='TSE index calendar'):
        fima.get_historical_tickers(START, END)
    assert all(call.startswith('GetIndexB2History/') for call in calls)


@pytest.mark.parametrize(('start', 'end', 'tse', 'ifb'), [
    ('1395-01-32', END, True, True),
    (END, START, True, True),
    (START, None, True, True),
    (START, END, False, False),
])
def test_invalid_selectors_make_no_requests(archive, start, end, tse, ifb):
    _, calls = archive
    with pytest.raises(ValueError):
        fima.get_historical_tickers(start, end, tse=tse, ifb=ifb)
    assert calls == []
