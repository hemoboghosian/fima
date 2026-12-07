from unittest.mock import Mock

import pandas as pd
import pytest
from requests import HTTPError

from fima import TSETMC
from test.test_tsetmc_options_contracts import daily, response


SEARCH_URL = 'https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/'
DAILY_URL = 'https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/'


def mock_requests(monkeypatch, *, search=(), history=()):
    def get(url, timeout):
        if url.startswith(SEARCH_URL):
            return response({'instrumentSearch': list(search)})
        if url.startswith(DAILY_URL):
            return response({'closingPriceDaily': list(history)})
        pytest.fail(f'Unexpected request to {url}')

    requests = Mock(side_effect=get)
    monkeypatch.setattr(TSETMC.requests, 'get', requests)
    return requests


def search_row(code, ticker='TEST', **codes):
    return {'lVal18AFC': ticker, 'insCode': code, **codes}


@pytest.mark.parametrize('duplicate', [False, True])
def test_daily_history_resolves_normalized_exact_ticker(monkeypatch, duplicate):
    rows = [search_row('222', 'پيك2'), search_row('000123', ' پيك ')]
    if duplicate:
        rows.append(search_row('000123', 'پیک'))
    get = mock_requests(monkeypatch, search=rows, history=[daily()])

    result = TSETMC.get_ticker_historical_data(' پيك ')

    assert result.index.tolist() == ['1405-07-25']
    assert result.iloc[0][['ClosingPrice', 'LastPrice', 'YesterdayPrice', 'TradeVolume', 'TradeValue']].tolist() == [
        100, 110, 98, 1234, 123400,
    ]
    assert [call.args[0] for call in get.call_args_list] == [SEARCH_URL + 'پیک', DAILY_URL + '000123/0']


@pytest.mark.parametrize('codes', [('111', '222'), ('222', '111')])
def test_ambiguous_daily_history_reports_same_candidates_in_either_order(monkeypatch, codes):
    get = mock_requests(monkeypatch, search=[search_row(code) for code in codes], history=[daily()])

    with pytest.raises(ValueError, match=r"Ambiguous TSETMC ticker 'TEST'.*111, 222"):
        TSETMC.get_ticker_historical_data('TEST')

    get.assert_called_once_with(SEARCH_URL + 'TEST', timeout=15)


@pytest.mark.parametrize('trade_type, column', [('Block', 'insCode2'), ('Jobrani', 'insCode3'), ('Omde', 'insCode4')])
def test_resolver_uses_selected_trade_type(monkeypatch, trade_type, column):
    rows = [search_row('111', **{column: '000333'}), search_row('222', **{column: '000333'})]
    mock_requests(monkeypatch, search=rows)

    assert TSETMC._find_instrument_code('TEST', trade_type=trade_type) == '000333'


@pytest.mark.parametrize('rows', [[], [search_row('222', 'TEST2')]])
def test_missing_ticker_keeps_legacy_daily_history_result(monkeypatch, rows):
    get = mock_requests(monkeypatch, search=rows)

    assert TSETMC.get_ticker_historical_data('TEST') is None

    get.assert_called_once_with(SEARCH_URL + 'TEST', timeout=15)


@pytest.mark.parametrize(('kwargs', 'field', 'url'), [
    ({'ticker': 'TEST'}, 'instrumentSearch', SEARCH_URL + 'TEST'),
    ({'ticker_instrument_code': '111'}, 'closingPriceDaily', DAILY_URL + '111/0'),
])
def test_http_error_is_distinct_from_empty_result(monkeypatch, kwargs, field, url):
    failed = Mock()
    failed.raise_for_status.side_effect = HTTPError('503')
    failed.json.return_value = {field: []}
    get = Mock(return_value=failed)
    monkeypatch.setattr(TSETMC.requests, 'get', get)

    with pytest.raises(HTTPError, match='503'):
        TSETMC.get_ticker_historical_data(**kwargs)

    get.assert_called_once_with(url, timeout=15)


@pytest.mark.parametrize(('kwargs', 'field'), [
    ({'ticker': 'TEST'}, 'instrumentSearch'),
    ({'ticker_instrument_code': '111'}, 'closingPriceDaily'),
])
def test_null_provider_records_are_distinct_from_empty_result(monkeypatch, kwargs, field):
    get = Mock(return_value=response({field: None}))
    monkeypatch.setattr(TSETMC.requests, 'get', get)

    with pytest.raises(ValueError, match=field):
        TSETMC.get_ticker_historical_data(**kwargs)


@pytest.mark.parametrize('source_code', ['111', 111, '000123'])
def test_explicit_code_takes_precedence_and_preserves_identity(monkeypatch, source_code):
    get = mock_requests(monkeypatch, history=[dict(daily(), insCode=source_code)])

    history = TSETMC.get_ticker_historical_data('TEST', ticker_instrument_code=str(source_code))

    get.assert_called_once_with(DAILY_URL + f'{source_code}/0', timeout=15)
    assert history.ClosingPrice.tolist() == [100]
    assert 'insCode' not in history


@pytest.mark.parametrize(('requested', 'returned'), [
    ('111', ['999']), ('111', ['111', '999']), ('000123', ['123']), ('000123', [123]),
])
def test_daily_history_rejects_wrong_or_mixed_codes(monkeypatch, requested, returned):
    records = [dict(daily(), insCode=code, dEven=20261017 + i) for i, code in enumerate(returned)]
    mock_requests(monkeypatch, history=records)

    with pytest.raises(ValueError, match=rf'instrument {requested!r}.*insCode.*{str(returned[-1])!r}'):
        TSETMC.get_ticker_historical_data(ticker_instrument_code=requested)


@pytest.mark.parametrize('include_matching_row', [False, True])
def test_daily_history_rejects_missing_row_identity(monkeypatch, include_matching_row):
    unverified = daily()
    del unverified['insCode']
    records = [unverified]
    if include_matching_row:
        records.insert(0, dict(daily(), dEven=20261016))
    mock_requests(monkeypatch, history=records)

    with pytest.raises(ValueError, match=r"instrument '000123'.*missing or invalid insCode"):
        TSETMC.get_ticker_historical_data(ticker_instrument_code='000123')


@pytest.mark.parametrize('caller', [
    TSETMC.get_ticker_historical_shareholders,
    TSETMC.get_ticker_historical_trades_client_type,
    TSETMC.get_ticker_historical_market_caps,
    TSETMC.get_ticker_intraday_trades,
])
@pytest.mark.parametrize('ambiguous', [False, True])
def test_name_only_stock_callers_stop_on_unresolved_tickers(monkeypatch, caller, ambiguous):
    rows = [search_row('111'), search_row('222')] if ambiguous else []
    get = mock_requests(monkeypatch, search=rows, history=[daily()])
    error = r"Ambiguous TSETMC ticker 'TEST'.*111, 222" if ambiguous else "TSETMC ticker 'TEST' was not found"

    with pytest.raises(ValueError, match=error):
        caller('TEST')

    get.assert_called_once_with(SEARCH_URL + 'TEST', timeout=15)


INSTRUMENTS = {
    '035425587644337450': ('IRO1MSMI0000', 'IRO1MSMI0001', 100),
    '35425587644337451': ('IRO1FOLD0009', 'IRO1FOLD0001', 370),
}
FIRST, SECOND = INSTRUMENTS
BASE_URL = 'https://cdn.tsetmc.com/api/'
DAY = '20261017'
JALALI_DAY = '1405-07-25'
READERS = {
    TSETMC.get_ticker_intraday_trades: ('Trade/GetTrade', 'trade'),
    TSETMC.get_ticker_historical_market_caps: ('Instrument/GetInstrumentHistory', 'instrumentHistory'),
    TSETMC.get_ticker_historical_shareholders: ('Shareholder', 'shareShareholder'),
    TSETMC.get_ticker_historical_trades_client_type: ('ClientType/GetClientTypeHistory', 'clientType'),
}


def historical_payload(field, code):
    isin, instrument_id, close = INSTRUMENTS[code]
    if field == 'trade':
        return [dict(insCode=None, dEven=0, nTran=3, hEven=90503, qTitTran=close * 4, pTran=close + 2,
                     qTitNgJ=0, iSensVarP='', pPhSeaCotJ=0, pPbSeaCotJ=0, iAnuTran=0, xqVarPJDrPRf=0,
                     canceled=1)]
    if field == 'instrumentHistory':
        return dict(insCode='0', cIsin=isin, instrumentID=instrument_id, dEven=int(DAY), zTitad=close * 100)
    if field == 'shareShareholder':
        return [dict(shareHolderID=3, shareHolderName=f'Holder {close}', cIsin=isin,
                     dEven=int(DAY), numberOfShares=close * 2, perOfShares=2.5,
                     change='', changeAmount=0, shareHolderShareID=1)]
    record = dict(recDate=int(DAY), insCode=int(code) if code == SECOND else code)
    for side in ('buy', 'sell'):
        for offset, key in enumerate(('I_Volume', 'N_Volume', 'I_Value', 'N_Value', 'I_Count', 'N_Count')):
            record[f'{side}_{key}'] = close + offset + (10 if side == 'sell' else 0)
    return record


@pytest.fixture
def history_provider(monkeypatch):
    routes = {
        SEARCH_URL + 'TEST': {'instrumentSearch': [search_row(FIRST)]},
    }
    for code, (isin, instrument_id, close) in INSTRUMENTS.items():
        routes[DAILY_URL + code + '/0'] = {'closingPriceDaily': [
            dict(daily(), insCode=code, pClosing=close, pDrCotVal=close + 1)
        ]}
        routes[BASE_URL + 'Instrument/GetInstrumentInfo/' + code] = {'instrumentInfo': {
            'insCode': code, 'cIsin': isin, 'instrumentID': instrument_id,
        }}
        for path, field in READERS.values():
            suffix = '' if field == 'trade' else '/' + DAY
            routes[f'{BASE_URL}{path}/{code}{suffix}'] = {field: historical_payload(field, code)}

    def get(url, timeout):
        assert timeout == 15
        assert url in routes, f'Unexpected request to {url}'
        payload = routes[url]
        if isinstance(payload, Exception):
            raise payload
        if isinstance(payload, Mock):
            return payload
        return response(payload)

    requests = Mock(side_effect=get)
    monkeypatch.setattr(TSETMC.requests, 'get', requests)
    return routes, requests


@pytest.mark.parametrize('reader', READERS)
@pytest.mark.parametrize('selection', ['name positional', 'name keyword', 'code only', 'combined', 'conflicting name'])
def test_historical_reader_selects_exact_instrument_and_preserves_output(history_provider, reader, selection):
    routes, get = history_provider
    path, field = READERS[reader]
    by_name = selection.startswith('name')
    code = SECOND if selection in ('combined', 'conflicting name') else FIRST
    close = INSTRUMENTS[code][2]
    if selection in ('code only', 'combined'):
        routes[SEARCH_URL + 'TEST']['instrumentSearch'].append(search_row(SECOND))

    worker = () if field == 'trade' else (1,)
    worker_kw = {} if field == 'trade' else {'_max_workers': 1}
    if selection == 'name positional':
        result = reader('TEST', *worker)
    elif selection == 'name keyword':
        result = reader(ticker='TEST', **worker_kw)
    elif selection == 'code only':
        result = reader(ticker_instrument_code=code, **worker_kw)
    else:
        result = reader('TEST', *worker, ticker_instrument_code=code)

    calls = [SEARCH_URL + 'TEST'] if by_name else []
    dated_index = None
    if field != 'trade':
        calls.append(DAILY_URL + code + '/0')
        dated_index = pd.Index([JALALI_DAY], name='JalaliDate')
    if field in ('instrumentHistory', 'shareShareholder'):
        calls.append(BASE_URL + 'Instrument/GetInstrumentInfo/' + code)
    suffix = '' if field == 'trade' else '/' + DAY
    calls.append(f'{BASE_URL}{path}/{code}{suffix}')
    assert [call.args[0] for call in get.call_args_list] == calls

    if field == 'trade':
        expected = pd.DataFrame({'TradeNumber': [3], 'Time': ['09:05:03'], 'TradeVolume': [close * 4],
                                 'Price': [close + 2], 'Canceled': pd.array([True], dtype='boolean')})
    elif field == 'instrumentHistory':
        expected = pd.DataFrame({'ClosingPrice': [close], 'NumberOfShares': [close * 100],
                                 'MarketCap': [close * close * 100]}, index=dated_index)
    elif field == 'shareShareholder':
        expected = pd.DataFrame({'ShareholderName': [f'Holder {close}'], 'NumberOfShares': [close * 2],
                                 'SharePercentage': [2.5], 'JalaliDate': [JALALI_DAY]})
    else:
        columns = [f'{investor}{side}{measure}' for side in ('Buy', 'Sell')
                   for measure in ('Volume', 'Value', 'Count') for investor in ('Retail', 'Institutional')]
        expected = pd.DataFrame([range(close, close + 6)], index=dated_index, columns=columns[:6])
        expected[columns[6:]] = [range(close + 10, close + 16)]
    pd.testing.assert_frame_equal(result, expected)


@pytest.mark.parametrize('reader', READERS)
@pytest.mark.parametrize('code', ['', ' 123', '1e10', '12/34', '۱۲۳', 1.0, False])
def test_invalid_explicit_code_does_not_fall_back_to_name(history_provider, reader, code):
    _, get = history_provider
    with pytest.raises(ValueError, match='ticker_instrument_code'):
        reader('TEST', ticker_instrument_code=code)
    get.assert_not_called()


@pytest.mark.parametrize('reader', READERS)
def test_historical_reader_requires_an_identifier(history_provider, reader):
    _, get = history_provider
    with pytest.raises(ValueError, match='ticker.*ticker_instrument_code'):
        reader()
    get.assert_not_called()


@pytest.mark.parametrize('reader', READERS)
def test_historical_reader_rejects_mismatched_response(history_provider, reader):
    routes, _ = history_provider
    path, field = READERS[reader]
    suffix = '' if field == 'trade' else '/' + DAY
    chosen = routes[f'{BASE_URL}{path}/{FIRST}{suffix}']
    other = historical_payload(field, SECOND)
    if field == 'trade':
        chosen[field].append(dict(other[0], insCode=SECOND))
    elif field == 'shareShareholder':
        chosen[field].extend(other)
    else:
        chosen[field] = other
    identity_field = {'instrumentHistory': 'instrumentID', 'shareShareholder': 'cIsin'}.get(field, 'insCode')
    with pytest.raises(ValueError, match=rf'mismatched {identity_field}'):
        reader(ticker_instrument_code=FIRST)


@pytest.mark.parametrize('reader', [TSETMC.get_ticker_historical_market_caps, TSETMC.get_ticker_historical_shareholders])
def test_metadata_must_match_requested_code_before_dated_requests(history_provider, reader):
    routes, get = history_provider
    info_url = BASE_URL + 'Instrument/GetInstrumentInfo/' + FIRST
    routes[info_url]['instrumentInfo']['insCode'] = SECOND
    with pytest.raises(ValueError, match='mismatched insCode'):
        reader(ticker_instrument_code=FIRST)
    assert [call.args[0] for call in get.call_args_list] == [DAILY_URL + FIRST + '/0', info_url]


@pytest.mark.parametrize(('reader', 'identity_field'), [
    (TSETMC.get_ticker_historical_market_caps, 'cIsin'),
    (TSETMC.get_ticker_historical_shareholders, 'cIsin'),
    (TSETMC.get_ticker_historical_trades_client_type, 'insCode'),
])
def test_required_response_identity_cannot_be_missing(history_provider, reader, identity_field):
    routes, _ = history_provider
    path, field = READERS[reader]
    record = routes[f'{BASE_URL}{path}/{FIRST}/{DAY}'][field]
    if field == 'shareShareholder':
        record = record[0]
    del record[identity_field]
    with pytest.raises(ValueError, match=rf'missing or invalid {identity_field}'):
        reader(ticker_instrument_code=FIRST)


def test_historical_market_cap_rejects_non_placeholder_wrong_code(history_provider):
    routes, _ = history_provider
    routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{DAY}']['instrumentHistory']['insCode'] = SECOND
    with pytest.raises(ValueError, match='mismatched insCode'):
        TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=FIRST)


@pytest.mark.parametrize('observed_date', [20261018, 20261016, None, 0, '2026-10-17', 20261017.5])
def test_market_cap_requires_share_count_for_requested_session(history_provider, observed_date):
    routes, _ = history_provider
    row = routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{DAY}']['instrumentHistory']
    row['dEven'] = observed_date

    result = TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=FIRST)

    assert result.index.tolist() == [JALALI_DAY]
    assert result.ClosingPrice.tolist() == [100]
    assert result[['NumberOfShares', 'MarketCap']].isna().all().all()


@pytest.mark.parametrize('status', [302, 403, 429, 503])
def test_market_cap_checks_http_status_before_parsing(history_provider, status):
    routes, _ = history_provider
    url = f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{DAY}'
    failed_response = Mock(status_code=status, **{'json.return_value': routes[url]})
    routes[url] = failed_response

    result = TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=FIRST)

    failed_response.json.assert_not_called()
    assert result.ClosingPrice.tolist() == [100]
    assert result[['NumberOfShares', 'MarketCap']].isna().all().all()


@pytest.mark.parametrize('shares', [None, 0, -1, True, 10.5, 'unknown', float('inf')])
def test_market_cap_rejects_invalid_share_counts(history_provider, shares):
    routes, _ = history_provider
    routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{DAY}']['instrumentHistory']['zTitad'] = shares

    result = TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=FIRST)

    assert result.ClosingPrice.tolist() == [100]
    assert result[['NumberOfShares', 'MarketCap']].isna().all().all()


def test_market_cap_uses_each_sessions_share_count_across_capital_increase(history_provider):
    routes, _ = history_provider
    prices = routes[DAILY_URL + FIRST + '/0']['closingPriceDaily']
    old_shares = historical_payload('instrumentHistory', FIRST)
    del old_shares['dEven']
    old_shares['lastDate'] = 0  # Live dated snapshots omit dEven and use this placeholder.
    routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{DAY}']['instrumentHistory'] = old_shares
    for day, close, shares in [(20261018, 51, 20_000.0), (20261019, 53, '20000')]:
        prices.append(dict(prices[0], dEven=day, pClosing=close))
        routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/{day}'] = {
            'instrumentHistory': dict(old_shares, zTitad=shares),
        }
    routes[f'{BASE_URL}Instrument/GetInstrumentHistory/{FIRST}/20261019']['instrumentHistory']['dEven'] = '20261019'

    result = TSETMC.get_ticker_historical_market_caps(ticker_instrument_code=FIRST)

    assert result[['ClosingPrice', 'NumberOfShares', 'MarketCap']].values.tolist() == [
        [100, 10_000, 1_000_000], [51, 20_000, 1_020_000], [53, 20_000, 1_060_000],
    ]


@pytest.mark.parametrize('reader', [r for r, (_, field) in READERS.items() if field != 'trade'])
def test_per_date_transport_failure_preserves_missing_observation(history_provider, reader):
    routes, _ = history_provider
    path, field = READERS[reader]
    routes[f'{BASE_URL}{path}/{FIRST}/{DAY}'] = HTTPError('503')
    if field == 'instrumentHistory':
        result = reader(ticker_instrument_code=FIRST)
        assert result.ClosingPrice.tolist() == [100]
        assert result[['NumberOfShares', 'MarketCap']].isna().all().all()
    else:
        with pytest.warns(RuntimeWarning, match=rf'{reader.__name__}.*1 of 1'):
            result = reader(ticker_instrument_code=FIRST)
        assert result.empty
