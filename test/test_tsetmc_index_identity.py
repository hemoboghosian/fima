import json
import warnings

import pandas as pd
import pytest
import requests

from fima import TSETMC


INDEX_URL = 'https://cdn.tsetmc.com/api/Index/'
CATALOG_URL = INDEX_URL + 'GetIndexB1LastAll/SelectedIndexes/'
COMPANIES_URL = 'https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/'
NAME = 'Chosen index'
LARGE_CODE = '32097828799138957'


def daily_row(code='111', day=20261017, level=103.125):
    return dict(insCode=code, dEven=day, xNivInuClMresIbs=level,
                xNivInuPbMresIbs=888, xNivInuPhMresIbs=999)


def intraday_row(code='111', day=20261017, level=103.125):
    return dict(insCode=code, dEven=day, xDrNivJIdx004=level,
                xPhNivJIdx004=999, xPbNivJIdx004=888, hEven='103000',
                xVarIdxJRfV=1.5, last=False, indexChange=0,
                lVal30=None, c1=0, c2=0, c3=0, c4=0)


HISTORIES = [
    pytest.param(TSETMC.get_index_historical_data, 'GetIndexB2History', 'indexB2', daily_row, id='daily'),
    pytest.param(TSETMC.get_index_last_intraday_data, 'GetIndexB1LastDay', 'indexB1', intraday_row, id='intraday'),
]
history_cases = pytest.mark.parametrize('reader,endpoint,member,row', HISTORIES)


def response(url, payload, status=200):
    result = requests.Response()
    result.url = url
    result.status_code = status
    result._content = json.dumps(payload).encode('utf-8')
    return result


def serve(monkeypatch, catalog_codes, endpoint_url, payload, status=200, *, extra_catalog=()):
    catalogs = [[dict(intraday_row(code), lVal30=NAME) for code in catalog_codes], list(extra_catalog)]
    calls = []

    def get(url, timeout):
        assert timeout == 15
        calls.append(url)
        if url in (CATALOG_URL + '1', CATALOG_URL + '2'):
            return response(url, {'indexB1': catalogs[int(url[-1]) - 1]})
        assert endpoint_url is not None, f'Selection made an unexpected history request: {url}'
        assert url == endpoint_url
        return response(url, payload, status)

    monkeypatch.setattr(TSETMC.requests, 'get', get)
    return calls


@history_cases
def test_original_audit_wrong_index_level_999(monkeypatch, reader, endpoint, member, row):
    source = row('222', level=999)
    if member == 'indexB1':
        source['lVal30'] = 'Other index'
    url = INDEX_URL + endpoint + '/111'
    calls = serve(monkeypatch, ['111'], url, {member: [source]})

    with pytest.raises(ValueError, match=rf"{endpoint}.*111.*mismatched insCode.*222"):
        reader(NAME)

    assert calls == [CATALOG_URL + '1', CATALOG_URL + '2', url]


@history_cases
@pytest.mark.parametrize('code,matching_representation', [(LARGE_CODE, int(LARGE_CODE)), ('000111', '000111')])
@pytest.mark.parametrize('catalog_count', [1, 2])
def test_exact_codes_financial_values_dates_and_order(
    monkeypatch, reader, endpoint, member, row, code, matching_representation, catalog_count,
):
    first = row(matching_representation, level=103.125)
    last = row(code, 20261014 if member == 'indexB2' else 20261017, 100.25)
    if member == 'indexB1':
        last.update(hEven=90503, xPbNivJIdx004=97.125, xPhNivJIdx004=125.25, xVarIdxJRfV=-0.375)
    url = INDEX_URL + endpoint + '/' + code
    # A null code under another name must not round a large integer in the catalog.
    calls = serve(monkeypatch, [matching_representation] * catalog_count, url, {member: [first, last]},
                  extra_catalog=[dict(intraday_row(None), lVal30='Another index')])

    result = reader(NAME)

    assert result.IndexValue.tolist() == [103.125, 100.25]
    if member == 'indexB2':
        assert result.columns.tolist() == ['IndexValue']
        assert result.index.name == 'JalaliDate'
        assert result.index.tolist() == ['1405-07-25', '1405-07-22']
    else:
        assert result.columns.tolist() == [
            'JalaliDate', 'Time', 'IndexValue', 'LowIndexValue', 'HighIndexValue', 'PercentageChange',
        ]
        assert result.index.equals(pd.RangeIndex(2))
        assert result.JalaliDate.tolist() == ['1405-07-25', '1405-07-25']
        assert result.Time.tolist() == ['10:30:00', '09:05:03']
        assert result.LowIndexValue.tolist() == [888, 97.125]
        assert result.HighIndexValue.tolist() == [999, 125.25]
        assert result.PercentageChange.tolist() == [1.5, -0.375]
    assert calls == [CATALOG_URL + '1', CATALOG_URL + '2', url]


@history_cases
@pytest.mark.parametrize('observed', [
    int(LARGE_CODE) + 1, None, '', 'not-a-code', ' 32097828799138957',
    float(LARGE_CODE), True, '0', 0,
])
def test_invalid_or_different_identity_in_later_row(monkeypatch, reader, endpoint, member, row, observed):
    url = INDEX_URL + endpoint + '/' + LARGE_CODE
    # Invalid financial data in row one shows identity is checked before financial parsing.
    serve(monkeypatch, [LARGE_CODE], url, {member: [row(LARGE_CODE, level='bad value'), row(observed)]})

    with pytest.raises(ValueError) as error:
        reader(NAME)

    assert endpoint in str(error.value)
    assert LARGE_CODE in str(error.value)
    assert 'insCode' in str(error.value)
    assert repr(observed) in str(error.value)


@history_cases
def test_missing_identity_in_later_row(monkeypatch, reader, endpoint, member, row):
    missing = row()
    del missing['insCode']
    serve(monkeypatch, ['111'], INDEX_URL + endpoint + '/111', {member: [row(), missing]})

    with pytest.raises(ValueError, match=rf'{endpoint}.*111.*missing insCode'):
        reader(NAME)


@pytest.mark.parametrize('opt_in', [False, True])
def test_unverifiable_official_intraday_shape(monkeypatch, opt_in):
    url = INDEX_URL + 'GetIndexB1LastDay/' + LARGE_CODE
    rows = [
        dict(intraday_row(None, day=20261202, level=9390582.26), hEven=170000,
             xPhNivJIdx004=9390582.31, xPbNivJIdx004=9310176.77, xVarIdxJRfV=2.378),
        dict(intraday_row(None, day=20261202, level=9172458.83), hEven=83000,
             xPhNivJIdx004=0.0, xPbNivJIdx004=0.0, xVarIdxJRfV=0.0),
    ]
    calls = serve(monkeypatch, [LARGE_CODE], url, {'indexB1': rows})

    if not opt_in:
        with pytest.raises(ValueError, match=r'GetIndexB1LastDay.*unverifiable insCode None'):
            TSETMC.get_index_last_intraday_data(NAME)
        return

    with pytest.warns(RuntimeWarning, match=rf'{NAME}.*{LARGE_CODE}.*omitted.*independently verified.*opted in') as caught:
        result = TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=True)
    runtime_warnings = [item for item in caught if issubclass(item.category, RuntimeWarning)]
    assert len(runtime_warnings) == 1
    assert runtime_warnings[0].filename == __file__
    assert result.to_dict('records') == [
        dict(JalaliDate='1405-09-11', Time='17:00:00', IndexValue=9390582.26,
             LowIndexValue=9310176.77, HighIndexValue=9390582.31, PercentageChange=2.378),
        dict(JalaliDate='1405-09-11', Time='08:30:00', IndexValue=9172458.83,
             LowIndexValue=0.0, HighIndexValue=0.0, PercentageChange=0.0),
    ]
    assert result.index.equals(pd.RangeIndex(2))
    assert result.attrs['Retrieval'] == dict(
        RequestedIndex=NAME, RequestedInstrumentCode=LARGE_CODE, SourceURL=url,
        SourceReportedTradingDate='2026-12-02', IdentityStatus='Unverified',
    )
    assert calls == [CATALOG_URL + '1', CATALOG_URL + '2', url]


@pytest.mark.parametrize('opt_in', [False, True])
def test_intraday_matching_code_returns_without_unverified_metadata(monkeypatch, opt_in):
    rows = [dict(intraday_row(111), lVal30=NAME), intraday_row()]
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', {'indexB1': rows})
    with warnings.catch_warnings(record=True) as caught:
        result = TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=opt_in)
    assert not any(issubclass(item.category, RuntimeWarning) for item in caught)
    assert 'Retrieval' not in result.attrs
    assert result.IndexValue.tolist() == [103.125, 103.125]


def test_original_intraday_wrong_index_with_opt_in(monkeypatch):
    wrong_index = dict(intraday_row('222', level=999), lVal30='Other index')
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', {'indexB1': [wrong_index]})
    with pytest.raises(ValueError, match=r'GetIndexB1LastDay.*111.*mismatched insCode.*222'):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=True)


@pytest.mark.parametrize('opt_in', [False, True])
@pytest.mark.parametrize('code', [None, '111'])
def test_contradictory_intraday_name_is_rejected(monkeypatch, opt_in, code):
    row = dict(intraday_row(code), lVal30='Other index')
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', {'indexB1': [row]})
    with pytest.raises(ValueError, match=r'GetIndexB1LastDay.*(lVal30|unverifiable insCode)'):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=opt_in)


@pytest.mark.parametrize('field', ['insCode', 'lVal30', 'xPbNivJIdx004'])
def test_intraday_opt_in_requires_input_fields(monkeypatch, field):
    row = intraday_row(None)
    del row[field]
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', {'indexB1': [row]})
    with pytest.raises(ValueError, match=field):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=True)


@pytest.mark.parametrize('change,match', [
    ({'insCode': ''}, 'insCode'), ({'insCode': 'null'}, 'insCode'),
    ({'insCode': 111}, 'insCode'), ({'insCode': '222'}, 'insCode'),
    ({'lVal30': 'Chosen index'}, 'lVal30'), ({'lVal30': []}, 'lVal30'),
    ({'dEven': None}, 'date'), ({'dEven': 20260230}, 'date'),
    ({'dEven': 20261018}, 'session'),
    ({'hEven': None}, 'time'), ({'hEven': 236000}, 'time'),
    ({'xDrNivJIdx004': None}, 'financial'), ({'xVarIdxJRfV': 'inf'}, 'financial'),
    ({'xPbNivJIdx004': []}, 'financial'),
])
def test_intraday_opt_in_rejects_unexpected_or_invalid_rows(monkeypatch, change, match):
    first = intraday_row(None)
    last = first | change
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', {'indexB1': [first, last]})
    with warnings.catch_warnings(record=True) as caught, pytest.raises(ValueError, match=match):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=True)
    assert not any(issubclass(item.category, RuntimeWarning) for item in caught)


@pytest.mark.parametrize('value', [1, 'true', [], None])
def test_intraday_opt_in_requires_boolean(monkeypatch, value):
    calls = serve(monkeypatch, ['111'], None, None)
    with pytest.raises(TypeError, match='allow_unverified_identity.*bool'):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=value)
    assert not calls


@pytest.mark.parametrize('status,payload,error', [
    (503, {'indexB1': [intraday_row(None)]}, requests.HTTPError),
    (200, {'indexB1': intraday_row(None)}, ValueError),
    (200, {'indexB1': []}, KeyError),
])
def test_intraday_opt_in_preserves_response_failures(monkeypatch, status, payload, error):
    serve(monkeypatch, ['111'], INDEX_URL + 'GetIndexB1LastDay/111', payload, status)
    with warnings.catch_warnings(record=True) as caught, pytest.raises(error):
        TSETMC.get_index_last_intraday_data(NAME, allow_unverified_identity=True)
    assert not any(issubclass(item.category, RuntimeWarning) for item in caught)


@history_cases
def test_leading_zeros_cannot_be_inferred_from_numeric_code(monkeypatch, reader, endpoint, member, row):
    serve(monkeypatch, ['000111'], INDEX_URL + endpoint + '/000111', {member: [row(111)]})

    with pytest.raises(ValueError, match=r"000111.*mismatched insCode"):
        reader(NAME)


@pytest.mark.parametrize('reader', [
    TSETMC.get_index_historical_data, TSETMC.get_index_last_intraday_data, TSETMC.get_index_companies,
])
@pytest.mark.parametrize('name,codes,error,match', [
    ('chosen index', ['111'], KeyError, 'chosen index'),
    (NAME, ['111', '222'], ValueError, 'Ambiguous.*111.*222'),
    (NAME, ['111', None], ValueError, 'missing or invalid.*InstrumentCode'),
    (NAME, ['incorrect'], ValueError, 'missing or invalid.*InstrumentCode'),
    (NAME, [111.0], ValueError, 'missing or invalid.*InstrumentCode'),
    (NAME, [' 111'], ValueError, 'missing or invalid.*InstrumentCode'),
    (NAME, [0], ValueError, 'missing or invalid.*InstrumentCode'),
])
def test_selection_rejects_before_requesting_observations(monkeypatch, reader, name, codes, error, match):
    calls = serve(monkeypatch, codes, None, None)

    with pytest.raises(error, match=match):
        reader(name)

    assert calls == [CATALOG_URL + '1', CATALOG_URL + '2']


@history_cases
@pytest.mark.parametrize('status', [302, 429, 503])
def test_http_error_cannot_pass_as_valid_history(monkeypatch, reader, endpoint, member, row, status):
    serve(monkeypatch, ['111'], INDEX_URL + endpoint + '/111', {member: [row()]}, status)

    with pytest.raises(requests.HTTPError, match=str(status)):
        reader(NAME)


@history_cases
@pytest.mark.parametrize('bad_response', [None, {}, 'dict', 'scalar_row', 'missing_date'])
def test_malformed_envelopes_and_rows(monkeypatch, reader, endpoint, member, row, bad_response):
    payloads = {
        'dict': {member: row()},
        'scalar_row': {member: [row(), 7]},
        'missing_date': {member: [row(), {k: v for k, v in row().items() if k != 'dEven'}]},
    }
    payload = payloads[bad_response] if isinstance(bad_response, str) else bad_response
    serve(monkeypatch, ['111'], INDEX_URL + endpoint + '/111', payload)

    with pytest.raises(ValueError, match=endpoint):
        reader(NAME)


@history_cases
def test_empty_collection_retains_legacy_failure(monkeypatch, reader, endpoint, member, row):
    serve(monkeypatch, ['111'], INDEX_URL + endpoint + '/111', {member: []})

    with pytest.raises(KeyError, match='GregorianDate'):
        reader(NAME)


@pytest.mark.parametrize('include_history', [False, True])
def test_companies_keeps_separate_constituent_identity(monkeypatch, include_history):
    constituent = dict.fromkeys(('instrumentState', 'lastHEven', 'finalLastDate', 'nvt', 'mop',
                                 'pRedTran', 'thirtyDayClosingHistory', 'last', 'id', 'dEven',
                                 'hEven', 'iClose', 'yClose'), 0)
    constituent.update(instrument={'lVal18AFC': 'STOCK', 'lVal30': 'Issuer'}, insCode='222',
                       priceChange=8, priceMin=95, priceMax=117, priceYesterday=100, priceFirst=101,
                       pClosing=108, pDrCotVal=110, zTotTran=7, qTotTran5J=250, qTotCap=27000)
    payload = {'indexCompany': [constituent],
               'relatedCompanyThirtyDayHistory': [dict(insCode='222', dEven=20261017, pClosing=108)]}
    url = COMPANIES_URL + '000111'
    calls = serve(monkeypatch, ['000111', '000111'], url, payload)

    quotes, history = TSETMC.get_index_companies(NAME, thirty_days_history=include_history)

    assert quotes.index.tolist() == ['STOCK']
    assert quotes.loc['STOCK', 'InstrumentCode'] == '222'
    assert quotes.loc['STOCK', 'ClosingPrice'] == 108
    if include_history:
        assert history.to_dict('records') == [dict(Ticker='STOCK', JalaliDate='1405-07-25', ClosingPrice=108)]
    else:
        assert history.empty and history.columns.empty
    assert calls == [CATALOG_URL + '1', CATALOG_URL + '2', url]


@pytest.mark.parametrize('include_history', [False, True])
def test_companies_preserves_nullable_integer_codes(monkeypatch, include_history):
    constituent = dict.fromkeys(('instrumentState', 'lastHEven', 'finalLastDate', 'nvt', 'mop',
                                 'pRedTran', 'thirtyDayClosingHistory', 'last', 'id', 'dEven',
                                 'hEven', 'iClose', 'yClose'), 0)
    constituent.update(priceChange=8, priceMin=95, priceMax=117, priceYesterday=100, priceFirst=101,
                       pClosing=108, pDrCotVal=110, zTotTran=7, qTotTran5J=250, qTotCap=27000)
    code = 32097828799138956
    payload = {
        'indexCompany': [dict(constituent, insCode=value, instrument={'lVal18AFC': ticker, 'lVal30': ticker})
                         for ticker, value in [('FIRST', code), ('SECOND', code + 1), ('OTHER', None)]],
        'relatedCompanyThirtyDayHistory': [dict(insCode=value, dEven=20261017, pClosing=price)
                                          for value, price in [(code + 1, 107), (code, 110)]],
    }
    serve(monkeypatch, ['000111'], COMPANIES_URL + '000111', payload)

    quotes, history = TSETMC.get_index_companies(NAME, thirty_days_history=include_history)

    assert quotes.index.tolist() == ['FIRST', 'SECOND', 'OTHER']
    assert quotes['InstrumentCode'].iloc[:2].tolist() == [str(code), str(code + 1)]
    assert pd.isna(quotes.loc['OTHER', 'InstrumentCode'])
    assert quotes['TradeValue'].tolist() == [27000, 27000, 27000]
    if include_history:
        assert history.to_dict('records') == [
            dict(Ticker='SECOND', JalaliDate='1405-07-25', ClosingPrice=107),
            dict(Ticker='FIRST', JalaliDate='1405-07-25', ClosingPrice=110),
        ]
    else:
        assert history.empty and history.columns.empty
