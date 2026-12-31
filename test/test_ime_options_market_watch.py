import json

import pandas as pd
import pytest

import fima
from fima import IME, _ime_options_watch as watch
from fima._ime_watch_browser import _is_market_hub, _snapshot_from_message


@pytest.fixture
def pair():
    common = {
        "ContractSize": 10, "ContractSizeUnitFaDesc": "واحد", "ContractCurrencyEnDesc": "Rials",
        "FirstTradedPrice": None, "HighTradedPrice": None, "LowTradedPrice": None,
        "LastTradedPrice": None, "FirstTradedPriceTime": "", "LastTradedPriceTime": None,
        "TradesCount": 0, "TradesVolume": None, "TradesValue": None,
        "TradesValueCurrencyEnDesc": "", "OpenInterests": None, "OrdersDateTime": None,
    }
    for level in range(1, 4):
        for field in ("BidPrice", "BidVolume", "AskPrice", "AskVolume"):
            common[f"{field}{level}"] = None
    call = dict(common, ContractCode="TLTR06C100", ContractID=123, ContractDescription="Test call",
                LastTradedPrice=108000, LastTradedPriceTime="14:50:30",
                TradesCount=5, TradesVolume=944, TradesValue=1038112,
                TradesValueCurrencyEnDesc="Thousand Rials", OpenInterests=178688,
                OrdersDateTime="2026-12-31T14:50:30.02", BidPrice1=107000, BidVolume1=7,
                AskPrice3=110000, AskVolume3=4, BidPrice4=0, BidVolume4=0)
    put = dict(common, ContractCode="TLTR06P100", ContractID=124, ContractDescription="Test put",
               OpenInterests=0, AskPrice1=500, AskVolume1=10)
    return {
        "CommodityGroup": "LG ETC",
        "StrikePrice": 100000,
        "ContractCategory": "TR06\t\t\tتاریخ سررسید: 1406/04/29",
        "LastUpdate": "2026-12-31T15:00:03.16",
        **{f"Call{key}": value for key, value in call.items()},
        **{f"Put{key}": value for key, value in put.items()},
    }


def test_options_watch_normalizes_paired_contracts_and_preserves_missing_values(monkeypatch, pair):
    def snapshot(callback, market, tab):
        assert (callback, market) == ("updateMarketsInfo", "options")
        assert tab == '[ng-click="LoadFuture(2)"]'
        return [pair]

    monkeypatch.setattr(watch, "_board_snapshot", snapshot)
    assert fima.get_ime_options_market_watch is IME.get_ime_options_market_watch
    frame = fima.get_ime_options_market_watch()
    call, put = frame.iloc[0], frame.iloc[1]
    assert frame.OptionType.tolist() == ["Call", "Put"]
    assert frame.ContractCode.tolist() == ["TLTR06C100", "TLTR06P100"]
    assert frame.ContractID.tolist() == ["123", "124"]
    assert (call.ContractDescription, call.CommodityGroup) == ("Test call", "LG ETC")
    assert (call.StrikePrice, call.ExpirationJalaliDate) == (100000, "1406-04-29")
    assert call.ExpirationGregorianDate == pd.Timestamp("2027-07-20")
    assert (call.ContractSize, call.PriceUnit, call.PriceCurrency, call.VolumeUnit) == (10, "unit", "IRR", "contract")
    assert (call.LastPrice, call.LastTradeTime, call.TransactionCount) == (108000, "14:50:30", 5)
    assert (call.TradeVolume, call.TradeValue, call.OpenInterest) == (944, 1038112000, 178688)
    assert (call.BidPrice1, call.BidVolume1, call.AskPrice3, call.AskVolume3) == (107000, 7, 110000, 4)
    assert (put.AskPrice1, put.AskVolume1, put.TransactionCount, put.OpenInterest) == (500, 10, 0, 0)
    assert put[["LastPrice", "TradeVolume", "TradeValue", "BidPrice1", "OrdersAt"]].isna().all()
    assert "BidPrice4" not in frame
    assert call.UpdatedAt.isoformat() == "2026-12-31T15:00:03.160000+03:30"
    assert put.UpdatedAt == call.UpdatedAt
    assert call.OrdersAt.isoformat() == "2026-12-31T14:50:30.020000+03:30"
    assert frame.attrs["source"] == "https://cdn.ime.co.ir/"
    assert str(frame.attrs["retrieved_at"].tz) == "UTC"

    filtered = fima.get_ime_options_market_watch(contract_code=put.ContractCode)
    assert filtered.ContractCode.tolist() == [put.ContractCode]
    assert filtered.dtypes.equals(frame.dtypes)
    with pytest.raises(ValueError, match="absent"):
        fima.get_ime_options_market_watch(contract_code="tltr06p100")


@pytest.mark.parametrize("code", ["", " TLTR06P100", 123])
def test_invalid_option_code_is_rejected_before_opening_browser(monkeypatch, code):
    def unexpected(*args):
        pytest.fail("Opened browser with invalid contract code")

    monkeypatch.setattr(watch, "_board_snapshot", unexpected)
    with pytest.raises(ValueError):
        fima.get_ime_options_market_watch(contract_code=code)


@pytest.mark.parametrize(("change", "error"), [
    ({"PutContractID": 123}, "Repeated"),
    ({"PutContractCode": None}, "non-empty"),
    ({"CallTradesValueCurrencyEnDesc": "Dollars"}, "currency"),
    ({"PutAskVolume1": 0.5}, "quantity"),
    ({"LastUpdate": None}, "no source update"),
    ({"ContractCategory": "TR06"}, "expiry"),
])
def test_filter_cannot_hide_invalid_option_snapshot(monkeypatch, pair, change, error):
    monkeypatch.setattr(watch, "_board_snapshot", lambda *_: [dict(pair, **change)])
    with pytest.raises(RuntimeError, match=error):
        fima.get_ime_options_market_watch(contract_code="TLTR06C100")


def test_empty_option_snapshot_raises(monkeypatch):
    monkeypatch.setattr(watch, "_board_snapshot", lambda *_: [])
    with pytest.raises(RuntimeError, match="no instruments"):
        fima.get_ime_options_market_watch()


def test_options_watch_uses_only_the_full_board_callback(pair):
    callback = "updateMarketsInfo"
    delta = {"M": "updateOptionSingle", "A": [pair]}
    cdc = {"M": "updateCDCMarketsInfo", "A": [[{}]]}
    assert _snapshot_from_message(json.dumps({"M": [cdc, delta]}), callback) is None
    for payload in ([pair], json.dumps([pair])):
        full = {"M": callback, "A": [payload]}
        assert _snapshot_from_message(json.dumps({"M": [cdc, delta, full]}), callback) == [pair]
    with pytest.raises(ValueError, match="complete list"):
        _snapshot_from_message(json.dumps({"M": [{"M": callback, "A": [pair]}]}), callback)
    assert _is_market_hub("https://cdn.ime.co.ir/realTimeServer/connect?transport=serverSentEvents")
    assert _is_market_hub("wss://cdn.ime.co.ir/realTimeServer/connect?transport=webSockets")
    assert not _is_market_hub("https://www.ime.co.ir/realTimeServer/connect")


@pytest.mark.integration
def test_public_ime_options_board_delivers_current_watch_structure():
    frame = fima.get_ime_options_market_watch()
    assert set(frame.OptionType) == {"Call", "Put"}
    assert frame.ContractCode.is_unique
    assert frame.ContractID.is_unique
    assert frame.UpdatedAt.notna().any()
    assert (frame.StrikePrice > 0).all()
    assert (frame.ExpirationGregorianDate >= frame.UpdatedAt.dt.tz_localize(None).dt.normalize()).all()
    assert frame.PriceCurrency.eq("IRR").all()
