"""Opt-in checks against dated observations captured from IME's public CDC UI."""
import pytest

from fima import get_ime_cdc_history, get_ime_cdc_instruments


pytestmark = pytest.mark.integration

CLOSE_VOLUME_VALUE = {
    "Bitumen": (885813, 85776, 75981502610),
    "CopperCo": (5745924, 798, 4585247410),
    "CopperCthd": (27171651, 19075, 518299238810),
    "Fennel0609": (5701905, 3868, 22054968330),
    "GoldBar": (32085585, 1076730, 34547512084500),
    "GoldCoin": (2448471, 531861, 1302246323960),
    "IronOrePlt": (193764, 237511, 46021135870),
    "KMCT9": (10511750, 147, 1545227250),
    "LeadIngot": (4020300, 403, 1620180710),
    "MOX": (116972885, 33, 3860105210),
    "PistaCL": (29897459, 1185, 35428489070),
    "SilverBar": (3989842, 653743, 2608331112100),
    "SteelRebar": (989279, 59609, 58969916080),
    "ZincIngot": (6856152, 31485, 215865944850),
}


def test_ime_cdc_live_catalog_includes_all_stage_one_instruments():
    catalog = get_ime_cdc_instruments().set_index("Symbol", verify_integrity=True)
    assert set(CLOSE_VOLUME_VALUE) <= set(catalog.index)
    assert catalog.loc["GoldCoin", "CertificateSize"] == 0.001
    assert catalog.loc["CopperCthd", "CertificateSizeUnit"] == "kg"


@pytest.mark.parametrize("symbol, expected", CLOSE_VOLUME_VALUE.items())
def test_ime_cdc_live_short_interval(symbol, expected):
    history = get_ime_cdc_history(symbol, "1405-09-29", "1405-09-30")
    assert history["Symbol"].tolist() == [symbol, symbol]
    assert history["JalaliDate"].tolist() == ["1405-09-29", "1405-09-30"]
    assert tuple(history.iloc[-1][["ClosingPrice", "TradeVolume", "TradeValue"]]) == expected


def test_ime_cdc_live_copper_pagination():
    history = get_ime_cdc_history("CopperCthd", "1405-04-15", "1405-09-30")
    dates = history.set_index("JalaliDate", verify_integrity=True)
    assert len(dates) == 145
    assert list(dates.index[[0, -1]]) == ["1405-04-15", "1405-09-30"]
    assert tuple(dates.loc["1405-06-04", ["ClosingPrice", "TradeVolume", "TradeValue"]]) == (
        23782519, 25911, 616228860020,
    )
    assert tuple(dates.loc["1405-06-05", ["ClosingPrice", "TradeVolume", "TradeValue"]]) == (23782519, 0, 0)


def test_ime_cdc_live_gold_coin_quotation_boundary():
    history = get_ime_cdc_history("GoldCoin", "1405-09-12", "1405-09-14").set_index("JalaliDate")
    assert tuple(history.loc["1405-09-12", ["ClosingPrice", "TradeVolume", "CertificateSize"]]) == (
        2640162701, 261, 1,
    )
    assert tuple(history.loc["1405-09-14", ["ClosingPrice", "TradeVolume", "CertificateSize"]]) == (
        2611792, 853252, 0.001,
    )


def test_ime_cdc_live_longer_than_one_request_window():
    history = get_ime_cdc_history("CopperCthd", "1405-03-01", "1405-09-30")
    dates = history.set_index("JalaliDate", verify_integrity=True)
    assert len(dates) > 145
    assert dates.index.min() < "1405-04-15"
    assert tuple(dates.loc["1405-04-15", ["ClosingPrice", "TradeVolume"]]) == (21102380, 0)
    assert tuple(dates.loc["1405-09-30", ["ClosingPrice", "TradeVolume", "TradeValue"]]) == (
        27171651, 19075, 518299238810,
    )


def test_ime_cdc_live_empty_interval():
    assert get_ime_cdc_history("CopperCthd", "1405-09-27", "1405-09-27").empty
