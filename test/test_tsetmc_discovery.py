"""Deterministic selected-constituent discovery and default-market contracts."""
from copy import deepcopy
from unittest.mock import Mock, call

import pandas as pd
import pytest
import requests

import fima
from fima import TSETMC


TSE_URL = 'https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/32097828799138957'
IFB_URL = 'https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/43685683301327984'
CODAL_URL = 'https://cdn.tsetmc.com/api/Codal/GetCodalPublisherBySymbol/'
ROWS = {
    TSE_URL: [('000123', 'پيك', 'شركت اول', 'TSE'),
              ('98765432101234567', 'TSE2', 'Second company', 'TSE')],
    IFB_URL: [('000456', 'IFB1', 'Third company', 'IFB')],
}
DETAILS = {'financialYear': '12/29', 'auditorName': 'Auditor',
           'website': 'https://company.example', 'listedCapital': '1,200',
           'activitySubject': 'Manufacturing'}
DETAIL_COLUMNS = ['FiscalYear', 'Auditor', 'Website', 'Capital', 'ActivitySubject']


def response(payload):
    return Mock(json=Mock(return_value=deepcopy(payload)))


@pytest.fixture
def discovery_provider(monkeypatch):
    def get(url, timeout):
        assert timeout == 15
        if url in ROWS:
            return response({'indexCompany': [
                {'insCode': code, 'instrument': {'lVal18AFC': ticker, 'lVal30': name},
                 'pClosing': 100, 'qTotTran5J': 20}
                for code, ticker, name, _ in ROWS[url]
            ]})
        if url in [CODAL_URL + row[1] for rows in ROWS.values() for row in rows]:
            return response({'codalPublisher': DETAILS})
        pytest.fail(f'Unexpected HTTP request: {url}')

    get_mock = Mock(side_effect=get)
    monkeypatch.setattr(TSETMC.requests, 'get', get_mock)
    monkeypatch.setattr(requests.Session, 'send',
                        Mock(side_effect=AssertionError('Live HTTP is forbidden')))
    return get_mock


def expected_frame(urls):
    # Each source starts at index zero; concatenation deliberately retains it.
    rows = [row for url in urls for row in ROWS[url]]
    indexes = [i for url in urls for i in range(len(ROWS[url]))]
    # The existing empty-frame concatenation retains object columns even with
    # pandas 3 string inference; assert that schema explicitly across versions.
    result = pd.DataFrame(rows, columns=['InstrumentCode', 'Ticker', 'InstrumentName', 'Market'],
                          index=indexes, dtype=object)
    result['InstrumentCode'] = result['InstrumentCode'].astype('string')
    return result


@pytest.mark.parametrize('args,kwargs,urls', [
    ((), {}, [TSE_URL, IFB_URL]),
    ((True, True, False), {}, [TSE_URL, IFB_URL]),
    ((), {'tse': True, 'ifb': True}, [TSE_URL, IFB_URL]),
    ((True, False), {}, [TSE_URL]),
    ((False, True), {}, [IFB_URL]),
    ((True,), {}, [TSE_URL, IFB_URL]),
    ((False,), {}, [IFB_URL]),
    ((), {'tse': True}, [TSE_URL, IFB_URL]),
    ((), {'ifb': True}, [TSE_URL, IFB_URL]),
    ((), {'ifb': False}, [TSE_URL]),
    ((), {'tse': False}, [IFB_URL]),
])
def test_market_selection_schema_identity_and_request_counts(discovery_provider, args, kwargs, urls):
    result = fima.get_tickers(*args, **kwargs)
    pd.testing.assert_frame_equal(result, expected_frame(urls))
    assert discovery_provider.call_args_list == [call(url, timeout=15) for url in urls]
    assert fima.get_tickers is TSETMC.get_tickers


def test_default_equals_explicit_both_markets(discovery_provider):
    default = fima.get_tickers()
    explicit = fima.get_tickers(True, True, False)
    pd.testing.assert_frame_equal(default, explicit)
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in [TSE_URL, IFB_URL, TSE_URL, IFB_URL]
    ]


@pytest.mark.parametrize('details', [False, True])
def test_both_false_is_columnless_empty_with_diagnostic_and_no_http(
        discovery_provider, capsys, details):
    pd.testing.assert_frame_equal(fima.get_tickers(False, False, details), pd.DataFrame())
    assert capsys.readouterr().out == 'At least one of ifb and tse must be True\n'
    discovery_provider.assert_not_called()


@pytest.mark.parametrize('kwargs', [{'details': True}, {'tse': True, 'ifb': True, 'details': True}])
def test_details_preserve_metadata_schema_index_and_per_ticker_requests(discovery_provider, kwargs):
    result = fima.get_tickers(**kwargs)
    expected = expected_frame([TSE_URL, IFB_URL]).set_index('Ticker')
    for column, value in zip(DETAIL_COLUMNS, ['12/29', 'Auditor', 'https://company.example',
                                            1200, 'Manufacturing']):
        expected[column] = pd.Series(value, index=expected.index,
                                     dtype=object if isinstance(value, str) else 'int64')
    pd.testing.assert_frame_equal(result, expected)
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in
        [TSE_URL, IFB_URL, *[CODAL_URL + ticker for ticker in expected.index]]
    ]


@pytest.mark.parametrize('failure', ['request', 'json', 'schema'])
def test_missing_details_keep_row_and_continue(discovery_provider, capsys, failure):
    original = discovery_provider.side_effect

    def get(url, timeout):
        if url == CODAL_URL + ROWS[TSE_URL][0][1]:
            if failure == 'request':
                raise requests.Timeout('metadata unavailable')
            if failure == 'json':
                return Mock(json=Mock(side_effect=ValueError('bad metadata JSON')))
            return response({})
        return original(url, timeout)

    discovery_provider.side_effect = get
    result = fima.get_tickers(details=True)
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS),
                                  expected_frame([TSE_URL, IFB_URL]).set_index('Ticker'))
    assert result.iloc[0][DETAIL_COLUMNS].isna().all()
    assert result.iloc[1]['Capital'] == 1200
    assert result.iloc[2]['ActivitySubject'] == 'Manufacturing'
    assert capsys.readouterr().out == f'There is no info related to {ROWS[TSE_URL][0][1]}.\n'
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in [TSE_URL, IFB_URL, *[CODAL_URL + t for t in result.index]]
    ]


@pytest.mark.parametrize('failed_url', [TSE_URL, IFB_URL])
@pytest.mark.parametrize('failure,error', [('request', requests.Timeout),
                                         ('json', ValueError), ('schema', KeyError)])
def test_initial_provider_failures_propagate(discovery_provider, failed_url, failure, error):
    original = discovery_provider.side_effect

    def get(url, timeout):
        if url == failed_url:
            if failure == 'request':
                raise requests.Timeout('source unavailable')
            if failure == 'json':
                return Mock(json=Mock(side_effect=ValueError('bad source JSON')))
            return response({})
        return original(url, timeout)

    discovery_provider.side_effect = get
    with pytest.raises(error):
        fima.get_tickers()
    urls = [TSE_URL] if failed_url == TSE_URL else [TSE_URL, IFB_URL]
    assert discovery_provider.call_args_list == [call(url, timeout=15) for url in urls]
