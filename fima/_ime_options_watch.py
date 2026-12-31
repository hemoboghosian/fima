"""Normalize the public IME board's paired commodity option rows."""

import pandas as pd

from ._ime_cdc import parse_date
from ._ime_market_watch import (
    _BOARD_URL, _TEHRAN, _contract_id, _number, _quantity, _text, _trade_dtypes,
    _trade_fields, _watch_filter, _watch_frame,
)
from ._ime_watch_browser import _board_snapshot, _local_timestamp


_DEPTH = 3
_OPTIONS_DTYPES = {
    "ContractCode": "string",
    "ContractID": "string",
    "ContractDescription": "string",
    "OptionType": "string",
    "CommodityGroup": "string",
    "StrikePrice": "Float64",
    "ExpirationJalaliDate": "string",
    "ExpirationGregorianDate": "datetime64[ns]",
    "ContractSize": "Float64",
    "PriceUnit": "string",
    "PriceCurrency": "string",
    "VolumeUnit": "string",
    "TradeValueCurrency": "string",
    "OpenInterest": "Int64",
    "UpdatedAt": f"datetime64[ns, {_TEHRAN}]",
    "OrdersAt": f"datetime64[ns, {_TEHRAN}]",
    **_trade_dtypes(_DEPTH),
}


def _option_legs(pair):
    # The board shows the expiration in its category caption. Each leg also
    # carries a separate last-trading-date field.
    _, marker, date = _text(pair["ContractCategory"]).partition("تاریخ سررسید:")
    if not marker:
        raise ValueError("Missing expiry date in the IME option category")
    expiry = parse_date(date.strip())
    strike = _number(pair["StrikePrice"])
    if strike is None or strike <= 0:
        raise ValueError("Invalid IME option strike price")
    shared = {
        "CommodityGroup": _text(pair["CommodityGroup"]),
        "StrikePrice": strike,
        "ExpirationJalaliDate": expiry.isoformat(),
        "ExpirationGregorianDate": pd.Timestamp(expiry.togregorian()),
        "UpdatedAt": _local_timestamp(pair["LastUpdate"]),
    }
    for side in ("Call", "Put"):
        leg = {key[len(side):]: value for key, value in pair.items() if key.startswith(side)}
        size = _number(leg["ContractSize"])
        if size is None or size <= 0:
            raise ValueError("Invalid IME option contract size")
        unit = _text(leg["ContractSizeUnitFaDesc"])
        yield {
            **shared,
            "ContractCode": _text(leg["ContractCode"]),
            "ContractID": _contract_id(leg["ContractID"]),
            "ContractDescription": _text(leg["ContractDescription"]),
            "OptionType": side,
            "ContractSize": size,
            "PriceUnit": "unit" if unit == "واحد" else unit,
            "PriceCurrency": "IRR",
            "VolumeUnit": "contract",
            "TradeValueCurrency": "IRR",
            "OpenInterest": _quantity(leg["OpenInterests"]),
            "OrdersAt": _local_timestamp(leg["OrdersDateTime"]),
            **_trade_fields(leg, _DEPTH),
        }


def options_watch(contract_code):
    if contract_code is not None:
        _text(contract_code)
    try:
        payload = _board_snapshot("updateMarketsInfo", "options", '[ng-click="LoadFuture(2)"]')
        rows = [leg for pair in payload for leg in _option_legs(pair)]
        frame = _watch_frame(rows, _OPTIONS_DTYPES, "ContractCode", _BOARD_URL)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError(f"Could not validate the IME options market watch: {exc}") from exc
    return _watch_filter(frame, "ContractCode", contract_code)
