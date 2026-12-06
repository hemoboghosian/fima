"""Bounded comparisons with the exchange's official report table."""

from decimal import Decimal

import pandas as pd
import pytest
import requests

from fima import TSE


pytestmark = pytest.mark.integration
_DAY = "1405-09-11"
_TABLE = "https://webgw.tse.ir/cms/TSD/api/v1/Visit/TableTSD"


@pytest.mark.parametrize(("function", "args", "forms", "columns", "labels", "code", "name"), [
    (
        TSE.get_market_trading, (), (265, 264, 266), ("TradeValue", "TradeVolume", "TradeCount"),
        ("ارزش", "حجم", "تعداد"), None, None,
    ),
    (
        TSE.get_market_liquidity, (), (1721, 1722, 1715, 1716),
        ("IndividualBuyValue", "IndividualSellValue", "InstitutionalBuyValue", "InstitutionalSellValue"),
        ("حقیقی/ارزش خرید", "حقیقی/ارزش فروش", "حقوقی/ارزش خرید", "حقوقی/ارزش فروش"), None, None,
    ),
    (
        TSE.get_market_size, (), (2346, 2347, 2348), ("SymbolCount", "ShareCount", "MarketCapitalization"),
        ("تعداد نماد", "تعداد سهام", "ارزش بازار"), None, None,
    ),
    (
        TSE.get_index_history, ("شاخص کل",), (432,), ("IndexLevel",), ("شاخص کل",), None, None,
    ),
    (
        TSE.get_industry_trading, ("27",), (324, 325, 326), ("TradeValue", "TradeVolume", "TradeCount"),
        ("ارزش", "حجم", "تعداد"), "27", "فلزات اساسي",
    ),
    (
        TSE.get_instrument_trading, ("IRO1FOLD0001",), (399, 400, 401), ("TradeValue", "TradeVolume", "TradeCount"),
        ("ارزش", "حجم", "تعداد"), "IRO1FOLD0001", "فولاد",
    ),
    (
        TSE.get_regional_trading, ("815",), (2171, 2172, 2169, 2170, 2173, 2174),
        ("BuyValue", "SellValue", "BuyVolume", "SellVolume", "BuyCount", "SellCount"),
        ("ارزش خرید", "ارزش فروش", "حجم خرید", "حجم فروش", "تعداد خرید", "تعداد فروش"), "815", "تهران",
    ),
])
def test_tse_daily_reports_match_official_table(function, args, forms, columns, labels, code, name):
    observed = function(*args, _DAY, _DAY)
    assert observed["JalaliDate"].tolist() == [_DAY]
    assert observed["GregorianDate"].tolist() == [pd.Timestamp("2026-12-02")]
    response = requests.post(_TABLE, timeout=(8, 40), json={
        "period": "day", "from": "2026-12-02", "to": "2026-12-02",
        "extradatas": [{"formId": form, "itemId": None if code is None else [code]} for form in forms],
        "pageNumber": 1, "pageSize": 10,
    })
    response.raise_for_status()
    table = response.json(parse_float=Decimal)
    assert table["totalCount"] == len(columns)
    assert {row["deven"] for row in table["items"]} == {"1405/09/11"}
    for column, label in zip(columns, labels):
        if function is TSE.get_market_size:
            values = [row["value"] for row in table["items"] if row["parameterName"].startswith(f"{label} /")]
        else:
            suffix = f"/{label}" if name is None else f"/{label}_{name}"
            values = [row["value"] for row in table["items"] if row["parameterName"].endswith(suffix)]
        assert len(values) == 1, (column, table["items"])
        expected = float(values[0]) if column == "IndexLevel" else int(values[0])
        assert observed.loc[0, column] == expected


@pytest.mark.parametrize(("catalog", "code_column", "name_column", "code", "name"), [
    (TSE.get_industries, "IndustryCode", "IndustryName", "27", "فلزات اساسي"),
    (TSE.get_instruments, "InstrumentCode", "Ticker", "IRO1FOLD0001", "فولاد"),
    (TSE.get_regions, "RegionCode", "RegionName", "815", "تهران"),
])
def test_tse_reports_publish_the_verified_selector(catalog, code_column, name_column, code, name):
    frame = catalog()
    assert frame[code_column].is_unique
    assert frame.loc[frame[code_column].eq(code), name_column].tolist() == [name]


def test_tse_chart_returns_history_beyond_one_table_page():
    frame = TSE.get_market_trading("1405-09-01", _DAY)
    assert frame[["TradeValue", "TradeVolume", "TradeCount"]].count().sum() > 10
    assert frame["JalaliDate"].is_unique and frame["JalaliDate"].is_monotonic_increasing
    assert frame["JalaliDate"].iloc[[0, -1]].tolist() == ["1405-09-01", _DAY]
