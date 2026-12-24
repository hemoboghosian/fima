"""Take a bounded CDC snapshot from the official IME board in Chromium."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import urlsplit

import pandas as pd

from ._ime_cdc import GOLD_COIN_CHANGE, fetch_catalog, parse_date
from ._ime_market_watch import (
    _BOARD_URL, _TEHRAN, _contract_id, _number, _quantity, _text,
    _trade_dtypes, _trade_fields, _watch_filter, _watch_frame,
)


_PAGE_TIMEOUT = 15_000
_SNAPSHOT_TIMEOUT = 18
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


def _cdc_frame_from_message(data):
    try:
        envelope = json.loads(data)
    except ValueError:
        return None
    if not isinstance(envelope, dict):
        return None
    messages = envelope.get("M")
    if not isinstance(messages, list):
        return None
    for message in messages:
        if not isinstance(message, dict) or message.get("M") != "updateCDCMarketsInfo":
            continue
        args = message.get("A")
        if not isinstance(args, list) or len(args) != 1:
            raise ValueError("Malformed CDC watch message")
        rows = json.loads(args[0]) if isinstance(args[0], str) else args[0]
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Expected a complete list of CDC watch instruments")
        return rows
    return None


async def _browser_snapshot():
    from playwright.async_api import Error, async_playwright

    try:
        async with async_playwright() as playwright:
            for channel in (None, "chrome", "msedge"):
                try:
                    browser = await playwright.chromium.launch(channel=channel, timeout=_PAGE_TIMEOUT)
                    break
                except Error as exc:
                    cause = exc
            else:
                raise RuntimeError(
                    "Could not start Chromium for the IME CDC watch. "
                    "Run python -m playwright install chromium or install Chrome or Edge."
                ) from cause

            async with browser:
                page = await browser.new_page()
                cdp = await page.context.new_cdp_session(page)
                await cdp.send("Network.enable")
                snapshot = asyncio.get_running_loop().create_future()

                def receive(data):
                    if snapshot.done():
                        return
                    try:
                        rows = _cdc_frame_from_message(data)
                    except (TypeError, ValueError, AttributeError) as exc:
                        snapshot.set_exception(exc)
                        return
                    if rows is not None:
                        snapshot.set_result(rows)

                def websocket(socket):
                    url = urlsplit(socket.url)
                    if url.hostname == "cdn.ime.co.ir" and url.path == "/realTimeServer/connect":
                        socket.on("framereceived", receive)

                cdp.on("Network.eventSourceMessageReceived", lambda event: receive(event.get("data", "")))
                page.on("websocket", websocket)
                response = await page.goto(_BOARD_URL, wait_until="domcontentloaded", timeout=_PAGE_TIMEOUT)
                if response is None or response.status != 200 or page.url != _BOARD_URL:
                    raise ValueError("Unexpected IME market-watch document")
                return await asyncio.wait_for(snapshot, timeout=_SNAPSHOT_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise RuntimeError("The IME CDC board did not send a complete snapshot before the timeout") from exc
    except Error as exc:
        raise RuntimeError(f"Could not open the IME CDC watch in Chromium: {exc}") from exc


def _snapshot():
    # Keep the synchronous API usable from notebooks with an active event loop.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(_browser_snapshot())).result()
    return asyncio.run(_browser_snapshot())


def _local_timestamp(value):
    if value in ("", None):
        return pd.NaT
    if "T" not in _text(value):
        raise ValueError(f"Unrecognized CDC timestamp: {value!r}")
    timestamp = pd.Timestamp(value)
    if timestamp.tz is None:
        return timestamp.tz_localize(_TEHRAN)
    return timestamp.tz_convert(_TEHRAN)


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
