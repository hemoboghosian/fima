"""Verify Options selectors with source-shaped TSETMC responses."""
import warnings

import pandas as pd
import pytest
import requests

from fima import download_all_underlying_assets, download_market_watch
import fima.Options as options
from test.test_tsetmc_options_contracts import option_record, response


WATCH_URL = "https://cdn.tsetmc.com/api/Instrument/GetInstrumentOptionMarketWatch"
MARKET_WARNING = "Unsupported market 'tse'. Supported values are 'All', 'TSE', 'IFB'. Using 'All'."
STACK_WARNING = "Unsupported stack 'vertical'. Supported values are 'Horizontal', 'Vertical'. Using 'Horizontal'."


@pytest.fixture
def watch_requests(monkeypatch):
    urls = []
    records = [option_record()]

    def get(url, timeout):
        assert timeout == 30
        urls.append(url)
        return response({"instrumentOptMarketWatch": records})

    monkeypatch.setattr(options.requests, "get", get)
    return urls, records


def user_warnings(caught):
    return [item for item in caught if item.category is UserWarning]


@pytest.mark.parametrize("market,suffix", [("All", 0), ("TSE", 1), ("IFB", 2)])
def test_supported_markets_select_their_endpoints(watch_requests, market, suffix):
    urls, _ = watch_requests
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        download_market_watch(market=market)
    assert not user_warnings(caught)
    assert urls == [f"{WATCH_URL}/{suffix}"]


@pytest.mark.parametrize("bsm", [False, True])
def test_stack_selectors_preserve_raw_and_analytics_layouts(monkeypatch, watch_requests, bsm):
    history = pd.DataFrame(
        {"ClosingPrice": range(90, 150)},
        index=pd.date_range("2026-01-01", periods=60).rename("JalaliDate"),
    )
    monkeypatch.setattr(options, "get_ticker_historical_data", lambda **kwargs: history)
    monkeypatch.setattr(options, "get_risk_free_rate", lambda: .05)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        horizontal = download_market_watch(stack="Horizontal", bsm=bsm)
        vertical = download_market_watch(stack="Vertical", bsm=bsm)
    assert not user_warnings(caught)
    assert horizontal.shape == (1, 50 if bsm else 45)
    assert vertical.shape == (2, 32 if bsm else 29)
    assert horizontal[["CallInstrumentCode", "PutInstrumentCode"]].iloc[0].tolist() == ["00002", "00001"]
    assert vertical["InstrumentCode"].tolist() == ["00002", "00001"]
    assert vertical["OptionType"].tolist() == ["Call", "Put"]
    if bsm:
        assert horizontal[["CallBSMPrice", "PutBSMPrice"]].notna().all().all()
        assert vertical["BSMPrice"].notna().all()

    with pytest.warns(UserWarning) as caught:
        fallback = download_market_watch(stack="vertical", bsm=bsm)
    pd.testing.assert_frame_equal(fallback, horizontal)
    emitted = user_warnings(caught)
    assert [str(item.message) for item in emitted] == [STACK_WARNING]
    assert emitted[0].filename == __file__


@pytest.mark.parametrize("stack,expected_warnings", [
    ("Vertical", [MARKET_WARNING]),
    ("vertical", [MARKET_WARNING, STACK_WARNING]),
])
def test_unsupported_selectors_warn_independently_and_fall_back(watch_requests, stack, expected_warnings):
    urls, _ = watch_requests
    expected = download_market_watch(stack="Vertical" if stack == "Vertical" else "Horizontal")
    with pytest.warns(UserWarning) as caught:
        result = download_market_watch(market="tse", stack=stack)
    emitted = user_warnings(caught)
    assert [str(item.message) for item in emitted] == expected_warnings
    assert all(item.filename == __file__ for item in emitted)
    assert urls == [f"{WATCH_URL}/0"] * 2
    pd.testing.assert_frame_equal(result, expected)


@pytest.mark.parametrize("market,suffix,expected_warnings", [
    ("TSE", 1, []),
    ("tse", 0, [MARKET_WARNING]),
])
def test_underlying_assets_download_uses_market_selector(watch_requests, market, suffix, expected_warnings):
    urls, _ = watch_requests
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assets = download_all_underlying_assets(market=market)
    emitted = user_warnings(caught)
    assert [str(item.message) for item in emitted] == expected_warnings
    assert all(item.filename == __file__ for item in emitted)
    assert urls == [f"{WATCH_URL}/{suffix}"]
    assert assets[["Ticker", "InstrumentCode"]].values.tolist() == [["BASE", "00003"]]


def test_underlying_assets_reuse_ignores_market(watch_requests):
    urls, _ = watch_requests
    watch = download_market_watch(stack="Vertical")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        assets = download_all_underlying_assets(watch, market="tse")
    assert not user_warnings(caught)
    assert urls == [f"{WATCH_URL}/0"]
    assert assets[["Ticker", "InstrumentCode"]].values.tolist() == [["BASE", "00003"]]


def test_unsupported_selectors_preserve_empty_watch(watch_requests):
    urls, records = watch_requests
    records.clear()
    expected = download_market_watch()
    with pytest.warns(UserWarning) as caught:
        result = download_market_watch(market="tse", stack="vertical")
    assert [str(item.message) for item in user_warnings(caught)] == [MARKET_WARNING, STACK_WARNING]
    assert urls == [f"{WATCH_URL}/0"] * 2
    assert result.empty
    pd.testing.assert_frame_equal(result, expected)


def test_unsupported_market_preserves_provider_failure(monkeypatch):
    def get(url, timeout):
        assert url == f"{WATCH_URL}/0"
        raise requests.Timeout("watch unavailable")

    monkeypatch.setattr(options.requests, "get", get)
    with pytest.warns(UserWarning, match="Unsupported market"):
        with pytest.raises(requests.Timeout, match="watch unavailable"):
            download_market_watch(market="tse")
