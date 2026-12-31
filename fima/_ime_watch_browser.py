"""Capture a full snapshot from the public IME board's browser session."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from urllib.parse import urlsplit

import pandas as pd

from ._ime_market_watch import _BOARD_URL, _TEHRAN, _text


_PAGE_TIMEOUT = 15_000
_NAVIGATION_TIMEOUT = 30_000
_SNAPSHOT_TIMEOUT = 18


def _is_market_hub(value):
    url = urlsplit(value)
    return (url.scheme in ("https", "wss") and url.netloc == "cdn.ime.co.ir"
            and url.path == "/realTimeServer/connect")


def _snapshot_from_message(data, callback):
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
        if not isinstance(message, dict) or message.get("M") != callback:
            continue
        args = message.get("A")
        if not isinstance(args, list) or len(args) != 1:
            raise ValueError("Malformed IME watch message")
        rows = json.loads(args[0]) if isinstance(args[0], str) else args[0]
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            raise ValueError("Expected a complete list of IME watch instruments")
        return rows
    return None


async def _browser_snapshot(callback, market, tab):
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
                    f"Could not start Chromium for the IME {market} watch. "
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
                        rows = _snapshot_from_message(data, callback)
                    except (TypeError, ValueError, AttributeError) as exc:
                        snapshot.set_exception(exc)
                        return
                    if rows is not None:
                        snapshot.set_result(rows)

                def websocket(socket):
                    if _is_market_hub(socket.url):
                        socket.on("framereceived", receive)

                streams = set()

                def response_received(event):
                    if _is_market_hub(event["response"]["url"]):
                        streams.add(event["requestId"])

                def event_received(event):
                    if event["requestId"] in streams:
                        receive(event.get("data", ""))

                cdp.on("Network.responseReceived", response_received)
                cdp.on("Network.eventSourceMessageReceived", event_received)
                page.on("websocket", websocket)
                response = await page.goto(_BOARD_URL, wait_until="domcontentloaded", timeout=_NAVIGATION_TIMEOUT)
                if response is None or response.status != 200 or page.url != _BOARD_URL:
                    raise ValueError("Unexpected IME market-watch document")
                if tab is not None:
                    await page.locator(tab).click(timeout=_PAGE_TIMEOUT)
                return await asyncio.wait_for(snapshot, timeout=_SNAPSHOT_TIMEOUT)
    except asyncio.TimeoutError as exc:
        raise RuntimeError(f"The IME {market} board did not send a complete snapshot before the timeout") from exc
    except Error as exc:
        raise RuntimeError(f"Could not open the IME {market} watch in Chromium: {exc}") from exc


def _board_snapshot(callback, market, tab=None):
    # Keep the synchronous API usable from notebooks with an active event loop.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        pass
    else:
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(lambda: asyncio.run(_browser_snapshot(callback, market, tab))).result()
    return asyncio.run(_browser_snapshot(callback, market, tab))


def _local_timestamp(value):
    if value in ("", None):
        return pd.NaT
    if "T" not in _text(value):
        raise ValueError(f"Unrecognized IME board timestamp: {value!r}")
    timestamp = pd.Timestamp(value)
    if timestamp.tz is None:
        return timestamp.tz_localize(_TEHRAN)
    return timestamp.tz_convert(_TEHRAN)
