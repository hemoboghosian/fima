import json

import pandas as pd
import pytest
import requests

from fima import TSE


_DAY = "1405-09-11"
_MARKET = "آمار معاملات/بازارها/بازار سهام و حق تقدم/سهام"
_ORDINARY = f"{_MARKET}/بازار اول و دوم (خرد)"


def _response(body, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = (body if isinstance(body, str) else json.dumps(body)).encode("utf-8")
    response.encoding = "utf-8"
    return response


def _series(name, *points):
    return {"name": name, "data": [list(point) for point in points]}


@pytest.fixture
def provider(monkeypatch):
    def install(chart, total, choices=None):
        calls = []

        def post(url, *, json, timeout, allow_redirects):
            assert timeout == (8, 40)
            assert allow_redirects is False
            calls.append((url, json))
            if url.endswith("/Visit/DynamicTSD"):
                return chart if isinstance(chart, requests.Response) else _response(chart)
            assert url.endswith("/Visit/TableTSD")
            items = [{}] if isinstance(total, int) and total > 0 else []
            return _response({"items": items, "pageNumber": 1, "totalCount": total})

        def get(url, *, params, timeout, allow_redirects):
            assert timeout == (8, 40)
            assert allow_redirects is False
            assert url.endswith("/Public/TSDBaseCollection/fa")
            calls.append((url, params))
            return _response(choices)

        monkeypatch.setattr(TSE.requests, "post", post)
        monkeypatch.setattr(TSE.requests, "get", get)
        return calls

    return install


def test_market_trading_joins_by_date_and_label_and_sends_gregorian_bounds(provider):
    chart = [
        _series(f"{_ORDINARY}/تعداد", ("1405/09/11", 687072)),
        _series(f"{_ORDINARY}/حجم", ("1405/09/10", 77117713881), ("1405/09/11", 46149161694)),
        _series(f"{_ORDINARY}/ارزش", ("1405/09/11", 239356576070852), ("1405/09/10", 331633081052520)),
    ]
    calls = provider(chart, 5)
    frame = TSE.get_market_trading("۱۴۰۵/۰۹/۱۰", _DAY)
    assert frame["JalaliDate"].tolist() == ["1405-09-10", _DAY]
    assert str(frame["GregorianDate"].iloc[1].date()) == "2026-12-02"
    assert frame["TradeValue"].tolist() == [331633081052520, 239356576070852]
    assert frame["TradeVolume"].iloc[1] == 46149161694
    assert frame["TradeCount"].iloc[0] is pd.NA
    assert frame["TradeCount"].iloc[1] == 687072
    expected = {
        "period": "day", "from": "2026-12-01", "to": "2026-12-02",
        "extradatas": [{"formId": form, "itemId": None} for form in (265, 264, 266)],
    }
    assert [payload for _, payload in calls] == [expected, {**expected, "pageNumber": 1, "pageSize": 1}]


@pytest.mark.parametrize(("segment", "forms", "label"), [
    ("block", (268, 269, 267), "بازار اول و دوم (بلوک)"),
    ("tal", (271, 270, 272), "معاملات مرحلۀ پایانی (TAL)"),
    ("major_off_hours", (274, 273, 275), "بازار اول و دوم (عمده و خارج از ساعت)"),
    ("all", (261, 263, 262), "کل سهام"),
])
def test_market_segment_forms(provider, segment, forms, label):
    calls = provider([_series(f"{_MARKET}/{label}/حجم", ("1405/09/11", 0))], 1)
    frame = TSE.get_market_trading(_DAY, _DAY, segment=segment)
    assert [x["formId"] for x in calls[0][1]["extradatas"]] == list(forms)
    assert frame["TradeVolume"].iloc[0] == 0


def test_market_cap_retains_exact_decimal_json_integer(provider):
    payload = json.dumps([
        _series("ارزش بازار / بازار سهام / بازارها / اندازه بازار", ("1405/09/11", "CAP")),
        _series("تعداد سهام / بازار سهام / بازارها / اندازه بازار", ("1405/09/11", 35922450791060)),
        _series("تعداد نماد / بازار سهام / بازارها / اندازه بازار", ("1405/09/11", 406)),
    ]).replace('"CAP"', '272043363760415998.00000000')
    provider(_response(payload), 3)
    frame = TSE.get_market_size(_DAY, _DAY)
    assert str(frame["MarketCapitalization"].dtype) == "Int64"
    assert frame.loc[0, "MarketCapitalization"] == 272043363760415998
    assert frame.loc[0, "ShareCount"] == 35922450791060
    assert frame.loc[0, "SymbolCount"] == 406


def test_liquidity_distinguishes_investor_side_and_preserves_missing(provider):
    path = "جریان نقدینگی/بازارها/بازار سهام و حق تقدم/سهام/بازار اول و دوم (خرد)"
    provider([
        _series(f"{path}/حقوقی/ارزش خرید", ("1405/09/11", 69510961727249)),
        _series(f"{path}/حقیقی/ارزش فروش", ("1405/09/11", 138160659931375), ("1405/09/10", 1)),
        _series(f"{path}/حقیقی/ارزش خرید", ("1405/09/11", 169845614343603)),
        _series(f"{path}/حقوقی/ارزش فروش", ("1405/09/11", 101195916139477)),
    ], 5)
    frame = TSE.get_market_liquidity("1405-09-10", _DAY)
    assert frame["IndividualNetBuyValue"].tolist() == [pd.NA, 31684954412228]
    assert frame["InstitutionalNetBuyValue"].tolist() == [pd.NA, -31684954412228]


def test_index_level_is_fractional_and_zero_is_preserved(provider):
    calls = provider([
        _series("شاخص‌ها/شاخص کل", ("1405/09/10", 0), ("1405/09/11", 9390582.25)),
    ], 2)
    frame = TSE.get_index_history("شاخص کل", "1405-09-10", _DAY)
    assert frame["IndexName"].tolist() == ["شاخص کل", "شاخص کل"]
    assert frame["IndexLevel"].tolist() == [0, 9390582.25]
    assert calls[0][1]["extradatas"] == [{"formId": 432, "itemId": None}]


@pytest.mark.parametrize(("discover", "history", "code", "label", "kind", "forms", "report", "column"), [
    (
        TSE.get_industries, TSE.get_industry_trading, "027", "فلزات اساسي", "Industry", (324, 325, 326),
        "آمار معاملات/صنایع/بازار سهام و حق تقدم/سهام/بازار اول و دوم (خرد)/ارزش", "TradeValue",
    ),
    (
        TSE.get_instruments, TSE.get_instrument_trading, "IRO1FOLD0001", "فولاد", "Instrument", (399, 400, 401),
        "آمار معاملات/نمادها/بازار سهام و حق تقدم/بازار اول و دوم (خرد)/ارزش", "TradeValue",
    ),
    (
        TSE.get_regions, TSE.get_regional_trading, "9007199254740993", "تهران", "City",
        (2171, 2172, 2169, 2170, 2173, 2174),
        "آمار معاملات/مناطق/بازار سهام و حق تقدم/سهام/ارزش خرید", "BuyValue",
    ),
])
def test_filtered_history_uses_exact_report_selector(provider, discover, history, code, label, kind, forms,
                                                     report, column):
    calls = provider([_series(f"{report}_{label}", ("1405/09/11", 123))], 1, [{"value": code, "label": label}])
    assert discover().iloc[0].tolist() == [code, label]
    frame = history(code, _DAY, _DAY)
    assert calls[1][1] == {"ExSeriesTypeId": kind, "FormId": forms[0]}
    assert calls[2][1]["extradatas"] == [{"formId": form, "itemId": [code]} for form in forms]
    assert frame.iloc[0, 2:4].tolist() == [code, label]
    assert frame.loc[0, column] == 123


def test_empty_history_retains_typed_columns(provider):
    provider([], 0)
    actual = TSE.get_market_trading(_DAY, _DAY)
    assert actual.empty
    assert actual.dtypes.astype(str).to_dict() == {
        "JalaliDate": "string", "GregorianDate": "datetime64[ns]",
        "TradeValue": "Int64", "TradeVolume": "Int64", "TradeCount": "Int64",
    }


@pytest.mark.parametrize(("date_start", "date_end"), [
    ("1405-09-12", _DAY), ("1405-12-30", _DAY), ("1405/09-11", _DAY), ("1405-09-11T00:00", _DAY),
])
def test_invalid_input_fails_without_network(provider, date_start, date_end):
    calls = provider([], 0)
    with pytest.raises(ValueError, match="start_date"):
        TSE.get_market_size(date_start, date_end)
    assert not calls


def test_unknown_selector_is_not_treated_as_empty_history(provider):
    calls = provider([], 0, [{"value": "27", "label": "فلزات اساسي"}])
    with pytest.raises(ValueError, match="Unknown TSE Database IndustryCode"):
        TSE.get_industry_trading("027", _DAY, _DAY)
    assert len(calls) == 1


@pytest.mark.parametrize(("chart", "total", "diagnostic"), [
    ([], 2, "counts differ"),
    ([], None, "pagination metadata"),
    ([_series("other report", ("1405/09/11", 1))], 1, "unexpected or duplicate series"),
    ([_series(f"{_ORDINARY}/ارزش", ("1405/09/10", 1))], 1, "outside the requested range"),
    ([_series(f"{_ORDINARY}/ارزش", ("1405/09/11", 1), ("1405/09/11", 2))], 2, "duplicate observation"),
    ([_series(f"{_ORDINARY}/ارزش", ("1405/09/11", 1.5))], 1, "invalid integer observation"),
    ([_series(f"{_ORDINARY}/ارزش", ("1405/09/11", "1"))], 1, "nonnumeric observation"),
    (_response("<html>unavailable</html>"), 0, "invalid JSON"),
])
def test_invalid_or_incomplete_provider_results_raise(provider, chart, total, diagnostic):
    provider(chart, total)
    with pytest.raises(ValueError, match=diagnostic):
        TSE.get_market_trading(_DAY, _DAY)


@pytest.mark.parametrize("status", [302, 400, 429, 503])
def test_http_errors_are_not_empty(provider, status):
    calls = provider(_response({"errors": ["temporarily unavailable"]}, status=status), 0)
    with pytest.raises(requests.HTTPError) as error:
        TSE.get_market_trading(_DAY, _DAY)
    assert error.value.response.status_code == status
    assert len(calls) == 1
