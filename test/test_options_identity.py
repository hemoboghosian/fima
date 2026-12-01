"""Option contract identity regressions using TSETMC-shaped HTTP responses."""
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

import fima.Options as options
from test.test_tsetmc_options_contracts import daily, option_record, response


HISTORY_COLUMNS = ["JalaliDate", "TransactionCount", "TradeVolume", "TradeValue",
                   "LowPrice", "HighPrice", "OpeningPrice", "LastPrice", "ClosingPrice"]


@pytest.fixture
def contract_source(monkeypatch):
    state = {
        "instrument": {"lVal30": "اختیارخ BASE TWO-100-1405/09/18", "insCode": "0001"},
        "codes": {"OPT": ["0001"], "BASE": ["0002"], "BASE TWO": ["0003"],
                  "BASE-TWO PART": ["0003"]},
        "prices": {"0001": 100, "0002": 200, "0003": 300},
        "quote_ids": {},
        "daily": {},
        "requests": [],
    }

    def get(url, **kwargs):
        endpoint, key, *_ = url.split("/api/", 1)[1].split("/")[1:]
        state["requests"].append((endpoint, key))
        if endpoint == "GetInstrumentSearch":
            return response({"instrumentSearch": [
                {"lVal18AFC": key, "insCode": code} for code in state["codes"].get(key, [])
            ]})
        if endpoint == "GetInstrumentInfo":
            return response({"instrumentInfo": state["instrument"]})
        if endpoint == "GetClosingPriceInfo":
            quote_ids = state["quote_ids"].get(key, {"insCode": "0"})
            return response({"closingPriceInfo": quote_ids | {"pDrCotVal": state["prices"][key]}})
        assert endpoint == "GetClosingPriceDailyList"
        return response({"closingPriceDaily": state["daily"].get(key, [
            daily() | {"insCode": key, "pClosing": state["prices"][key]}
        ])})

    monkeypatch.setattr(options.requests, "get", get)
    return state


@pytest.mark.parametrize("name,kind,underlying_code", [
    ("BASE TWO", "خ", "0003"), ("BASE", "ف", "0002"), ("BASE-TWO PART", "ف", "0003"),
])
def test_metadata_and_history_use_complete_underlying(contract_source, name, kind, underlying_code):
    contract_source["instrument"]["lVal30"] = f"اختیار{kind} {name}-100-1405/09/18"
    info = options.ticker_info("OPT")
    assert pd.api.types.is_float_dtype(info.LastPrice)
    assert pd.api.types.is_float_dtype(info.UnderlyingLastPrice)
    metadata = info.iloc[0]
    option, underlying = options.download_historical_data("OPT", "14050725", "1405/07/25")

    assert metadata.UnderlyingTicker == name
    assert metadata.OptionType == ("Call" if kind == "خ" else "Put")
    assert metadata.StrikePrice == 100
    assert metadata.MaturityJalaliDate == "1405-09-18"
    assert metadata.LastPrice == 100
    assert metadata.UnderlyingLastPrice == contract_source["prices"][underlying_code]
    for history, closing in [(option, 100), (underlying, metadata.UnderlyingLastPrice)]:
        assert list(history) == HISTORY_COLUMNS
        assert history.iloc[0].tolist() == ["1405-07-25", 7, 1234, 123400, 90, 120, 95, 110, closing]
    assert contract_source["requests"][-2:] == [
        ("GetClosingPriceDailyList", "0001"), ("GetClosingPriceDailyList", underlying_code),
    ]


@pytest.mark.parametrize("reader", [options.ticker_info, options.download_historical_data])
def test_ambiguous_complete_underlying_is_rejected(contract_source, reader):
    contract_source["codes"]["BASE TWO"].append("0004")
    with pytest.raises(ValueError, match=r"Ambiguous TSETMC ticker 'BASE TWO'.*0003, 0004"):
        reader("OPT")
    assert all(not call.startswith("GetClosingPrice") for call, _ in contract_source["requests"])


@pytest.mark.parametrize("reader", [options.ticker_info, options.download_historical_data])
def test_metadata_record_cannot_describe_a_different_option(contract_source, reader):
    contract_source["instrument"]["insCode"] = "0009"
    with pytest.raises(ValueError, match=r"instrument info.*0001.*0009"):
        reader("OPT")


@pytest.mark.parametrize("code", ["0001", "0003"])
@pytest.mark.parametrize("quote_ids", [{"insCode": "0009"}, {"insCode": "0", "instrument": {"insCode": "0009"}}])
def test_metadata_rejects_contradictory_quote_codes(contract_source, code, quote_ids):
    contract_source["quote_ids"][code] = quote_ids
    with pytest.raises(ValueError, match=rf"price snapshot.*{code}.*0009"):
        options.ticker_info("OPT")


@pytest.mark.parametrize("code", ["0001", "0003"])
def test_mixed_daily_identities_rejected_even_outside_date_bounds(contract_source, code):
    contract_source["daily"][code] = [
        daily() | {"insCode": code}, daily() | {"insCode": str(int(code)), "dEven": 20261016},
    ]
    with pytest.raises(ValueError, match=rf"daily history.*{code}.*mismatched insCode '{int(code)}'"):
        options.download_historical_data("OPT", start_date="1405-07-25")


def test_unavailable_history_and_date_filtered_empty_frames(contract_source):
    option, underlying = options.download_historical_data("OPT", end_date="1405-07-24")
    for history in option, underlying:
        assert history.empty
        assert list(history) == HISTORY_COLUMNS
    contract_source["daily"]["0003"] = []
    assert options.download_historical_data("OPT") == (None, None)


def test_daily_history_without_identity_fields_retains_legacy_shape(contract_source):
    row = daily() | {"pClosing": 300}
    del row["insCode"]
    contract_source["daily"]["0003"] = [row]
    _, underlying = options.download_historical_data("OPT")
    assert underlying.ClosingPrice.tolist() == [300]


@pytest.fixture
def watch_source(monkeypatch):
    first = option_record()
    second = first | {"uaInsCode": "00004", "insCode_C": "00012", "insCode_P": "00011", "strikePrice": 105}
    third = first | {"insCode_C": "00022", "insCode_P": "00021", "strikePrice": 108}
    for row in first, second, third:
        for side, kind in [("C", "Call"), ("P", "Put")]:
            row[f"pDrCotVal_{side}"] = options.calculate_black_scholes_merton(
                110, row["strikePrice"], 52 / 365, .25, .05, kind)
    prices = {"00003": [100 + 2 * (i % 3) for i in range(32)],
              "00004": [100 + 10 * (i % 3) for i in range(32)]}
    state = {"records": [first, second, third], "prices": prices,
             "requests": [], "search_codes": [], "daily_codes": {}}

    def get(url, **kwargs):
        endpoint, key, *_ = url.split("/api/", 1)[1].split("/")[1:]
        state["requests"].append((endpoint, key))
        if endpoint == "GetInstrumentOptionMarketWatch":
            return response({"instrumentOptMarketWatch": state["records"]})
        if endpoint == "GetInstrumentSearch":
            return response({"instrumentSearch": [
                {"lVal18AFC": key, "insCode": code} for code in state["search_codes"]
            ]})
        assert endpoint == "GetClosingPriceDailyList"
        rows = [daily() | {"insCode": state["daily_codes"].get(key, key), "pClosing": price,
                           "dEven": int((date(2026, 9, 1) + timedelta(days=i)).strftime("%Y%m%d"))}
                for i, price in enumerate(prices[key])]
        return response({"closingPriceDaily": rows})

    monkeypatch.setattr(options.requests, "get", get)
    monkeypatch.setattr(options, "get_risk_free_rate", lambda: .05)
    return state


@pytest.fixture(params=["chain", "Horizontal", "Vertical"])
def watch_reader(request):
    if request.param == "chain":
        return lambda **kwargs: options.download_chain_contracts("BASE", **kwargs), False
    return lambda **kwargs: options.download_market_watch(stack=request.param, **kwargs), request.param == "Vertical"


def test_analytics_use_each_underlying_code_once_and_preserve_layout(watch_source, watch_reader):
    download, vertical = watch_reader
    plain = download()
    assert watch_source["requests"] == [("GetInstrumentOptionMarketWatch", "0")]
    watch_source["requests"].clear()
    result = download(bsm=True, greeks=True, implied_volatility=True)
    assert watch_source["requests"] == [
        ("GetInstrumentOptionMarketWatch", "0"),
        ("GetClosingPriceDailyList", "00003"), ("GetClosingPriceDailyList", "00004"),
    ]
    metrics = {"Volatility", "BSMPrice", "Delta", "Gamma", "Theta", "Vega", "Rho", "ImpliedVolatility"}
    prefixes = ("",) if vertical else ("Call", "Put")
    assert set(result) - set(plain) == {"RiskFreeRate"} | {
        prefix + metric for prefix in prefixes for metric in metrics
    }
    pd.testing.assert_frame_equal(result[plain.columns], plain)
    assert result.RiskFreeRate.eq(5).all()
    assert result.UnderlyingTicker.eq("BASE").all()
    for _, row in result.iterrows():
        prices = watch_source["prices"][row.UnderlyingInstrumentCode][-17:]
        sigma = np.diff(np.log(prices)).std(ddof=1) * np.sqrt(252)
        for prefix in prefixes:
            kind = row.OptionType if vertical else prefix
            assert row[prefix + "Volatility"] == pytest.approx(sigma * 100)
            assert row[prefix + "BSMPrice"] == pytest.approx(options.calculate_black_scholes_merton(
                110, row.StrikePrice, 52 / 365, sigma, .05, kind))
            assert row[prefix + "Delta"] == pytest.approx(options.calculate_delta(
                110, row.StrikePrice, 52 / 365, .05, sigma, kind))
            assert row[prefix + "ImpliedVolatility"] == pytest.approx(25, abs=.001)


@pytest.mark.parametrize("search_codes", [["00003"], ["00003", "00004"], []])
def test_missing_watch_code_uses_exact_ticker_resolution(watch_source, search_codes):
    row = watch_source["records"][0]
    del row["uaInsCode"]
    watch_source["records"] = [row]
    watch_source["search_codes"] = search_codes
    if len(search_codes) == 1:
        assert options.download_market_watch(bsm=True).CallBSMPrice.notna().all()
        assert watch_source["requests"][-1] == ("GetClosingPriceDailyList", "00003")
    else:
        with pytest.raises(ValueError, match="Ambiguous TSETMC ticker|ticker 'BASE' was not found"):
            options.download_market_watch(bsm=True)
        assert watch_source["requests"][-1] == ("GetInstrumentSearch", "BASE")


def test_watch_preserves_large_numeric_code_alongside_missing_code(watch_source):
    code = 12345678901234567
    watch_source["records"][0]["uaInsCode"] = code
    watch_source["records"][2]["uaInsCode"] = None
    watch_source["search_codes"] = [str(code)]
    watch_source["prices"][str(code)] = watch_source["prices"]["00003"]
    result = options.download_market_watch(bsm=True)
    assert result.iloc[0].UnderlyingInstrumentCode == str(code)
    assert result.CallBSMPrice.notna().all()
    assert watch_source["requests"].count(("GetClosingPriceDailyList", str(code))) == 1


def test_analytics_propagate_mismatched_daily_code(watch_source, watch_reader):
    download, _ = watch_reader
    watch_source["daily_codes"]["00003"] = "00004"
    with pytest.raises(ValueError, match=r"daily history.*00003.*mismatched insCode '00004'"):
        download(greeks=True)
