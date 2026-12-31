"""Take a bounded CDC snapshot from the official IME board in Chromium."""

import pandas as pd

from ._ime_cdc import GOLD_COIN_CHANGE, fetch_catalog, parse_date
from ._ime_market_watch import (
    _BOARD_URL, _TEHRAN, _contract_id, _number, _quantity, _text,
    _trade_dtypes, _trade_fields, _watch_filter, _watch_frame,
)
from ._ime_watch_browser import _board_snapshot, _local_timestamp


_CDC_DTYPES = {
    "Symbol": "string",
    "ContractID": "string",
    "InstrumentName": "string",
    "CertificateSize": "Float64",
    "CertificateSizeUnit": "string",
    "PriceCurrency": "string",
    "PriceUnit": "string",
    "VolumeUnit": "string",
    "TradeValueCurrency": "string",
    "LastSettlementPrice": "Float64",
    "LastSettlementJalaliDate": "string",
    "LastSettlementGregorianDate": "datetime64[ns]",
    "TotalTradableAssets": "Int64",
    "UpdatedAt": f"datetime64[ns, {_TEHRAN}]",
    "OrdersAt": f"datetime64[ns, {_TEHRAN}]",
    **_trade_dtypes(3),
}


def _snapshot():
    return _board_snapshot("updateCDCMarketsInfo", "CDC")


def _cdc_row(row, instrument):
    day = row["LastSettlementPricePersianDate"]
    settlement = parse_date(day) if day else None
    updated_at = _local_timestamp(row["LastUpdate"])
    if (instrument.symbol == "GoldCoin" and instrument.size == 0.001 and pd.notna(updated_at)
            and updated_at.date() < GOLD_COIN_CHANGE.togregorian()):
        raise ValueError("The GoldCoin snapshot predates the current quotation basis")
    return {
        "Symbol": instrument.symbol,
        "ContractID": _contract_id(row["ContractID"]),
        "InstrumentName": instrument.name,
        "CertificateSize": instrument.size,
        "CertificateSizeUnit": instrument.unit,
        "PriceCurrency": "IRR",
        "PriceUnit": "certificate",
        "VolumeUnit": "certificate",
        "TradeValueCurrency": "IRR",
        "LastSettlementPrice": _number(row["LastSettlementPrice"]),
        "LastSettlementJalaliDate": settlement.isoformat() if settlement else None,
        "LastSettlementGregorianDate": settlement.togregorian() if settlement else pd.NaT,
        "TotalTradableAssets": _quantity(row["TotalAsset"]),
        "UpdatedAt": updated_at,
        "OrdersAt": _local_timestamp(row["OrdersDateTime"]),
        **_trade_fields(row, depth=3),
    }


def cdc_watch(symbol):
    if symbol is not None:
        _text(symbol)
    instruments = fetch_catalog()
    if symbol is not None and symbol not in instruments:
        raise ValueError(f"Unknown IME CDC symbol: {symbol!r}")
    try:
        payload = _snapshot()
        codes = {_text(row["ContractCode"]) for row in payload}
        missing, extra = instruments.keys() - codes, codes - instruments.keys()
        if missing or extra:
            raise ValueError(f"CDC board differs from the official catalog (missing {sorted(missing)}, extra {sorted(extra)})")
        rows = [_cdc_row(row, instruments[row["ContractCode"]]) for row in payload]
        frame = _watch_frame(rows, _CDC_DTYPES, "Symbol", _BOARD_URL)
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RuntimeError(f"Could not validate the IME CDC market watch: {exc}") from exc
    return _watch_filter(frame, "Symbol", symbol)
