from copy import deepcopy
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

import fima
from fima import IME, _ime_market_watch as watch


@pytest.fixture
def copper():
    row = {
        "ContractCode": "CUBA05", "ContractID": 343, "ContractDescription": "Copper futures",
        "ContractSize": 1, "ContractSizeUnitFaDesc": "کیلوگرم", "ContractCurrencyEnDesc": "Rials",
        "LastTradingDate": "/Date(1801924200000)/", "LastSettlementPrice": 30399997,
        "LastSettlementPriceDate": "/Date(1797971400000)/",
        "FirstTradedPrice": 30490000, "HighTradedPrice": 30490000,
        "LowTradedPrice": 30200000, "LastTradedPrice": 30200000,
        "FirstTradedPriceTime": "12:28:14", "LastTradedPriceTime": "12:41:17",
        "OpeningPrice": None, "ClosingPrice": None,
        "TradesCount": 3, "TradesVolume": 35, "TradesValue": 1057290.17,
        "TradeCount": 1, "TradeVolume": 1, "TradesValueCurrencyEnDesc": "Thousand Rials",
        "OpenInterests": 187, "Expired": False,
        "LastUpdate": "/Date(1798103477327)/", "OrdersDateTime": "/Date(1798103477327)/",
    }
    for level in range(1, 6):
        for side in ("Bid", "Ask"):
            row.update({f"{side}Price{level}": None, f"{side}Volume{level}": None})
    row.update(BidPrice1=30200000, BidVolume1=983, AskPrice1=30489990, AskVolume1=10)
    return row


def test_futures_watch_uses_displayed_totals_and_exact_contract_code(monkeypatch, copper):
    monkeypatch.setattr(watch, "_futures_payload", lambda: [copper])

    assert fima.get_ime_futures_market_watch is IME.get_ime_futures_market_watch
    result = fima.get_ime_futures_market_watch(contract_code="CUBA05")
    row = result.iloc[0]
    assert (row.ContractCode, row.ContractID, row.PriceUnit, row.ContractSize) == ("CUBA05", "343", "kg", 1)
    assert (row.OpeningPrice, row.LastPrice, row.HighPrice, row.LowPrice) == (30490000, 30200000, 30490000, 30200000)
    assert (row.TransactionCount, row.TradeVolume, row.TradeValue, row.OpenInterest) == (3, 35, 1057290170, 187)
    assert (row.BidPrice1, row.BidVolume1, row.AskPrice1, row.AskVolume1) == (30200000, 983, 30489990, 10)
    assert row.LastTradeTime == "12:41:17"
    assert row.UpdatedAt.isoformat() == "2026-12-24T12:41:17.327000+03:30"
    assert row.LastSettlementGregorianDate == pd.Timestamp("2026-12-23")
    assert str(result.attrs["retrieved_at"].tz) == "UTC"
    with pytest.raises(ValueError, match="absent"):
        fima.get_ime_futures_market_watch(contract_code="cuba05")


def test_futures_watch_distinguishes_null_from_zero_and_keeps_quiet_contracts(monkeypatch, copper):
    quiet = dict(copper, ContractCode="SILDY05", ContractID=340, LastTradedPrice=None,
                 TradesCount=None, TradesVolume=None, TradesValue=None, TradesValueCurrencyEnDesc="",
                 TradeCount=0, TradeVolume=0, LastTradedPriceTime=None, OrdersDateTime=None)
    zero = dict(quiet, ContractCode="SILBA05", ContractID=341, TradesCount=0, TradesVolume=0)
    monkeypatch.setattr(watch, "_futures_payload", lambda: [quiet, zero])

    result = fima.get_ime_futures_market_watch()

    assert pd.isna(result.loc[0, "TransactionCount"])
    assert pd.isna(result.loc[0, "TradeVolume"])
    assert pd.isna(result.loc[0, "LastPrice"])
    assert result.loc[0, "BidPrice1"] == 30200000
    assert result.loc[1, "TransactionCount"] == result.loc[1, "TradeVolume"] == 0
    assert result.OrdersAt.isna().all()


@pytest.mark.parametrize("problem", ["empty", "wrong shape", "missing book field", "duplicate ID", "no update",
                                     "wrong value unit", "invalid time"])
def test_futures_watch_rejects_unusable_data(monkeypatch, copper, problem):
    row = deepcopy(copper)
    payload = [row]
    if problem == "empty":
        payload = []
    elif problem == "wrong shape":
        payload = {"contracts": [row]}
    elif problem == "missing book field":
        del row["AskPrice4"]
    elif problem == "duplicate ID":
        payload.append(dict(row, ContractCode="SILBA05"))
    elif problem == "no update":
        row["LastUpdate"] = None
    elif problem == "wrong value unit":
        row["TradesValueCurrencyEnDesc"] = "Dollars"
    else:
        row["LastTradedPriceTime"] = "99:90:00"
    monkeypatch.setattr(watch, "_futures_payload", lambda: payload)

    with pytest.raises(RuntimeError, match="Could not validate the IME futures market watch"):
        fima.get_ime_futures_market_watch()


@pytest.mark.parametrize("failure", [None, "stale", "redirect", "html", "timeout"])
def test_futures_watch_establishes_public_session_and_checks_transport(monkeypatch, copper, failure):
    session = Mock()
    session.__enter__ = Mock(return_value=session)
    session.__exit__ = Mock()
    board_date = "Thu, 24 Dec 2026 09:11:16 GMT"
    board = Mock(status_code=200, headers={"Date": board_date})
    snapshot = Mock(status_code=302 if failure == "redirect" else 200,
                    headers={"Content-Type": "text/html" if failure == "html" else "application/json",
                             "Date": "Thu, 24 Dec 2026 08:11:16 GMT" if failure == "stale" else board_date})
    snapshot.json.return_value = [copper]
    session.get.side_effect = [board, requests.Timeout() if failure == "timeout" else snapshot]
    monkeypatch.setattr(watch.requests, "Session", lambda: session)

    if failure:
        with pytest.raises(RuntimeError):
            fima.get_ime_futures_market_watch()
    else:
        assert fima.get_ime_futures_market_watch().ContractCode.tolist() == ["CUBA05"]
    root, get = session.get.call_args_list
    assert root.args[0] == "https://cdn.ime.co.ir/"
    assert get.args[0] == "https://cdn.ime.co.ir/GetFMarketData"
    assert get.kwargs["headers"]["Referer"] == root.args[0]
    assert get.kwargs["timeout"] and get.kwargs["allow_redirects"] is False
    session.__exit__.assert_called_once()
