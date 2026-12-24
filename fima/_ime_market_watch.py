"""Read and validate public IME market-watch snapshots."""

from datetime import time, timedelta
from decimal import Decimal
from email.utils import parsedate_to_datetime
from math import isfinite
import re

import pandas as pd
import requests


_BOARD_URL = "https://cdn.ime.co.ir/"
_FUTURES_URL = _BOARD_URL + "GetFMarketData"
_TIMEOUT = (8, 15)
_TEHRAN = "Asia/Tehran"
_DOTNET_DATE = re.compile(r"/Date\((-?\d+)\)/")
_SIZE_UNITS = {"گرم": "g", "کیلوگرم": "kg"}
_PRICES = {
    "OpeningPrice": "FirstTradedPrice",
    "HighPrice": "HighTradedPrice",
    "LowPrice": "LowTradedPrice",
    "LastPrice": "LastTradedPrice",
}


def _number(value):
    if value is None:
        return None
    if type(value) not in (int, float) or not isfinite(value):
        raise ValueError(f"Expected a finite number, received {value!r}")
    return value


def _quantity(value):
    number = _number(value)
    if number is not None and (number < 0 or int(number) != number):
        raise ValueError(f"Expected a non-negative whole quantity, received {value!r}")
    return None if number is None else int(number)


def _text(value):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError(f"Expected non-empty source text, received {value!r}")
    return value


def _trade_time(value):
    if value in ("", None):
        return None
    if not re.fullmatch(r"[0-9]{2}:[0-9]{2}:[0-9]{2}", _text(value)):
        raise ValueError(f"Invalid source trade time: {value!r}")
    return time.fromisoformat(value).isoformat()


def _trade_value(row):
    value = _number(row["TradesValue"])
    if value is None:
        return None
    if row["TradesValueCurrencyEnDesc"] != "Thousand Rials":
        raise ValueError("Unrecognized IME trade-value currency or scale")
    rials = Decimal(str(value)) * 1000
    if rials < 0 or rials != rials.to_integral_value():
        raise ValueError(f"Invalid IME trade value in rials: {rials}")
    return int(rials)


def _contract_id(value):
    identifier = _quantity(value)
    if not identifier:
        raise ValueError("Missing or invalid IME market-watch ContractID")
    return str(identifier)


def _trade_fields(row, depth):
    if row["ContractCurrencyEnDesc"] != "Rials":
        raise ValueError("Unrecognized IME quotation currency")
    result = {column: _number(row[key]) for column, key in _PRICES.items()}
    result.update(
        TransactionCount=_quantity(row["TradesCount"]),
        TradeVolume=_quantity(row["TradesVolume"]),
        TradeValue=_trade_value(row),
        FirstTradeTime=_trade_time(row["FirstTradedPriceTime"]),
        LastTradeTime=_trade_time(row["LastTradedPriceTime"]),
    )
    for level in range(1, depth + 1):
        for side in ("Bid", "Ask"):
            price, volume = f"{side}Price{level}", f"{side}Volume{level}"
            result[price] = _number(row[price])
            result[volume] = _quantity(row[volume])
    return result


def _trade_dtypes(depth):
    dtypes = dict.fromkeys(_PRICES, "Float64")
    dtypes.update(
        TransactionCount="Int64", TradeVolume="Int64", TradeValue="Int64",
        FirstTradeTime="string", LastTradeTime="string",
    )
    for level in range(1, depth + 1):
        dtypes.update({f"BidPrice{level}": "Float64", f"BidVolume{level}": "Int64",
                       f"AskPrice{level}": "Float64", f"AskVolume{level}": "Int64"})
    return dtypes


def _watch_frame(rows, dtypes, code_column, source):
    if not rows:
        raise ValueError("The watch contains no instruments")
    frame = pd.DataFrame({name: pd.array([row[name] for row in rows], dtype=dtype)
                          for name, dtype in dtypes.items()})
    if frame[code_column].duplicated().any() or frame.ContractID.duplicated().any():
        raise ValueError("Repeated instrument code or ID")
    if frame.UpdatedAt.isna().all():
        raise ValueError("The watch contains no source update timestamps")
    frame.attrs.update(source=source, retrieved_at=pd.Timestamp.now(tz="UTC"))
    return frame


def _watch_filter(frame, column, code):
    if code is None:
        return frame
    matches = frame.loc[frame[column] == code]
    if matches.empty:
        raise ValueError(f"{code!r} is absent from the current IME market watch")
    return matches.reset_index(drop=True)


def _dotnet_timestamp(value):
    if value is None:
        return pd.NaT
    match = _DOTNET_DATE.fullmatch(_text(value))
    if not match:
        raise ValueError(f"Unrecognized futures timestamp: {value!r}")
    return pd.to_datetime(int(match[1]), unit="ms", utc=True).tz_convert(_TEHRAN)


def _gregorian_day(value):
    timestamp = _dotnet_timestamp(value)
    return timestamp.normalize().tz_localize(None) if pd.notna(timestamp) else pd.NaT


_FUTURES_DTYPES = {
    "ContractCode": "string",
    "ContractID": "string",
    "InstrumentName": "string",
    "ContractSize": "Float64",
    "PriceCurrency": "string",
    "PriceUnit": "string",
    "VolumeUnit": "string",
    "TradeValueCurrency": "string",
    "LastTradingGregorianDate": "datetime64[ns]",
    "LastSettlementPrice": "Float64",
    "LastSettlementGregorianDate": "datetime64[ns]",
    "OpenInterest": "Int64",
    "IsExpired": "boolean",
    "UpdatedAt": f"datetime64[ns, {_TEHRAN}]",
    "OrdersAt": f"datetime64[ns, {_TEHRAN}]",
    **_trade_dtypes(5),
}


def _futures_row(row):
    unit = _text(row["ContractSizeUnitFaDesc"])
    size = _number(row["ContractSize"])
    if size is None or size <= 0 or type(row["Expired"]) is not bool:
        raise ValueError("Invalid futures contract size or expiry flag")
    return {
        "ContractCode": _text(row["ContractCode"]),
        "ContractID": _contract_id(row["ContractID"]),
        "InstrumentName": _text(row["ContractDescription"]),
        "ContractSize": size,
        "PriceCurrency": "IRR",
        "PriceUnit": _SIZE_UNITS.get(unit, unit),
        "VolumeUnit": "contract",
        "TradeValueCurrency": "IRR",
        "LastTradingGregorianDate": _gregorian_day(row["LastTradingDate"]),
        "LastSettlementPrice": _number(row["LastSettlementPrice"]),
        "LastSettlementGregorianDate": _gregorian_day(row["LastSettlementPriceDate"]),
        "OpenInterest": _quantity(row["OpenInterests"]),
        "IsExpired": row["Expired"],
        "UpdatedAt": _dotnet_timestamp(row["LastUpdate"]),
        "OrdersAt": _dotnet_timestamp(row["OrdersDateTime"]),
        **_trade_fields(row, depth=5),
    }


def _futures_payload():
    with requests.Session() as session:
        board = session.get(_BOARD_URL, timeout=_TIMEOUT, allow_redirects=False)
        if board.status_code != 200:
            raise ValueError(f"Unexpected IME market-watch page (HTTP {board.status_code})")
        snapshot = session.get(
            _FUTURES_URL, timeout=_TIMEOUT, allow_redirects=False,
            headers={"Referer": _BOARD_URL, "Accept": "application/json, text/plain, */*",
                     "Cache-Control": "no-cache"},
        )
        if snapshot.status_code != 200 or "application/json" not in snapshot.headers.get("Content-Type", ""):
            raise ValueError(f"Unexpected IME futures snapshot (HTTP {snapshot.status_code})")
        board_date = board.headers.get("Date")
        snapshot_date = snapshot.headers.get("Date")
        if board_date and snapshot_date:
            # Compare transport dates from the same host. Individual quotes can
            # legitimately be older between sessions or on quiet contracts.
            if parsedate_to_datetime(board_date) - parsedate_to_datetime(snapshot_date) > timedelta(seconds=_TIMEOUT[1]):
                raise ValueError("The IME futures response predates the market-watch session")
        return snapshot.json()


def futures_watch(contract_code):
    if contract_code is not None:
        _text(contract_code)
    try:
        payload = _futures_payload()
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise ValueError("Expected a list of IME futures contracts")
        frame = _watch_frame([_futures_row(row) for row in payload], _FUTURES_DTYPES, "ContractCode", _FUTURES_URL)
    except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError(f"Could not validate the IME futures market watch: {exc}") from exc
    return _watch_filter(frame, "ContractCode", contract_code)
