from unittest.mock import Mock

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
