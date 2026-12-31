import json

import pandas as pd
import pytest

import fima
from fima import IME, _ime_cdc_watch as watch
from fima._ime_cdc import Instrument
from fima._ime_watch_browser import _snapshot_from_message


@pytest.fixture
def source(monkeypatch):
    coin = {
        "ContractCode": "GoldCoin", "ContractID": 42, "ContractCurrencyEnDesc": "Rials",
        "ContractSize": 1000, "LastSettlementPrice": 2448471,
        "LastSettlementPricePersianDate": "1405/10/02", "FirstTradedPrice": 2459890,
        "HighTradedPrice": 2480000, "LowTradedPrice": 2459880, "LastTradedPrice": 2474990,
        "FirstTradedPriceTime": "12:00:00", "LastTradedPriceTime": "12:37:22",
        "TradesCount": 75, "TradesVolume": 44593, "TradesValue": 110095722,
        "TradesValueCurrencyEnDesc": "Thousand Rials", "TotalAsset": 479464000,
        "LastUpdate": "2026-12-24T12:41:27.303", "OrdersDateTime": "2026-12-24T12:41:27.09",
        "BidPrice1": 2467030, "BidVolume1": 10, "AskPrice1": 2474950, "AskVolume1": 1149,
        "BidPrice2": 2467020, "BidVolume2": 67, "AskPrice2": 2475020, "AskVolume2": 2,
        "BidPrice3": None, "BidVolume3": None, "AskPrice3": 2475030, "AskVolume3": 298,
    }
    copper = dict(coin, ContractID=44, ContractCode="CopperCthd", FirstTradedPrice=None,
                  HighTradedPrice=None, LowTradedPrice=None, LastTradedPrice=None,
                  FirstTradedPriceTime="", LastTradedPriceTime="", TradesCount=None,
                  TradesVolume=None, TradesValue=None, TradesValueCurrencyEnDesc="", TotalAsset=5980634)
    rows = [coin, copper]
    monkeypatch.setattr(watch, "fetch_catalog", lambda: {
        "GoldCoin": Instrument("GoldCoin", "Gold coin", 0.001, "coin"),
        "CopperCthd": Instrument("CopperCthd", "Copper cathode", 1.0, "kg"),
    })
    monkeypatch.setattr(watch, "_snapshot", lambda: rows)
    return rows


def test_cdc_watch_preserves_official_id_financial_quantities_and_gold_coin_basis(source):
    assert fima.get_ime_cdc_market_watch is IME.get_ime_cdc_market_watch
    result = fima.get_ime_cdc_market_watch()
    assert result.Symbol.tolist() == ["GoldCoin", "CopperCthd"]
    coin = fima.get_ime_cdc_market_watch(symbol="GoldCoin").iloc[0]
    assert (coin.Symbol, coin.ContractID) == ("GoldCoin", "42")
    assert (coin.CertificateSize, coin.CertificateSizeUnit, coin.PriceUnit) == (0.001, "coin", "certificate")
    assert (coin.OpeningPrice, coin.HighPrice, coin.LowPrice, coin.LastPrice) == (2459890, 2480000, 2459880, 2474990)
    assert (coin.TransactionCount, coin.TradeVolume, coin.TradeValue, coin.TotalTradableAssets) == (
        75, 44593, 110095722000, 479464000)
    assert (coin.BidPrice1, coin.BidVolume1, coin.AskPrice1, coin.AskVolume1) == (2467030, 10, 2474950, 1149)
    assert coin.UpdatedAt.isoformat() == "2026-12-24T12:41:27.303000+03:30"
    assert coin.OrdersAt.isoformat() == "2026-12-24T12:41:27.090000+03:30"
    assert coin.LastTradeTime == "12:37:22"
    assert coin.LastSettlementJalaliDate == "1405-10-02"
    assert coin.LastSettlementGregorianDate == pd.Timestamp("2026-12-23")
    with pytest.raises(ValueError, match="Unknown IME CDC symbol"):
        fima.get_ime_cdc_market_watch(symbol="goldcoin")


def test_cdc_watch_keeps_zero_distinct_from_missing_execution_data(source):
    source[1]["TradesVolume"] = 0

    row = fima.get_ime_cdc_market_watch(symbol="CopperCthd").iloc[0]

    assert row.TradeVolume == 0
    assert pd.isna(row.LastPrice) and pd.isna(row.TransactionCount)
    assert pd.isna(row.TradeValue) and pd.isna(row.LastTradeTime)
    assert row.TotalTradableAssets == 5980634
    assert row.AskPrice1 == 2474950


@pytest.mark.parametrize("problem", ["empty", "partial", "extra", "duplicate ID", "missing book field", "no update"])
def test_cdc_watch_rejects_an_unusable_board_even_for_a_filtered_symbol(source, problem):
    if problem == "empty":
        source.clear()
    elif problem == "partial":
        source.pop()
    elif problem == "extra":
        source[1]["ContractCode"] = "New"
    elif problem == "duplicate ID":
        source[1]["ContractID"] = 42
    elif problem == "missing book field":
        del source[1]["BidPrice2"]
    else:
        for row in source:
            row["LastUpdate"] = None

    with pytest.raises(RuntimeError, match="Could not validate the IME CDC market watch"):
        fima.get_ime_cdc_market_watch(symbol="GoldCoin")


def test_cdc_browser_accepts_full_watch_and_ignores_incremental_and_clock_events(source):
    delta = {"M": "updateCDCSingle", "A": [source[0]]}
    clock = {"M": "updateFutureDateTime", "A": ["12:41:39"]}
    full = {"M": "updateCDCMarketsInfo", "A": [json.dumps(source)]}

    callback = "updateCDCMarketsInfo"
    assert _snapshot_from_message(json.dumps({"M": [delta, clock]}), callback) is None
    assert _snapshot_from_message(json.dumps({"M": [delta, full]}), callback) == source
    with pytest.raises(ValueError, match="list"):
        _snapshot_from_message(json.dumps({"M": [{"M": callback, "A": [{}]}]}), callback)

def test_cdc_watch_does_not_assign_current_gold_coin_units_to_a_stale_snapshot(source):
    source[0]["LastUpdate"] = "2026-12-01T14:00:00"

    with pytest.raises(RuntimeError, match="predates the current quotation basis"):
        fima.get_ime_cdc_market_watch(symbol="GoldCoin")
