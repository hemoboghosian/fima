import json
import warnings

import pandas as pd
import pytest
import requests

from fima import IFB


def retrieval_warnings(seen, reader):
    return [item for item in seen if item.category is RuntimeWarning
            and reader.__name__ in str(item.message)]


@pytest.fixture(params=[
    ('equally_weighted_total', 'getTotalSameWeightIndexHistory'),
    ('equally_weighted_price', 'getSameWeightPriceIndexHistory'),
    ('price', 'getPriceIndexHistory'),
    ('total', 'getIndexHistory'),
    ('total_sukuk', 'GetWeightedIndexHistory'),
])
def index_reader(request, monkeypatch):
    index, method = request.param
    reader = getattr(IFB, f'get_ifb_{index}_index_historical_data')
    url = f'https://ifb.ir/HistoricalInstrumentData.asmx/{method}'

    def install(payload, *, status=200):
        def post(request_url, headers, timeout):
            assert request_url == url
            assert headers['Content-Type'] == 'application/json; charset=utf-8'
            assert timeout == 30
            if isinstance(payload, Exception):
                raise payload
            response = requests.Response()
            response.status_code = status
            response._content = payload if isinstance(payload, bytes) else json.dumps(payload).encode('ascii')
            return response
        monkeypatch.setattr(IFB.requests, 'post', post)

    def wrap(rows):
        return {'d': [rows] if index == 'total_sukuk' else rows}

    return reader, install, wrap


@pytest.mark.parametrize('empty', [False, True])
def test_index_success_and_explicit_empty_preserve_schema_and_source_order(index_reader, empty):
    reader, install, wrap = index_reader
    # Dates are descending with a gap. Zero is a supplied value in the fixture.
    rows = [] if empty else [[1792281600000, 123.25], [1792108800000, 0.0]]
    install(wrap(rows))

    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter('always')
        frame = reader()

    assert not retrieval_warnings(seen, reader)
    assert frame.attrs['Retrieval'] == {'Status': 'Empty' if empty else 'Success'}
    assert frame.columns.tolist() == ['IndexValue', 'GregorianDate', 'JalaliDate']
    assert str(frame.GregorianDate.dtype) == 'datetime64[ns]'
    if empty:
        assert frame.empty
    else:
        assert frame.IndexValue.tolist() == [123.25, 0.0]
        assert frame.GregorianDate.tolist() == [pd.Timestamp('2026-10-18'), pd.Timestamp('2026-10-16')]
        assert frame.JalaliDate.tolist() == ['1405-07-26', '1405-07-24']


@pytest.mark.parametrize('failure,reason', [
    ('timeout', 'request timed out'),
    ('connection', 'transport failure (ConnectionError)'),
    ('http', 'HTTP 503'),
    ('redirect', 'HTTP 302'),
    ('json', 'invalid JSON'),
    ('missing', 'missing result member d'),
    ('null', 'invalid result structure'),
    ('malformed', 'invalid result structure'),
    ('row-shape', 'invalid index record'),
    ('null-level', 'invalid index record'),
    ('invalid-level', 'invalid index record'),
    ('invalid-date', 'invalid index record'),
    ('source-error', 'source reported an error'),
])
def test_index_failures_warn_and_keep_columnless_empty_frame(index_reader, failure, reason):
    reader, install, wrap = index_reader
    valid = wrap([[1792281600000, 123.25]])
    payloads = {
        'timeout': requests.Timeout(),
        'connection': requests.ConnectionError('do not expose transport details'),
        'http': valid, 'redirect': valid, 'json': b'not JSON', 'missing': {},
        'null': {'d': None}, 'malformed': {'d': {'data': []}},
        'row-shape': wrap([[1792281600000, 123.25], [1792108800000]]),
        'null-level': wrap([[1792281600000, None]]),
        'invalid-level': wrap([[1792281600000, 'not a number']]),
        'invalid-date': wrap([[10**14, 123.25]]),
        'source-error': dict(wrap([]), Message='private message', ExceptionType='System.Exception'),
    }
    install(payloads[failure], status={'http': 503, 'redirect': 302}.get(failure, 200))

    with pytest.warns(RuntimeWarning, match=rf'{reader.__name__}.*empty frame.*market observations') as seen:
        frame = reader()

    matched = retrieval_warnings(seen, reader)
    assert len(matched) == 1
    assert reason in str(matched[0].message)
    assert 'private message' not in str(matched[0].message)
    assert 'do not expose transport details' not in str(matched[0].message)
    pd.testing.assert_frame_equal(frame, pd.DataFrame())
    assert frame.attrs['Retrieval'] == {'Status': 'Failed', 'FailureReason': reason}


@pytest.mark.parametrize('data', [[], [[1792281600000, 123.25]], [None]])
def test_total_sukuk_requires_nested_series(data, monkeypatch):
    response = requests.Response()
    response.status_code = 200
    response._content = json.dumps({'d': data}).encode('ascii')
    monkeypatch.setattr(IFB.requests, 'post', lambda *args, **kwargs: response)

    with pytest.warns(RuntimeWarning, match='get_ifb_total_sukuk_index_historical_data'):
        frame = IFB.get_ifb_total_sukuk_index_historical_data()

    assert frame.empty and frame.attrs['Retrieval']['Status'] == 'Failed'
