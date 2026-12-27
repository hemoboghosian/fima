import hashlib
import json
import re
import socket

import pandas as pd
import pytest
import requests

from fima import CBI, _cbi_omo_archive, get_cbi_open_market_operations


_COLUMNS = [
    "JalaliDate", "GregorianDate", "JalaliCatalogDate", "AuctionNumber", "OperationType", "RepoParticipants",
    "SubmittedRepo", "AcceptedRepo", "MaturedRepo", "OutstandingRepo", "RepoMaturityDays",
    "MinimumRepoRate", "MinimumAcceptedRepoRate", "SubmittedOutrightPurchase", "AcceptedOutrightPurchase",
]


def test_offline_snapshot_values_and_provenance(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("The CBI OMO archive attempted to use the network")

    monkeypatch.setattr(requests.Session, "request", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    assert get_cbi_open_market_operations is CBI.get_cbi_open_market_operations
    result = get_cbi_open_market_operations()
    assert result.columns.tolist() == _COLUMNS
    assert result.dtypes.astype(str).tolist() == [
        "string", "datetime64[ns]", "string", "int64", "string", "int64",
        "float64", "float64", "float64", "float64", "int64", "float64", "float64", "float64", "float64",
    ]
    assert result["JalaliDate"].is_monotonic_increasing and result["JalaliDate"].is_unique
    assert result["AuctionNumber"].tolist() == list(range(1, 37))
    assert result["GregorianDate"].is_monotonic_increasing and isinstance(result.index, pd.RangeIndex)
    assert result.attrs["CoverageStart"] == "1405-01-17" and result.attrs["CoverageEnd"] == "1405-09-16"
    assert result.attrs["CoverageComplete"] and result.attrs["MissingAuctionNumbers"] == []
    assert result.attrs["Unit"] == "TrillionRials" and result.attrs["Currency"] == "IRR"
    assert result.attrs["RateUnit"] == "PercentagePoints" and result.attrs["Frequency"] == "Auction"
    assert result.attrs["UpdateStatus"] == "NotChecked" and result.attrs["LastCheckedAt"] is None

    first, last = result.iloc[0], result.iloc[-1]
    assert tuple(first[_COLUMNS[5:12]]) == (15, 3592.0, 3592.0, 5994.6, 3592.0, 7, 23.00)
    assert last["GregorianDate"] == pd.Timestamp("2026-12-07")
    assert tuple(last[_COLUMNS[5:13]]) == (21, 4573.2, 4573.2, 3934.6, 4573.2, 7, 32.00, 32.00)
    assert result.iloc[[12, 13]]["RepoMaturityDays"].tolist() == [8, 6]
    provenance = result.attrs["Provenance"]
    assert list(provenance) == result["JalaliDate"].tolist()
    assert all(re.fullmatch(r"[a-f0-9]{64}", info["SHA256"]) and info["Page"] == 1 for info in provenance.values())
    assert provenance["1405-09-16"]["SourceURL"] == "https://www.cbi.ir/page/37368.aspx"
    assert provenance["1405-09-16"]["RepoRows"]["MinimumAcceptedRepoRate"] == 8
    assert result.attrs["Catalog"]["ObservationCount"] == 36


def test_repo_rates_and_outright_values_preserve_nulls_and_zeros():
    rows = get_cbi_open_market_operations().set_index("AuctionNumber")
    assert rows["MinimumAcceptedRepoRate"].isna().sum() == 33
    assert tuple(rows.loc[34, ["MinimumRepoRate", "MinimumAcceptedRepoRate"]]) == (32.30, 31.90)
    assert tuple(rows.loc[35, ["MinimumRepoRate", "MinimumAcceptedRepoRate"]]) == (32.50, 32.00)

    columns = ["SubmittedOutrightPurchase", "AcceptedOutrightPurchase"]
    assert rows.loc[1, columns].isna().all()
    assert rows.loc[12, columns].tolist() == [0.0, 0.0]
    assert rows.loc[32, columns].tolist() == [0.0, 0.0]
    assert rows.loc[24, columns].tolist() == [195.2, 195.2]
    assert rows.loc[25, columns].tolist() == [20.6, 20.6]
    assert rows.loc[24, "OperationType"] == "RepoAndOutrightPurchase"
    assert rows.loc[24, "AcceptedRepo"] == 700.0 and rows.loc[12, "OperationType"] == "Repo"
    assert rows["SubmittedOutrightPurchase"].isna().sum() == 16


def test_date_filters_use_the_auction_date():
    recent = get_cbi_open_market_operations("1405-08-11", "1405-08-18")
    assert recent["JalaliDate"].tolist() == ["1405-08-11", "1405-08-18"]
    assert recent["JalaliCatalogDate"].tolist() == ["1405-08-16", "1405-08-18"]
    assert recent.attrs["CoverageComplete"] and list(recent.attrs["Provenance"]) == recent["JalaliDate"].tolist()
    assert get_cbi_open_market_operations("1405-09-16")["AuctionNumber"].tolist() == [36]
    assert get_cbi_open_market_operations(end_date="1405-01-17")["AuctionNumber"].tolist() == [1]

    between = get_cbi_open_market_operations("1405-08-16", "1405-08-16")
    assert between.empty and between.attrs["CoverageComplete"]
    assert between.dtypes.equals(recent.dtypes) and between.attrs["CoverageStart"] is None
    later = get_cbi_open_market_operations("1405-09-16", "1405-09-23")
    assert later["AuctionNumber"].tolist() == [36] and not later.attrs["CoverageComplete"]
    assert later.attrs["SourceCoverageEnd"] == "1405-09-16"


@pytest.mark.parametrize("start,end", [
    ("1405-07-31", None), (None, "1405/09/16"), ("۱۴۰۵-۰۹-۱۶", None), ("1405-09-16", "1405-09-02"),
])
def test_invalid_auction_date_bounds(start, end):
    with pytest.raises(ValueError):
        get_cbi_open_market_operations(start, end)


@pytest.mark.parametrize("update_hash,message", [(False, "checksum"), (True, "repo figures")])
def test_archive_checks_integrity_before_filtering(tmp_path, monkeypatch, update_hash, message):
    root = _cbi_omo_archive.files("fima").joinpath("data")
    archive = tmp_path / "data"
    archive.mkdir()
    raw = root.joinpath("cbi_omo.csv").read_bytes().replace(b"3592.0,3592.0", b"3592.0,9999.0", 1)
    meta = json.loads(root.joinpath("cbi_omo.json").read_bytes())
    if update_hash:
        meta["SHA256"] = hashlib.sha256(raw).hexdigest()
    (archive / "cbi_omo.csv").write_bytes(raw)
    (archive / "cbi_omo.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(_cbi_omo_archive, "files", lambda name: tmp_path)
    with pytest.raises(ValueError, match=message):
        get_cbi_open_market_operations("1405-09-02")
