"""Synthetic CoinPaprika contracts. No provider observations or network calls."""

import copy
import datetime as dt
import inspect
import json
import subprocess
import sys

import pandas as pd
import pytest
import requests

import fima
from fima import Crypto as crypto

NOW = dt.datetime(2026, 11, 30, 10, 0, tzinfo=dt.timezone.utc)


def coin(identifier="test-example", **changes):
    return dict(id=identifier, name="Example", symbol="SAME", rank=7,
                is_active=True, type="coin", **changes)


def ticker(identifier="test-example"):
    return {"id": identifier, "name": "Example", "symbol": "SAME",
            "circulating_supply": 123.5, "total_supply": 999999,
            "last_updated": "2026-11-29T23:15:00.123456789-01:00",
            "quotes": {"BTC": {"price": 999, "market_cap": 888, "volume_24h": 777},
                       "USD": {"price": 2.125, "market_cap": 777.25, "volume_24h": 61.5}}}


def observation(day="2026-11-28", **changes):
    return {"timestamp": day + "T00:00:00Z", "price": 3.125,
            "market_cap": 555.75, "volume_24h": 12.5, **changes}


@pytest.fixture
def wire(monkeypatch):
    payloads = {
        "coins": [coin(), {**coin("other-example"), "is_active": False},
                  {**coin("null-example"), "rank": None, "name": None}],
        "tickers": [ticker(), ticker("other-example")],
        "tickers/test-example": ticker(),
        "tickers/test-example/historical": [observation(), observation("2026-11-29")],
        "global": {"market_cap_usd": 4321.5, "volume_24h_usd": 321.75,
                   "bitcoin_dominance_percentage": 56.25, "cryptocurrencies_number": 11,
                   "last_updated": 1796000000},
    }
    calls, closed, sleeps = [], [], []

    def get(session, url, **kwargs):
        assert kwargs == {"timeout": (10, 20), "stream": True, "allow_redirects": False}
        assert url.startswith(crypto._BASE)
        path = url[len(crypto._BASE):].split("?")[0]
        calls.append(url)
        item = payloads[path]
        if callable(item):
            item = item()
        if isinstance(item, BaseException):
            raise item
        status, headers, data = item if isinstance(item, tuple) else (200, {}, item)
        response = requests.Response()
        response.status_code = status
        response.url = url
        response.headers.update({"Content-Type": "application/json", **headers})
        response._content = data if isinstance(data, bytes) else json.dumps(data).encode()
        response._content_consumed = True
        response.close = lambda: closed.append(url)
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(crypto, "_now", lambda: NOW)
    monkeypatch.setattr(crypto._time, "sleep", sleeps.append)
    return payloads, calls, closed, sleeps


def test_exports_signatures_and_import_without_http():
    expected = {"get_crypto_coins": [("search", None), ("active_only", True)],
                "get_crypto_tickers": [("coin_id", None)],
                "get_crypto_history": [("coin_id", inspect.Parameter.empty),
                                       ("start_date", inspect.Parameter.empty),
                                       ("end_date", inspect.Parameter.empty)],
                "get_crypto_global": []}
    assert set(crypto.__all__) == set(expected)
    for name, parameters in expected.items():
        function = getattr(fima, name)
        assert function is getattr(crypto, name)
        signature = inspect.signature(function)
        assert [(p.name, p.default) for p in signature.parameters.values()] == parameters
        assert signature.return_annotation is pd.DataFrame
        assert all(p.kind == p.POSITIONAL_OR_KEYWORD for p in signature.parameters.values())
    script = """
import requests
def fail(*args, **kwargs):
    raise AssertionError('import-time HTTP')
requests.Session.request = fail
requests.get = fail
import fima
from fima.Crypto import get_crypto_coins, get_crypto_tickers, get_crypto_history, get_crypto_global
"""
    subprocess.run([sys.executable, "-c", script], check=True, capture_output=True, text=True)


def test_catalog_identity_search_and_nullable_types(wire):
    payloads, calls, _, _ = wire
    original = copy.deepcopy(payloads)
    frame = crypto.get_crypto_coins(active_only=False)
    assert list(frame) == ["CoinID", "Symbol", "Name", "Rank", "IsActive", "Type"]
    assert frame.dtypes.astype(str).tolist() == ["string", "string", "string", "Int64", "boolean", "string"]
    assert frame.Symbol.tolist() == ["SAME"] * 3
    assert frame.CoinID.is_unique and len(crypto.get_crypto_coins()) == 2
    assert pd.isna(frame.iloc[2].Rank) and pd.isna(frame.iloc[2].Name)
    assert len(crypto.get_crypto_coins("sAmE")) == 2
    assert len(crypto.get_crypto_coins("EXAM")) == 1  # Only the name matches, not partial IDs.
    assert crypto.get_crypto_coins("TEST-EXAMPLE").CoinID.tolist() == ["test-example"]
    assert crypto.get_crypto_coins("[", active_only=False).empty
    assert crypto.get_crypto_coins("unknown").dtypes.equals(frame.dtypes)
    assert payloads == original and len(calls) == 7


@pytest.mark.parametrize("kwargs", [{"search": ""}, {"search": " "}, {"search": 1},
                                    {"active_only": 1}, {"active_only": None}])
def test_invalid_catalog_input_is_offline(wire, kwargs):
    with pytest.raises(ValueError):
        crypto.get_crypto_coins(**kwargs)
    assert not wire[1]


def test_tickers_map_only_usd_and_source_supply(wire):
    frame = crypto.get_crypto_tickers("test-example")
    assert list(frame) == ["CoinID", "Symbol", "Name", "PriceUSD", "MarketCapUSD", "Volume24hUSD",
                           "CirculatingSupply", "LastUpdated"]
    row = frame.iloc[0]
    assert (row.PriceUSD, row.MarketCapUSD, row.Volume24hUSD, row.CirculatingSupply) == (2.125, 777.25, 61.5, 123.5)
    assert row.LastUpdated == pd.Timestamp("2026-11-30T00:15:00.123456789Z")
    assert str(frame.LastUpdated.dtype) == "datetime64[ns, UTC]"
    assert frame.dtypes.astype(str).tolist() == ["string"] * 3 + ["Float64"] * 4 + ["datetime64[ns, UTC]"]
    assert wire[1][-1].endswith("?quotes=USD")
    assert len(crypto.get_crypto_tickers()) == 2
    assert frame.attrs["Currency"] == "USD"
    assert frame.attrs["MissingCirculatingSupply"] == ()


def test_missing_free_supply_is_unknown_without_substitution(wire):
    del wire[0]["tickers/test-example"]["circulating_supply"]
    frame = crypto.get_crypto_tickers("test-example")
    assert pd.isna(frame.CirculatingSupply.iloc[0])
    assert frame.attrs["MissingCirculatingSupply"] == ("test-example",)


@pytest.mark.parametrize("missing", [None, ""])
def test_ticker_missing_values_and_valid_zero(wire, missing):
    row = wire[0]["tickers/test-example"]
    row["quotes"]["USD"].update(price=missing, market_cap=0, volume_24h=missing)
    row.update(circulating_supply=missing, last_updated=missing, name=missing)
    frame = crypto.get_crypto_tickers("test-example")
    assert frame[["PriceUSD", "Volume24hUSD", "CirculatingSupply", "LastUpdated", "Name"]].isna().all().all()
    assert frame.MarketCapUSD.iloc[0] == 0


def test_ticker_identity_mismatch_rejected(wire):
    wire[0]["tickers/test-example"]["id"] = "other-example"
    with pytest.raises(RuntimeError, match="identity"):
        crypto.get_crypto_tickers("test-example")


def test_history_inclusive_boundaries_and_daily_values(wire):
    frame = crypto.get_crypto_history("test-example", "2026-11-28", "2026-11-29")
    assert list(frame) == ["CoinID", "Timestamp", "PriceUSD", "MarketCapUSD", "Volume24hUSD"]
    assert frame.dtypes.astype(str).tolist() == ["string", "datetime64[ns, UTC]"] + ["Float64"] * 3
    assert frame.CoinID.tolist() == ["test-example"] * 2
    assert frame.PriceUSD.tolist() == [3.125] * 2
    assert frame.MarketCapUSD.tolist() == [555.75] * 2
    assert frame.Volume24hUSD.tolist() == [12.5] * 2
    assert "end=2026-11-30&interval=24h&quote=usd&limit=1000" in wire[1][-1]
    assert frame.attrs["Coverage"]["Status"] == "Complete"
    assert frame.attrs["Coverage"]["MissingDates"] == ()
    assert frame.attrs["Interval"] == "24h"


def test_history_gaps_nulls_and_sorting(wire):
    wire[0]["tickers/test-example/historical"] = [observation("2026-11-29", price=None),
                                               observation("2026-11-27", market_cap=0)]
    frame = crypto.get_crypto_history("test-example", "2026-11-27", "2026-11-29")
    coverage = frame.attrs["Coverage"]
    assert coverage["MissingDates"] == ("2026-11-28",)
    assert coverage["NullDates"] == ("2026-11-29",)
    assert coverage["ReturnedDates"] == ("2026-11-27", "2026-11-29")
    assert coverage["Status"] == "Incomplete" and coverage["Warnings"]
    assert frame.Timestamp.is_monotonic_increasing and frame.MarketCapUSD.iloc[0] == 0


def test_empty_history_and_catalog_tickers_keep_schemas(wire):
    wire[0]["tickers/test-example/historical"] = []
    frame = crypto.get_crypto_history("test-example", "2026-11-29", "2026-11-29")
    assert frame.empty and frame.attrs["Coverage"]["Status"] == "NoData"
    assert frame.attrs["Coverage"]["MissingDates"] == ("2026-11-29",)
    for path, function in [("coins", crypto.get_crypto_coins), ("tickers", crypto.get_crypto_tickers)]:
        wire[0][path] = []
        result = function()
        assert result.empty and str(result.CoinID.dtype) == "string"


@pytest.mark.parametrize("start,end", [("2026-11-30", "2026-11-29"), ("2026-11-30", "2026-12-01"),
    ("2025-11-30", "2026-11-29"), ("2026-02-30", "2026-11-29"), ("2026-2-01", "2026-11-29"),
    ("1405/01/01", "2026-11-29"), ("2026-01-01T00:00:00Z", "2026-11-29"),
    (None, "2026-11-29"), ("0001-01-01", "2026-11-29")])
def test_invalid_or_unsupported_history_never_requested(wire, start, end):
    with pytest.raises(ValueError):
        crypto.get_crypto_history("test-example", start, end)
    assert not wire[1]


def test_history_oldest_day_and_today(wire):
    wire[0]["tickers/test-example/historical"] = []
    frame = crypto.get_crypto_history("test-example", "2025-12-01", "2026-11-30")
    assert len(frame.attrs["Coverage"]["MissingDates"]) == 365
    assert "end=2026-11-30T10%3A00%3A00%2B00%3A00" in wire[1][-1]


def test_leap_year_history_boundary(wire, monkeypatch):
    monkeypatch.setattr(crypto, "_now", lambda: dt.datetime(2024, 3, 1, 12, tzinfo=dt.timezone.utc))
    wire[0]["tickers/test-example/historical"] = [observation("2024-02-29")]
    result = crypto.get_crypto_history("test-example", "2024-02-29", "2024-02-29")
    assert result.attrs["Coverage"]["Status"] == "Complete"


@pytest.mark.parametrize("rows,message", [
    ([observation(), observation()], "duplicate"),
    ([observation(), observation(timestamp="2026-11-28T12:00:00Z")], "one UTC day"),
    ([observation("2026-11-27")], "outside requested"),
    ([observation("2026-11-30")], "outside requested"),
    ([observation(timestamp=None)], "timestamp"),
    ([observation(timestamp="2026-11-28")], "timestamp"),
])
def test_history_invalid_records(wire, rows, message):
    wire[0]["tickers/test-example/historical"] = rows
    with pytest.raises(RuntimeError, match=message):
        crypto.get_crypto_history("test-example", "2026-11-28", "2026-11-29")


def test_global_metrics_and_provenance(wire):
    frame = crypto.get_crypto_global()
    assert list(frame) == ["TotalMarketCapUSD", "TotalVolume24hUSD", "BitcoinDominancePercent", "ActiveCryptocurrencies"]
    assert frame.iloc[0].tolist() == [4321.5, 321.75, 56.25, 11]
    assert frame.dtypes.astype(str).tolist() == ["Float64"] * 3 + ["Int64"]
    assert frame.attrs["SourceLastUpdated"] == pd.Timestamp(1796000000, unit="s", tz="UTC").isoformat()
    assert frame.attrs["RetrievedAt"] == NOW.isoformat()
    assert "Powered by CoinPaprika" in frame.attrs["Attribution"]
    assert "Personal/non-commercial" in frame.attrs["DataLicense"]
    assert frame.attrs["Source"] == "CoinPaprika"
    for key in list(wire[0]["global"]):
        wire[0]["global"][key] = None
    assert crypto.get_crypto_global().isna().all().all()


@pytest.mark.parametrize("value", [".", "..", " ", "btc\nbitcoin", "", "a" * 513, 4, None])
def test_invalid_coin_ids(wire, value):
    if value is not None:
        with pytest.raises(ValueError):
            crypto.get_crypto_tickers(value)
    with pytest.raises(ValueError):
        crypto.get_crypto_history(value, "2026-11-28", "2026-11-29")
    assert not wire[1]


@pytest.mark.parametrize("status", [400, 401, 402, 403, 404, 418])
def test_permanent_http_failures_without_retries_or_paid_fallback(wire, status):
    wire[0]["global"] = (status, {}, {"error": "private body not exposed"})
    with pytest.raises(RuntimeError, match=f"HTTP {status}") as error:
        crypto.get_crypto_global()
    assert len(wire[1]) == 1 and not wire[3]
    assert "private body" not in str(error.value) and "upgrade" not in str(error.value).lower()


@pytest.mark.parametrize("status", [429, 500, 502, 503, 504])
def test_bounded_transient_retries(wire, status):
    payload = wire[0]["global"]
    sequence = iter([(status, {"Retry-After": "2"}, {}), payload])
    wire[0]["global"] = lambda: next(sequence)
    assert len(crypto.get_crypto_global()) == 1
    assert len(wire[1]) == len(wire[2]) == 2 and wire[3] == [2]


def test_retry_exhaustion_and_long_retry_after(wire):
    wire[0]["global"] = (503, {}, {})
    with pytest.raises(RuntimeError, match="exhausted"):
        crypto.get_crypto_global()
    assert len(wire[1]) == 3 and wire[3] == [1, 2]
    wire[0]["global"] = (429, {"Retry-After": "600"}, {})
    with pytest.raises(RuntimeError, match="retry later"):
        crypto.get_crypto_global()
    assert len(wire[1]) == 4


@pytest.mark.parametrize("header", ["Mon, 30 Nov 2026 10:00:03 GMT", "invalid", "Mon, 30 Nov 2026 10:00:03"])
def test_retry_after_dates_or_invalid_header(wire, header):
    payload = wire[0]["global"]
    sequence = iter([(429, {"Retry-After": header}, {}), payload])
    wire[0]["global"] = lambda: next(sequence)
    if header.endswith("GMT"):
        crypto.get_crypto_global()
        assert wire[3] == [3]
    else:
        with pytest.raises(RuntimeError, match="Retry-After"):
            crypto.get_crypto_global()


@pytest.mark.parametrize("error,retries", [(requests.Timeout(), 3), (requests.ConnectionError(), 3),
    (requests.exceptions.SSLError(), 1), (requests.RequestException(), 1)])
def test_transport_failures(wire, error, retries):
    wire[0]["global"] = error
    with pytest.raises(RuntimeError):
        crypto.get_crypto_global()
    assert len(wire[1]) == retries


@pytest.mark.parametrize("payload", [b"not json", b'{"bad":', {"error": "blocked"}, [], None, {"market_cap_usd": 1}])
def test_malformed_global(wire, payload):
    wire[0]["global"] = payload
    with pytest.raises(RuntimeError):
        crypto.get_crypto_global()


@pytest.mark.parametrize("value", [True, "1.25", -1, float("inf"), float("nan"), [], {}])
def test_malformed_financial_values(wire, value):
    wire[0]["global"]["market_cap_usd"] = value
    with pytest.raises(RuntimeError, match="numeric"):
        crypto.get_crypto_global()


@pytest.mark.parametrize("value", [1.5, 2**63, True])
def test_counts_are_nullable_integers_not_rounded(wire, value):
    wire[0]["global"]["cryptocurrencies_number"] = value
    with pytest.raises(RuntimeError, match="numeric"):
        crypto.get_crypto_global()


@pytest.mark.parametrize("path,function", [("coins", crypto.get_crypto_coins), ("tickers", crypto.get_crypto_tickers)])
def test_duplicate_ids_rejected_even_if_filtered(wire, path, function):
    wire[0][path].append(copy.deepcopy(wire[0][path][0]))
    with pytest.raises(RuntimeError, match="duplicate"):
        function()


@pytest.mark.parametrize("value", [{}, [None], {"data": []}])
def test_catalog_requires_list_of_objects(wire, value):
    wire[0]["coins"] = value
    with pytest.raises(RuntimeError):
        crypto.get_crypto_coins()


def test_required_fields_cannot_silently_disappear(wire):
    del wire[0]["tickers/test-example"]["quotes"]["USD"]["market_cap"]
    with pytest.raises(RuntimeError, match="market_cap"):
        crypto.get_crypto_tickers("test-example")


def test_source_ids_are_opaque_not_assumed_slugs(wire):
    ids = ["-synthetic-token", "a-example.v2", "example", "a-example-?", "a-example%/x"]
    wire[0]["coins"] = [coin(identifier) for identifier in ids]
    assert crypto.get_crypto_coins().CoinID.tolist() == ids
    wire[0]["tickers/-synthetic-token"] = ticker("-synthetic-token")
    assert crypto.get_crypto_tickers("-synthetic-token").CoinID.tolist() == ["-synthetic-token"]
    wire[0]["tickers/a-example-%3F"] = ticker("a-example-?")
    assert crypto.get_crypto_tickers("a-example-?").CoinID.tolist() == ["a-example-?"]
    assert wire[1][-1] == crypto._BASE + "tickers/a-example-%3F?quotes=USD"


def test_symbol_is_never_resolved_to_an_asset(wire):
    wire[0]["tickers/BTC"] = (404, {}, {"error": "id not found"})
    with pytest.raises(RuntimeError, match="HTTP 404"):
        crypto.get_crypto_tickers("BTC")
    assert wire[1] == [crypto._BASE + "tickers/BTC?quotes=USD"]


@pytest.mark.parametrize("stamp", ["2026-11-29T00:00:00", "garbage", "2026-02-30T00:00:00Z", 1796000000])
def test_ticker_timestamp_must_be_explicit_utc_convertible(wire, stamp):
    wire[0]["tickers/test-example"]["last_updated"] = stamp
    with pytest.raises(RuntimeError, match="timestamp"):
        crypto.get_crypto_tickers("test-example")


def test_stream_limit_and_content_type(wire, monkeypatch):
    monkeypatch.setattr(crypto, "_MAX_BYTES", 1)
    with pytest.raises(RuntimeError, match="payload limit"):
        crypto.get_crypto_global()
    assert len(wire[2]) == 1
    wire[0]["global"] = (200, {"Content-Type": "text/html"}, b"captcha")
    with pytest.raises(RuntimeError, match="JSON response"):
        crypto.get_crypto_global()


@pytest.mark.parametrize("location", ["http://api.coinpaprika.com/v1/global", "https://example.test/v1/global",
    "/v1/tickers", "/v1/global?quote=btc", None, "/v1/global"])
def test_invalid_or_excessive_redirects(wire, location):
    wire[0]["global"] = (302, {} if location is None else {"Location": location}, {})
    with pytest.raises(RuntimeError, match="redirect"):
        crypto.get_crypto_global()
    assert len(wire[1]) <= 4


def test_safe_redirect_and_response_closure(wire):
    payload = wire[0]["global"]
    sequence = iter([(301, {"Location": "https://api.coinpaprika.com/v1/global"}, {}), payload])
    wire[0]["global"] = lambda: next(sequence)
    crypto.get_crypto_global()
    assert len(wire[1]) == len(wire[2]) == 2


def test_request_deadline_is_bounded(wire, monkeypatch):
    ticks = iter([0, 0, 101])
    monkeypatch.setattr(crypto._time, "monotonic", lambda: next(ticks))
    with pytest.raises(RuntimeError, match="time budget"):
        crypto.get_crypto_global()
