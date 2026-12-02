"""Offline contracts for export producer/product discovery and frame reuse."""
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from fima import get_all_export_producer_products
import fima.IME as ime


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    send = Mock(side_effect=AssertionError('Unexpected HTTP request'))
    monkeypatch.setattr(requests.Session, 'send', send)
    yield send
    send.assert_not_called()


@pytest.fixture
def trades():
    frame = pd.DataFrame({
        'ProducerName': ['Zeta', '  Alpha يک  ', 'Zeta', 'Zeta', '  Alpha يک  '],
        'GoodsName': ['Zinc', 'Copper', 'Aluminium', 'Zinc', 'Bitumen'],
        'TradeValue': [0., 1234., float('nan'), 456., 789.],
        'Currency': ['USD'] * 5, 'Unit': ['1000 kg'] * 5,
    }, index=[9, 3, 5, 1, 7])
    frame.attrs['SourceURL'] = 'Synthetic export observations'
    return frame


def assert_catalog(result):
    assert result.columns.tolist() == ['ProducerName', 'Products']
    assert result.to_dict('records') == [
        {'ProducerName': '  Alpha يک  ', 'Products': ['Bitumen', 'Copper']},
        {'ProducerName': 'Zeta', 'Products': ['Aluminium', 'Zinc']},
    ]
    assert result.index.tolist() == [0, 1]


def test_legacy_default_downloads_without_arguments(monkeypatch, trades):
    download = Mock(return_value=trades)
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', download)
    assert_catalog(get_all_export_producer_products())
    download.assert_called_once_with()


def test_supplied_frame_groups_without_downloading_or_mutation(monkeypatch, trades):
    download = Mock(side_effect=AssertionError('Unexpected export download'))
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', download)
    original = trades.copy(deep=True)
    result = get_all_export_producer_products(all_ime_export_trades=trades)
    assert_catalog(result)
    download.assert_not_called()
    pd.testing.assert_frame_equal(trades, original)
    assert trades.attrs == original.attrs
    result.at[0, 'Products'].append('New product')
    pd.testing.assert_frame_equal(trades, original)


def test_supplied_typed_empty_frame(monkeypatch):
    download = Mock()
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', download)
    frame = pd.DataFrame({name: pd.Series(dtype='string')
                          for name in ['ProducerName', 'GoodsName']})
    result = get_all_export_producer_products(all_ime_export_trades=frame)
    assert result.empty
    assert result.columns.tolist() == ['ProducerName', 'Products']
    download.assert_not_called()


@pytest.mark.parametrize('frame,missing', [
    (pd.DataFrame(), 'ProducerName.*GoodsName'),
    (pd.DataFrame({'ProducerName': []}), 'GoodsName'),
    (pd.DataFrame({'GoodsName': ['Copper']}), 'ProducerName'),
])
def test_missing_required_columns_are_errors(monkeypatch, frame, missing):
    download = Mock()
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', download)
    with pytest.raises(ValueError, match=missing):
        get_all_export_producer_products(all_ime_export_trades=frame)
    download.assert_not_called()


@pytest.mark.parametrize('value', [[], {}, 'export trades'])
def test_supplied_non_frame_is_actionable(value):
    with pytest.raises(TypeError, match='all_ime_export_trades.*DataFrame'):
        get_all_export_producer_products(all_ime_export_trades=value)


@pytest.mark.parametrize('dtype', [object, 'string'])
def test_supplied_missing_names_are_not_invented(dtype):
    frame = pd.DataFrame({
        'ProducerName': pd.Series(['A', 'A', 'B', None, pd.NA, 'C'], dtype=dtype),
        'GoodsName': pd.Series(['Copper', None, pd.NA, 'Zinc', 'Lead', ''], dtype=dtype),
    })
    before = frame.copy(deep=True)
    result = get_all_export_producer_products(all_ime_export_trades=frame)
    assert result.to_dict('records') == [
        {'ProducerName': 'A', 'Products': ['Copper']},
        {'ProducerName': 'B', 'Products': []},
        {'ProducerName': 'C', 'Products': ['']},
    ]
    pd.testing.assert_frame_equal(frame, before)


def test_reuse_parameter_is_keyword_only(trades):
    with pytest.raises(TypeError):
        get_all_export_producer_products(trades)


def test_legacy_downloader_error_propagates(monkeypatch):
    error = RuntimeError('IME export history: incomplete report')
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', Mock(side_effect=error))
    with pytest.raises(RuntimeError) as caught:
        get_all_export_producer_products()
    assert caught.value is error


@pytest.mark.parametrize('frame,error', [
    (pd.DataFrame(), KeyError), (None, AttributeError),
    (pd.DataFrame({'ProducerName': ['A', 'A'], 'GoodsName': ['Copper', None]}), TypeError),
])
def test_legacy_empty_and_missing_goods_failures_preserved(monkeypatch, frame, error):
    monkeypatch.setattr(ime, 'get_all_ime_export_trades', Mock(return_value=frame))
    with pytest.raises(error):
        get_all_export_producer_products()
