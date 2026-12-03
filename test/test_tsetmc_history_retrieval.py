import json
import warnings
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pandas as pd
import pytest
import requests

from fima import TSETMC
from test.test_tsetmc_identity import (
    BASE_URL, DAILY_URL, DAY, FIRST, JALALI_DAY, READERS, SECOND, daily,
    historical_payload, history_provider,
)


SHAREHOLDERS = TSETMC.get_ticker_historical_shareholders
CLIENT_TYPES = TSETMC.get_ticker_historical_trades_client_type
OTHER_DAY = '20261018'
OTHER_JALALI_DAY = '1405-07-26'
THIRD_DAY = '20261019'
THIRD_JALALI_DAY = '1405-07-27'


def dated_url(reader, day=DAY):
    return f'{BASE_URL}{READERS[reader][0]}/{FIRST}/{day}'


def retrieval(status, requested, successful, *, failed=(), empty=()):
    return {
        'Status': status, 'RequestedDateCount': requested,
        'SuccessfulDateCount': successful, 'FailedDateCount': len(failed),
        'EmptyDateCount': len(empty), 'FailedDates': failed, 'EmptyDates': empty,
    }


def retrieval_warnings(seen, reader):
    return [item for item in seen if item.category is RuntimeWarning
            and reader.__name__ in str(item.message)]


def no_failure_warning(reader, **kwargs):
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter('always')
        result = reader(**kwargs)
    assert not retrieval_warnings(seen, reader)
    return result


def collected_dates(frame, reader):
    return frame.JalaliDate.tolist() if reader is SHAREHOLDERS else frame.index.tolist()


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
def test_success_preserves_provider_observation_date(history_provider, reader):
    routes, _ = history_provider
    member = READERS[reader][1]
    record = routes[dated_url(reader)][member]
    if reader is SHAREHOLDERS:
        # Published shareholding dates can differ from the requested session.
        record[0]['dEven'] = int(OTHER_DAY)
    else:
        record['recDate'] = int(OTHER_DAY)

    frame = no_failure_warning(reader, ticker='TEST')

    assert collected_dates(frame, reader) == [OTHER_JALALI_DAY]
    assert frame.attrs['Retrieval'] == retrieval('Success', 1, 1)


def test_client_type_bounds_reduce_requests_and_keep_partial_outcomes(history_provider):
    routes, get = history_provider
    routes[DAILY_URL + FIRST + '/0']['closingPriceDaily'] = [
        dict(daily(), insCode=FIRST, dEven=int(day)) for day in (DAY, OTHER_DAY, THIRD_DAY)
    ]
    member = READERS[CLIENT_TYPES][1]
    routes[dated_url(CLIENT_TYPES, OTHER_DAY)] = {
        member: dict(historical_payload(member, FIRST), recDate=int(OTHER_DAY))}
    routes[dated_url(CLIENT_TYPES, THIRD_DAY)] = requests.ReadTimeout()
    with pytest.warns(RuntimeWarning, match='1 of 3'):
        full = CLIENT_TYPES(ticker_instrument_code=FIRST, _max_workers=1)
    assert full.attrs['Retrieval']['RequestedDateCount'] == 3
    assert get.call_count == 4
    get.reset_mock()
    with pytest.warns(RuntimeWarning, match='1 of 2'):
        bounded = CLIENT_TYPES(ticker_instrument_code=FIRST, _max_workers=1,
                               start_date="۱۴۰۵/۰۷/۲۶", end_date=THIRD_JALALI_DAY)
    assert bounded.index.tolist() == [OTHER_JALALI_DAY]
    assert bounded.attrs['Retrieval'] == retrieval('Partial', 2, 1, failed=(THIRD_JALALI_DAY,))
    assert get.call_count == 3
    assert {call.args[0] for call in get.call_args_list[1:]} == {
        dated_url(CLIENT_TYPES, OTHER_DAY), dated_url(CLIENT_TYPES, THIRD_DAY)}


@pytest.mark.parametrize("kwargs", [
    {"start_date": "1405-07-26"}, {"end_date": "1405-07-24"},
    {"start_date": "1405-07-26", "end_date": "1405-07-28"},
])
def test_client_type_bounds_without_matching_sessions(history_provider, kwargs):
    _, get = history_provider
    frame = CLIENT_TYPES(ticker_instrument_code=FIRST, **kwargs)
    assert frame.empty and frame.attrs['Retrieval'] == retrieval('NoTradingDates', 0, 0)
    assert get.call_count == 1


@pytest.mark.parametrize("kwargs", [
    {"start_date": "1405-07-31"}, {"end_date": "1405/07-25"},
    {"end_date": "1405-07-25T00:00"}, {"start_date": True},
    {"start_date": "1405-07-26", "end_date": "1405-07-25"},
])
def test_invalid_client_type_bounds_make_no_requests(history_provider, kwargs):
    _, get = history_provider
    with pytest.raises(ValueError, match='start_date|end_date'):
        CLIENT_TYPES(ticker_instrument_code=FIRST, **kwargs)
    assert not get.called


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
def test_partial_history_keeps_observations_and_reports_failures_in_request_order(
    history_provider, monkeypatch, reader,
):
    routes, get = history_provider
    member = READERS[reader][1]
    routes[DAILY_URL + FIRST + '/0']['closingPriceDaily'] = [
        dict(daily(), insCode=FIRST, dEven=int(day)) for day in (THIRD_DAY, DAY, OTHER_DAY)
    ]
    routes[dated_url(reader, OTHER_DAY)] = {member: historical_payload(member, FIRST)}
    original_get = get.side_effect
    finished_second = Event()

    class ObservedExecutor(ThreadPoolExecutor):
        def submit(self, fn, args):
            future = super().submit(fn, args)
            if args[0] == JALALI_DAY:
                future.add_done_callback(lambda _: finished_second.set())
            return future

    def get_out_of_order(url, timeout):
        if url == dated_url(reader, THIRD_DAY):
            assert finished_second.wait(5)
            raise requests.Timeout
        if url == dated_url(reader):
            raise requests.Timeout
        return original_get(url, timeout)

    monkeypatch.setattr(TSETMC, 'ThreadPoolExecutor', ObservedExecutor)
    monkeypatch.setattr(TSETMC.requests, 'get', get_out_of_order)
    with pytest.warns(RuntimeWarning, match=rf'{reader.__name__}.*2 of 3.*FailedDates') as seen:
        frame = reader(ticker_instrument_code=FIRST, _max_workers=3)

    assert len(retrieval_warnings(seen, reader)) == 1
    assert collected_dates(frame, reader) == [JALALI_DAY]
    assert frame.attrs['Retrieval'] == retrieval(
        'Partial', 3, 1, failed=(THIRD_JALALI_DAY, JALALI_DAY),
    )
    if reader is SHAREHOLDERS:
        assert frame.NumberOfShares.tolist() == [200]
        assert frame.SharePercentage.tolist() == [2.5]
    else:
        assert frame.RetailBuyValue.tolist() == [102]
        assert frame.InstitutionalSellValue.tolist() == [113]


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
def test_no_source_trading_dates(history_provider, reader):
    routes, requests_get = history_provider
    routes[DAILY_URL + FIRST + '/0']['closingPriceDaily'] = []

    frame = no_failure_warning(reader, ticker_instrument_code=FIRST)

    pd.testing.assert_frame_equal(frame, pd.DataFrame())
    assert frame.attrs['Retrieval'] == retrieval('NoTradingDates', 0, 0)
    requests_get.assert_called_once_with(DAILY_URL + FIRST + '/0', timeout=15)


def test_empty_shareholder_date(history_provider):
    routes, _ = history_provider
    routes[dated_url(SHAREHOLDERS)] = {'shareShareholder': []}

    frame = no_failure_warning(SHAREHOLDERS, ticker_instrument_code=FIRST)

    pd.testing.assert_frame_equal(frame, pd.DataFrame())
    assert frame.attrs['Retrieval'] == retrieval('Empty', 1, 1, empty=(JALALI_DAY,))


def test_client_type_published_zeroes_are_observations(history_provider):
    routes, _ = history_provider
    record = routes[dated_url(CLIENT_TYPES)]['clientType']
    for field in record:
        if field.startswith(('buy_', 'sell_')):
            record[field] = 0

    frame = no_failure_warning(CLIENT_TYPES, ticker_instrument_code=FIRST)

    assert frame.index.tolist() == [JALALI_DAY]
    assert frame.iloc[0].tolist() == [0] * 12
    assert frame.attrs['Retrieval'] == retrieval('Success', 1, 1)


def test_shareholder_history_with_observed_empty_and_failed_dates(history_provider):
    routes, _ = history_provider
    for day in (OTHER_DAY, THIRD_DAY):
        routes[DAILY_URL + FIRST + '/0']['closingPriceDaily'].append(
            dict(daily(), insCode=FIRST, dEven=int(day))
        )
    routes[dated_url(SHAREHOLDERS, OTHER_DAY)] = {'shareShareholder': []}
    routes[dated_url(SHAREHOLDERS, THIRD_DAY)] = requests.Timeout()

    with pytest.warns(RuntimeWarning, match=rf'{SHAREHOLDERS.__name__}.*1 of 3.*FailedDates') as seen:
        frame = SHAREHOLDERS(ticker_instrument_code=FIRST)

    assert len(retrieval_warnings(seen, SHAREHOLDERS)) == 1
    assert frame.NumberOfShares.tolist() == [200]
    assert frame.attrs['Retrieval'] == retrieval(
        'Partial', 3, 2, empty=(OTHER_JALALI_DAY,), failed=(THIRD_JALALI_DAY,),
    )


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
@pytest.mark.parametrize('failure', [
    'timeout', 'connection', 'http', 'invalid-json', 'missing-member',
    'null-member', 'empty-object', 'wrong-structure', 'missing-value', 'bad-value', 'null-value', 'bad-date',
])
def test_unsuccessful_date_returns_legacy_empty_frame(history_provider, monkeypatch, reader, failure):
    routes, get = history_provider
    member = READERS[reader][1]
    url = dated_url(reader)
    payload = routes[url]
    record = payload[member][0] if reader is SHAREHOLDERS else payload[member]
    value_field = 'numberOfShares' if reader is SHAREHOLDERS else 'buy_I_Value'
    date_field = 'dEven' if reader is SHAREHOLDERS else 'recDate'
    response = requests.Response()
    response.status_code = 200
    if failure in ('timeout', 'connection'):
        routes[url] = requests.Timeout() if failure == 'timeout' else requests.ConnectionError()
    elif failure == 'missing-member':
        routes[url] = {}
    elif failure == 'null-member':
        payload[member] = None
    elif failure == 'empty-object':
        payload[member] = {}
    elif failure == 'wrong-structure':
        payload[member] = {'records': []} if reader is SHAREHOLDERS else []
    elif failure == 'missing-value':
        del record[value_field]
    elif failure == 'bad-value':
        record[value_field] = 'not a number'
    elif failure == 'null-value':
        record[value_field] = None
    elif failure == 'bad-date':
        record[date_field] = 20260230
    else:
        if failure == 'http':
            response.status_code = 503
            response._content = json.dumps(payload).encode('ascii')
        else:
            response._content = b'<invalid JSON>'
        original_get = get.side_effect

        def dated_response(request_url, timeout):
            return response if request_url == url else original_get(request_url, timeout)

        monkeypatch.setattr(TSETMC.requests, 'get', dated_response)

    with pytest.warns(RuntimeWarning, match=rf'{reader.__name__}.*1 of 1.*FailedDates') as seen:
        frame = reader(ticker_instrument_code=FIRST)

    assert len(retrieval_warnings(seen, reader)) == 1
    pd.testing.assert_frame_equal(frame, pd.DataFrame())
    assert frame.attrs['Retrieval'] == retrieval('Failed', 1, 0, failed=(JALALI_DAY,))


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
@pytest.mark.parametrize('wrong_identity', [None, SECOND])
def test_bad_identity_propagates_even_with_invalid_financial_value(history_provider, reader, wrong_identity):
    routes, _ = history_provider
    record = routes[dated_url(reader)][READERS[reader][1]]
    if reader is SHAREHOLDERS:
        record = record[0]
        identity_field, value_field = 'cIsin', 'numberOfShares'
    else:
        identity_field, value_field = 'insCode', 'buy_I_Value'
    if wrong_identity is None:
        del record[identity_field]
    else:
        record[identity_field] = wrong_identity
    del record[value_field]

    with pytest.raises(ValueError, match=rf'(missing or invalid|mismatched) {identity_field}'):
        no_failure_warning(reader, ticker_instrument_code=FIRST)


@pytest.mark.parametrize('reader', [SHAREHOLDERS, CLIENT_TYPES])
def test_programming_error_propagates(history_provider, monkeypatch, reader):
    _, get = history_provider
    original_get = get.side_effect

    def broken_get(url, timeout):
        if url == dated_url(reader):
            raise AssertionError('unexpected client bug')
        return original_get(url, timeout)

    monkeypatch.setattr(TSETMC.requests, 'get', broken_get)
    with pytest.raises(AssertionError, match='unexpected client bug'):
        reader(ticker_instrument_code=FIRST)
