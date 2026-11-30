"""Opt-in checks of the exact live payloads used by the public adapter.

Run explicitly with FIMA_CRYPTO_LIVE=1; stops further requests after a failure.
No observations are written to disk. No fallback around provider restrictions.
"""

import datetime as dt
import os

import pandas as pd
import pytest

from fima import Crypto as crypto

pytestmark = [pytest.mark.integration,
              pytest.mark.skipif(os.environ.get("FIMA_CRYPTO_LIVE") != "1",
                                 reason="set FIMA_CRYPTO_LIVE=1 for CoinPaprika live checks")]


def test_five_approved_endpoints_match_source(monkeypatch):
    original = crypto._get
    captured = {}

    def get(path, params=None):
        payload, url = original(path, params)
        captured[path] = payload
        return payload, url

    monkeypatch.setattr(crypto, "_get", get)
    coins = crypto.get_crypto_coins(active_only=False).set_index("CoinID")
    assert coins.index.is_unique and "btc-bitcoin" in coins.index
    btc = next(row for row in captured["coins"] if row["id"] == "btc-bitcoin")
    assert coins.loc["btc-bitcoin", "Symbol"] == btc["symbol"] == "BTC"
    assert coins.loc["btc-bitcoin", "IsActive"] == btc["is_active"]
    for identifier in (None, "btc-bitcoin"):
        frame = crypto.get_crypto_tickers(identifier).set_index("CoinID")
        payload = captured["tickers" if identifier is None else "tickers/btc-bitcoin"]
        records = payload if isinstance(payload, list) else [payload]
        assert len(frame) == len(records)
        source = next(row for row in records if row["id"] == "btc-bitcoin")
        for column, field in [("PriceUSD", "price"), ("MarketCapUSD", "market_cap"), ("Volume24hUSD", "volume_24h")]:
            assert frame.loc["btc-bitcoin", column] == source["quotes"]["USD"][field]
        assert frame.loc["btc-bitcoin", "LastUpdated"] == pd.Timestamp(source["last_updated"])
        supply = source.get("circulating_supply")
        if supply is None:
            assert pd.isna(frame.loc["btc-bitcoin", "CirculatingSupply"])
        else:
            assert frame.loc["btc-bitcoin", "CirculatingSupply"] == supply

    today = dt.datetime.now(dt.timezone.utc).date()
    start, end = today - dt.timedelta(days=4), today - dt.timedelta(days=1)
    history = crypto.get_crypto_history("btc-bitcoin", start.isoformat(), end.isoformat())
    records = captured["tickers/btc-bitcoin/historical"]
    assert len(history) == len(records) > 0
    by_time = {pd.Timestamp(row["timestamp"]): row for row in records}
    for row in history.itertuples(index=False):
        source = by_time[row.Timestamp]
        assert row.CoinID == "btc-bitcoin" and start <= row.Timestamp.date() <= end
        assert (row.PriceUSD, row.MarketCapUSD, row.Volume24hUSD) == (
            source["price"], source["market_cap"], source["volume_24h"])
    expected = {day.strftime("%Y-%m-%d") for day in pd.date_range(start, end)}
    returned = set(history.Timestamp.dt.strftime("%Y-%m-%d"))
    assert set(history.attrs["Coverage"]["MissingDates"]) == expected - returned

    row = crypto.get_crypto_global().iloc[0]
    source = captured["global"]
    assert (row.TotalMarketCapUSD, row.TotalVolume24hUSD, row.BitcoinDominancePercent,
            row.ActiveCryptocurrencies) == (source["market_cap_usd"], source["volume_24h_usd"],
            source["bitcoin_dominance_percentage"], source["cryptocurrencies_number"])
