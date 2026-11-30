"""Free, keyless CoinPaprika data for personal/non-commercial use.

Powered by CoinPaprika (https://coinpaprika.com). See docs/crypto.md for
source contracts, missing supply, history coverage and provider-data rights.
"""

import datetime as _dt
import json as _json
import math as _math
import re as _re
import time as _time
from email.utils import parsedate_to_datetime as _parsedate
from urllib.parse import quote as _quote, urlencode as _urlencode, urljoin as _urljoin, urlsplit as _urlsplit

import pandas as pd
import requests as _requests

__all__ = ["get_crypto_coins", "get_crypto_tickers", "get_crypto_history", "get_crypto_global"]

_BASE = "https://api.coinpaprika.com/v1/"
_MAX_BYTES = 24 * 1024 * 1024
_RETRY = {429, 500, 502, 503, 504}
_COINS = {"CoinID": "string", "Symbol": "string", "Name": "string", "Rank": "Int64",
          "IsActive": "boolean", "Type": "string"}
_TICKERS = {"CoinID": "string", "Symbol": "string", "Name": "string", "PriceUSD": "Float64",
            "MarketCapUSD": "Float64", "Volume24hUSD": "Float64", "CirculatingSupply": "Float64",
            "LastUpdated": "datetime64[ns, UTC]"}
_HISTORY = {"CoinID": "string", "Timestamp": "datetime64[ns, UTC]", "PriceUSD": "Float64",
            "MarketCapUSD": "Float64", "Volume24hUSD": "Float64"}
_GLOBAL = {"TotalMarketCapUSD": "Float64", "TotalVolume24hUSD": "Float64",
           "BitcoinDominancePercent": "Float64", "ActiveCryptocurrencies": "Int64"}


def _now():
    return _dt.datetime.now(_dt.timezone.utc)


def _require(condition, message):
    if not condition:
        raise RuntimeError("CoinPaprika: " + message)


def _get(path, params=None):
    url = _BASE + path + ("?" + _urlencode(params) if params else "")
    deadline = _time.monotonic() + 100
    with _requests.Session() as session:
        session.max_redirects = 3
        for attempt in range(3):
            target, retry_after, cause = url, "", None
            try:
                for hop in range(4):
                    remaining = deadline - _time.monotonic()
                    _require(remaining > 0, "request time budget exceeded")
                    with session.get(target, timeout=(min(10, remaining), min(20, remaining)),
                                     stream=True, allow_redirects=False) as response:
                        status = response.status_code
                        if status in {301, 302, 303, 307, 308}:
                            location = response.headers.get("Location")
                            _require(location and hop < 3, "missing or excessive redirects")
                            target = _urljoin(target, location)
                            old, new = _urlsplit(url), _urlsplit(target)
                            _require(new.scheme == "https" and new.netloc == old.netloc
                                     and new.path.rstrip("/") == old.path.rstrip("/")
                                     and new.query == old.query and not new.fragment,
                                     "redirect changed the request scope")
                            continue
                        if status in _RETRY:
                            reason = f"HTTP {status} (rate limit or transient provider failure)"
                            retry_after = response.headers.get("Retry-After", "")
                            break
                        if status == 402:
                            raise RuntimeError("CoinPaprika: HTTP 402; requested data unavailable on free keyless access")
                        _require(status == 200, f"HTTP {status}; request rejected (check CoinID/access/provider status)")
                        _require(response.headers.get("Content-Type", "").split(";")[0].strip().lower()
                                 == "application/json", "expected a JSON response")
                        body = bytearray()
                        for chunk in response.iter_content(65536):
                            body.extend(chunk)
                            _require(len(body) <= _MAX_BYTES, "response exceeds payload limit")
                            _require(_time.monotonic() < deadline, "request time budget exceeded")
                        try:
                            payload = _json.loads(body)
                        except (ValueError, UnicodeError) as exc:
                            raise RuntimeError("CoinPaprika: malformed JSON") from exc
                        _require(not (isinstance(payload, dict) and "error" in payload),
                                 "provider returned an error payload")
                        return payload, url
            except _requests.exceptions.SSLError as exc:
                raise RuntimeError("CoinPaprika: TLS verification failed") from exc
            except (_requests.ConnectionError, _requests.Timeout) as exc:
                reason, cause = "network connection/timeout failure", exc
            except _requests.RequestException as exc:
                raise RuntimeError("CoinPaprika: HTTP transport failure") from exc
            _require(attempt < 2, reason + "; retries exhausted")
            delay = 2 ** attempt
            if retry_after:
                try:
                    delay = (float(retry_after) if _re.fullmatch(r"[0-9]+", retry_after)
                             else (_parsedate(retry_after) - _now()).total_seconds())
                except (ValueError, TypeError, OverflowError):
                    raise RuntimeError("CoinPaprika: invalid Retry-After; retry later") from cause
                _require(_math.isfinite(delay) and delay <= 10,
                         "rate limit requires a longer wait; retry later")
            _require(_time.monotonic() + max(0, delay) < deadline, "request time budget exceeded")
            _time.sleep(max(0, delay))


def _coin_id(value):
    # IDs are opaque source strings, including punctuation. Encode as one path
    # segment at the call site; do not impose a guessed symbol/slug grammar.
    if (not isinstance(value, str) or not value.strip() or len(value) > 512
            or value in {".", ".."} or _re.search(r"[\x00-\x1f\x7f]", value)):
        raise ValueError("coin_id must be a nonempty exact CoinPaprika CoinID, e.g. 'btc-bitcoin'; use get_crypto_coins")
    return value


def _field(row, key):
    _require(isinstance(row, dict) and key in row, f"missing required field {key}")
    return row[key]


def _text(value):
    _require(value is None or isinstance(value, str), "invalid text field")
    return pd.NA if value is None or value == "" else value


def _number(value, *, integer=False):
    if value is None or (isinstance(value, str) and value == ""):
        return pd.NA
    _require(type(value) in (int, float), "invalid numeric field")
    try:
        valid = _math.isfinite(value) and value >= 0 and (not integer or int(value) == value)
        if integer:
            valid = valid and value <= 2**63 - 1
    except OverflowError:
        valid = False
    _require(valid, "invalid numeric field")
    return value


def _timestamp(value, *, nullable=True):
    if nullable and (value is None or value == ""):
        return pd.NaT
    _require(isinstance(value, str) and bool(_re.fullmatch(
        r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})", value)),
        "invalid or timezone-naive timestamp")
    try:
        return pd.Timestamp(value).tz_convert("UTC").as_unit("ns")
    except (ValueError, OverflowError) as exc:
        raise RuntimeError("CoinPaprika: invalid timestamp") from exc


def _records(payload):
    _require(isinstance(payload, list) and all(isinstance(row, dict) for row in payload),
             "expected an array of records")
    return payload


def _identity(row):
    identifier = _field(row, "id")
    try:
        _coin_id(identifier)
    except ValueError as exc:
        raise RuntimeError("CoinPaprika: invalid asset identity") from exc
    return [identifier, _text(_field(row, "symbol")), _text(_field(row, "name"))]


def _frame(rows, schema, url, unique=None):
    frame = pd.DataFrame({column: pd.Series([row[index] for row in rows], dtype=dtype)
                          for index, (column, dtype) in enumerate(schema.items())})
    if unique:
        _require(not frame.duplicated(unique).any(), "duplicate records")
    frame.attrs.update(Source="CoinPaprika", SourceURL=url,
                       Attribution="Powered by CoinPaprika — https://coinpaprika.com",
                       DataLicense="Personal/non-commercial use only; https://coinpaprika.com/terms-api",
                       RetrievedAt=_now().isoformat())
    return frame


def get_crypto_coins(search: str | None = None, active_only: bool = True) -> pd.DataFrame:
    """Return CoinPaprika's coin catalogue with stable CoinID identifiers.

    search: optional case-insensitive name/symbol substring or exact CoinID.
    active_only: include only source-active coins when True (default).
    Returns a typed DataFrame; duplicate symbols remain separate assets.
    Raises ValueError for invalid inputs, RuntimeError for provider failures.
    Source/data rights and column definitions: docs/crypto.md.
    """
    if search is not None and (not isinstance(search, str) or not search.strip()):
        raise ValueError("search must be a nonempty string or None")
    if type(active_only) is not bool:
        raise ValueError("active_only must be bool")
    payload, url = _get("coins")
    rows = []
    for row in _records(payload):
        active = _field(row, "is_active")
        _require(active is None or type(active) is bool, "invalid active flag")
        rows.append([*_identity(row), _number(_field(row, "rank"), integer=True),
                     active, _text(_field(row, "type"))])
    frame = _frame(rows, _COINS, url, "CoinID")
    if active_only:
        frame = frame.loc[frame.IsActive.fillna(False)]
    if search is not None:
        query = search.strip().casefold()
        frame = frame.loc[frame.Name.str.casefold().str.contains(query, regex=False, na=False)
                          | frame.Symbol.str.casefold().str.contains(query, regex=False, na=False)
                          | frame.CoinID.str.casefold().eq(query)]
    return frame.reset_index(drop=True)


def get_crypto_tickers(coin_id: str | None = None) -> pd.DataFrame:
    """Return aggregated USD reference prices, market caps and 24h traded values.

    coin_id: exact CoinPaprika ID or None for the free-tier ticker list.
    Returns one row for an ID; CirculatingSupply is quantity, unknown if omitted.
    LastUpdated retains source time in UTC, distinct from retrieval time.
    Raises ValueError for invalid IDs, RuntimeError for provider/schema failures.
    These delayed reference prices are not executable quotes; see docs/crypto.md.
    """
    path = "tickers" if coin_id is None else "tickers/" + _quote(_coin_id(coin_id), safe="")
    payload, url = _get(path, {"quotes": "USD"})
    records = _records(payload) if coin_id is None else [payload]
    rows, missing_supply = [], []
    for row in records:
        identity = _identity(row)
        _require(coin_id is None or identity[0] == coin_id, "ticker identity differs from requested CoinID")
        usd = _field(_field(row, "quotes"), "USD")
        if "circulating_supply" not in row:
            missing_supply.append(identity[0])
        rows.append([*identity, _number(_field(usd, "price")), _number(_field(usd, "market_cap")),
                     _number(_field(usd, "volume_24h")), _number(row.get("circulating_supply")),
                     _timestamp(_field(row, "last_updated"))])
    frame = _frame(rows, _TICKERS, url, "CoinID")
    frame.attrs.update(Currency="USD", MissingCirculatingSupply=tuple(missing_supply))
    return frame


def get_crypto_history(coin_id: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Return daily USD observations for an inclusive Gregorian date interval.

    coin_id: exact CoinPaprika asset ID; start_date/end_date: YYYY-MM-DD UTC.
    Accepts the last 365 UTC dates including today; future/older dates are rejected.
    Returns source timestamps and values, not OHLCV; gaps stay absent in Coverage.
    Raises ValueError for invalid/unsupported ranges, RuntimeError for source failures.
    Empty successful responses retain the schema and report NoData in Coverage.
    """
    _coin_id(coin_id)
    dates = []
    for value in (start_date, end_date):
        if not isinstance(value, str) or not _re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
            raise ValueError("dates must be Gregorian YYYY-MM-DD")
        try:
            dates.append(_dt.date.fromisoformat(value))
        except ValueError as exc:
            raise ValueError("dates must be valid Gregorian YYYY-MM-DD") from exc
    start, end = dates
    now = _now()
    if start > end or end > now.date():
        raise ValueError("start_date must be <= end_date, and end_date cannot be in the future (UTC)")
    earliest = now.date() - _dt.timedelta(days=364)
    if start < earliest:
        raise ValueError(f"unsupported free-tier history: start_date must be >= {earliest} (last 365 UTC dates)")
    boundary = (end + _dt.timedelta(days=1)).isoformat() if end < now.date() else now.isoformat()
    payload, url = _get(f"tickers/{_quote(coin_id, safe='')}/historical",
                        {"start": start_date, "end": boundary, "interval": "24h", "quote": "usd", "limit": 1000})
    rows = []
    for row in _records(payload):
        timestamp = _timestamp(_field(row, "timestamp"), nullable=False)
        _require(start <= timestamp.date() <= end and timestamp <= now,
                 "history timestamp outside requested range")
        rows.append([coin_id, timestamp, _number(_field(row, "price")),
                     _number(_field(row, "market_cap")), _number(_field(row, "volume_24h"))])
    frame = _frame(rows, _HISTORY, url, "Timestamp").sort_values("Timestamp").reset_index(drop=True)
    days = frame.Timestamp.dt.strftime("%Y-%m-%d")
    _require(not days.duplicated().any(), "multiple observations in one UTC day")
    expected = tuple(day.strftime("%Y-%m-%d") for day in pd.date_range(start, end))
    returned = set(days)
    missing = tuple(day for day in expected if day not in returned)
    nulls = tuple(days[frame[["PriceUSD", "MarketCapUSD", "Volume24hUSD"]].isna().any(axis=1)])
    frame.attrs.update(Currency="USD", Interval="24h", Coverage={
        "StartDate": start_date, "EndDate": end_date, "EarliestAcceptedDate": earliest.isoformat(),
        "ReturnedDates": tuple(days), "MissingDates": missing, "NullDates": nulls,
        "Status": "NoData" if frame.empty else "Incomplete" if missing else "Complete",
        "Warnings": (("Source observations are missing; no days were filled or inferred.",) if missing else ())
    })
    return frame


def get_crypto_global() -> pd.DataFrame:
    """Return one row of CoinPaprika's aggregate USD market statistics.

    No parameters. ActiveCryptocurrencies counts coins with current source prices.
    BitcoinDominancePercent is percentage points of source total market cap.
    Returns nullable metrics without independently calculating worldwide totals.
    Raises RuntimeError for HTTP, JSON or schema failures; see docs/crypto.md.
    """
    payload, url = _get("global")
    rows = [[_number(_field(payload, "market_cap_usd")), _number(_field(payload, "volume_24h_usd")),
             _number(_field(payload, "bitcoin_dominance_percentage")),
             _number(_field(payload, "cryptocurrencies_number"), integer=True)]]
    frame = _frame(rows, _GLOBAL, url)
    updated = _number(_field(payload, "last_updated"), integer=True)
    try:
        frame.attrs.update(Currency="USD", SourceLastUpdated=(None if updated is pd.NA
                           else pd.Timestamp(updated, unit="s", tz="UTC").isoformat()))
    except (ValueError, OverflowError) as exc:
        raise RuntimeError("CoinPaprika: invalid global update timestamp") from exc
    return frame
