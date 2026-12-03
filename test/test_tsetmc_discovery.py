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


def catalogue(rows):
    return response({'indexCompany': [
        {'insCode': code, 'instrument': {'lVal18AFC': ticker, 'lVal30': name}}
        for code, ticker, name, _ in rows
    ]})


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


def expected_frame(urls, catalogues=ROWS):
    # Each source starts at index zero; concatenation deliberately retains it.
    rows = [row for url in urls for row in catalogues[url]]
    indexes = [i for url in urls for i in range(len(catalogues[url]))]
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


@pytest.mark.parametrize('failure', ['request', 'http', 'json', 'schema'])
def test_missing_details_keep_row_and_continue(discovery_provider, capsys, failure):
    original = discovery_provider.side_effect

    def get(url, timeout):
        if url == CODAL_URL + ROWS[TSE_URL][0][1]:
            if failure == 'request':
                raise requests.Timeout('metadata unavailable')
            if failure == 'http':
                rejected = response({'codalPublisher': DETAILS})
                rejected.raise_for_status.side_effect = requests.HTTPError('publisher unavailable')
                return rejected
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


@pytest.mark.parametrize('reverse', [False, True])
def test_original_audit_wrong_issuer_capital(discovery_provider, capsys, reverse):
    # The sole publisher response belongs to Issuer One. Issuer Two has a
    # distinct capital (3,400) that the symbol-only lookup cannot retrieve.
    issuers = [('111', 'SAME', 'Issuer One'), ('222', 'SAME', 'Issuer Two')]
    if reverse:
        issuers.reverse()
    rows = {TSE_URL: [(*issuers[0], 'TSE')], IFB_URL: [(*issuers[1], 'IFB')]}

    def get(url, timeout):
        if url in rows:
            return catalogue(rows[url])
        assert url == CODAL_URL + 'SAME'
        return response({'codalPublisher': dict(DETAILS, listedCapital='1200')})

    discovery_provider.side_effect = get
    result = fima.get_tickers(tse=True, ifb=True, details=True)
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS),
                                  expected_frame([TSE_URL, IFB_URL], rows).set_index('Ticker'))
    assert result[DETAIL_COLUMNS].isna().all().all(), result[['InstrumentCode', 'Capital']]
    assert discovery_provider.call_args_list == [call(TSE_URL, timeout=15), call(IFB_URL, timeout=15)]
    diagnostic, = capsys.readouterr().out.splitlines()
    assert 'Ambiguous TSETMC ticker' in diagnostic
    assert all(value in diagnostic for value in ('SAME', '111', '222'))


@pytest.mark.parametrize('market,source', [('TSE', TSE_URL), ('IFB', IFB_URL)])
@pytest.mark.parametrize('both_markets', [False, True])
@pytest.mark.parametrize('reverse', [False, True])
def test_nullable_integer_codes_keep_issuers_distinct(
        discovery_provider, capsys, market, source, both_markets, reverse):
    code = 32097828799138956
    issuers = [(code, 'SAME', 'Issuer One', market), (code + 1, 'SAME', 'Issuer Two', market)]
    if reverse:
        issuers.reverse()
    rows = {**ROWS, source: [*issuers, (None, 'OTHER', 'Unrelated missing code', market)]}
    urls = [TSE_URL, IFB_URL] if both_markets else [source]
    selection = {'tse': TSE_URL in urls, 'ifb': IFB_URL in urls}
    original = discovery_provider.side_effect

    def get(url, timeout):
        if url == source:
            return catalogue(rows[source])
        if url == CODAL_URL + 'SAME':
            return response({'codalPublisher': dict(DETAILS, displaySymbol='SAME', listedCapital='1200')})
        return original(url, timeout)

    discovery_provider.side_effect = get
    basic = fima.get_tickers(**selection)
    result = fima.get_tickers(**selection, details=True)

    expected = expected_frame(urls, rows)
    same = result.loc['SAME']
    assert same[DETAIL_COLUMNS].isna().all().all(), same[['InstrumentCode', 'Capital']]
    pd.testing.assert_frame_equal(basic, expected)
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS), expected.set_index('Ticker'))
    ordinary = [ticker for url in urls if url != source for _, ticker, _, _ in rows[url]]
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in [*urls, *urls, *(CODAL_URL + ticker for ticker in ordinary)]
    ]
    diagnostic, = [line for line in capsys.readouterr().out.splitlines() if 'Ambiguous TSETMC ticker' in line]
    assert f"'SAME'. Candidate instrument codes: {code}, {code + 1}." in diagnostic


@pytest.mark.parametrize('market,source', [('TSE', TSE_URL), ('IFB', IFB_URL)])
@pytest.mark.parametrize('labels', [('SAME', 'SAME'), ('پيك', '  پیک ')])
def test_within_market_collision_preserves_ordinary_enrichment(
        discovery_provider, capsys, market, source, labels):
    codes = ('000123', '98765432101234567')
    rows = {source: [(codes[0], labels[0], 'Issuer One', market),
                     ('000456', 'OTHER', 'Ordinary issuer', market),
                     (codes[1], labels[1], 'Issuer Two', market)]}
    capital = 9007199254740993

    def get(url, timeout):
        if url == source:
            return catalogue(rows[source])
        assert url == CODAL_URL + 'OTHER'
        return response({'codalPublisher': dict(DETAILS, displaySymbol='OTHER', listedCapital=str(capital))})

    discovery_provider.side_effect = get
    result = fima.get_tickers(market == 'TSE', market == 'IFB', True)
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS),
                                  expected_frame([source], rows).set_index('Ticker'))
    assert result.iloc[[0, 2]][DETAIL_COLUMNS].isna().all().all()
    assert result.iloc[1][DETAIL_COLUMNS].tolist() == [
        '12/29', 'Auditor', 'https://company.example', capital, 'Manufacturing'
    ]
    # Check via a Python scalar so a rounded float cannot pass NumPy's comparison.
    assert int(result['Capital'].iloc[1]) == capital
    assert discovery_provider.call_args_list == [call(source, timeout=15), call(CODAL_URL + 'OTHER', timeout=15)]
    diagnostic, = capsys.readouterr().out.splitlines()
    assert 'Ambiguous TSETMC ticker' in diagnostic
    assert all(code in diagnostic for code in codes)
    assert ('SAME' if labels[0] == 'SAME' else 'پیک') in diagnostic


@pytest.mark.parametrize('code', ['000123', 32097828799138957])
def test_repeated_instrument_reuses_one_valid_publisher_response(discovery_provider, capsys, code):
    rows = {TSE_URL: [(code, '  پيك ', 'Issuer One', 'TSE'),
                      (code, '  پيك ', 'Issuer One', 'TSE')],
            IFB_URL: [(str(code), 'پیک', 'Issuer One', 'IFB')]}

    def get(url, timeout):
        if url in rows:
            return catalogue(rows[url])
        assert url == CODAL_URL + 'پيك'
        # Official responses can have a Codal symbol different from displaySymbol.
        return response({'codalPublisher': dict(DETAILS, symbol='CODAL-ALIAS', displaySymbol='پیک', listedCapital=0)})

    discovery_provider.side_effect = get
    result = fima.get_tickers(details=True)
    expected = expected_frame([TSE_URL, IFB_URL], rows).set_index('Ticker')
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS), expected)
    assert result[DETAIL_COLUMNS].values.tolist() == [
        ['12/29', 'Auditor', 'https://company.example', 0, 'Manufacturing']
    ] * 3
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in (TSE_URL, IFB_URL, CODAL_URL + 'پيك')
    ]
    assert capsys.readouterr().out == ''


@pytest.mark.parametrize('malformed', [
    None, [], {}, dict(DETAILS, listedCapital='invalid'), dict(DETAILS, listedCapital=True),
    dict(DETAILS, listedCapital='inf'), dict(DETAILS, website={'url': 'https://company.example'}),
    {key: value for key, value in DETAILS.items() if key != 'activitySubject'},
    dict(DETAILS, displaySymbol='UNRELATED'),
], ids=['null', 'list', 'empty', 'bad-capital', 'boolean-capital', 'infinite-capital',
        'bad-website', 'incomplete', 'contradictory-display-symbol'])
def test_invalid_publisher_is_discarded_atomically(discovery_provider, capsys, malformed):
    original = discovery_provider.side_effect
    rejected_url = CODAL_URL + ROWS[TSE_URL][0][1]

    def get(url, timeout):
        if url == rejected_url:
            return response({'codalPublisher': malformed})
        if url == CODAL_URL + 'TSE2':
            return response({'codalPublisher': dict(DETAILS, listedCapital=None, website=None)})
        return original(url, timeout)

    discovery_provider.side_effect = get
    result = fima.get_tickers(details=True)
    pd.testing.assert_frame_equal(result.drop(columns=DETAIL_COLUMNS),
                                  expected_frame([TSE_URL, IFB_URL]).set_index('Ticker'))
    assert result.iloc[0][DETAIL_COLUMNS].isna().all()
    assert pd.isna(result.iloc[1]['Capital']) and pd.isna(result.iloc[1]['Website'])
    assert result.iloc[1]['ActivitySubject'] == 'Manufacturing'
    assert result.iloc[2]['Capital'] == 1200
    assert discovery_provider.call_args_list == [
        call(url, timeout=15) for url in [TSE_URL, IFB_URL, *[CODAL_URL + t for t in result.index]]
    ]
    diagnostic, = capsys.readouterr().out.splitlines()
    assert ROWS[TSE_URL][0][1] in diagnostic
    if isinstance(malformed, dict) and 'displaySymbol' in malformed:
        assert 'UNRELATED' in diagnostic and '000123' in diagnostic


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
