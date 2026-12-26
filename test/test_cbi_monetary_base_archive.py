import hashlib
import json
import re
import socket

import pandas as pd
import pytest
import requests

from fima import CBI, _cbi_monetary_base_archive, get_cbi_monetary_base


_COLUMNS = ["JalaliMonth", "MonetaryBase", "CurrencyInCirculation", "BankDepositsAtCBI"]
_GAPS = [f"1404-{month:02d}" for month in range(7, 12)]


def test_published_stocks_and_provenance_without_network(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("The monetary base archive attempted to use the network")

    monkeypatch.setattr(requests.Session, "request", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    assert get_cbi_monetary_base is CBI.get_cbi_monetary_base
    result = get_cbi_monetary_base()
    assert result.columns.tolist() == _COLUMNS
    assert result.dtypes.astype(str).tolist() == ["string", "float64", "float64", "float64"]
    assert list(result.itertuples(index=False, name=None)) == [
        ("1404-01", 13639.1, 2191.3, 11447.8),
        ("1404-02", 14251.2, 2196.2, 12055.0),
        ("1404-03", 14444.4, 2327.8, 12116.6),
        ("1404-04", 15144.8, 2370.7, 12774.1),
        ("1404-05", 15566.5, 2469.4, 13097.1),
        ("1404-06", 16123.9, 2581.5, 13542.4),
        ("1404-12", 21959.3, 3587.5, 18371.8),
        ("1405-01", 23061.2, 3659.9, 19401.3),
        ("1405-02", 26214.1, 3970.7, 22243.4),
        ("1405-03", 27126.1, 4166.3, 22959.8),
        ("1405-04", 27891.7, 4258.7, 23633.0),
        ("1405-05", 29567.8, 4702.2, 24865.6),
        ("1405-06", 31813.7, 4992.8, 26820.9),
    ]
    attrs = result.attrs
    assert attrs["Calendar"] == "Jalali" and attrs["Frequency"] == "monthly"
    assert attrs["Currency"] == "IRR" and attrs["Unit"] == "TrillionRials"
    assert attrs["StockTiming"] == "PeriodEnd" and attrs["SourceMode"] == "HistoricalArchive"
    assert attrs["UpdateStatus"] == "NotChecked" and attrs["LastCheckedAt"] is None
    assert attrs["MissingPeriods"] == _GAPS and not attrs["CoverageComplete"]
    assert attrs["SourceCoverageStart"] == attrs["CoverageStart"] == "1404-01"
    assert attrs["SourceCoverageEnd"] == attrs["CoverageEnd"] == "1405-06"
    assert list(attrs["Provenance"]) == result["JalaliMonth"].tolist()
    vintages = attrs["Provenance"]["1404-12"]
    assert [vintage["ReportPeriod"] for vintage in vintages] == [f"1405-{month:02d}" for month in range(1, 7)]
    for vintage in vintages:
        assert vintage["BalanceSheetCells"] == "H23:H29"
        for document in ("Workbook", "StatisticalPDF"):
            assert re.fullmatch(r"[a-f0-9]{64}", vintage[document]["SHA256"])
            assert vintage[document]["SourceURL"].startswith("https://www.cbi.ir/page/")
    (mordad,) = attrs["Provenance"]["1405-05"]
    assert mordad["SummaryCells"] == "G18:G20"
    assert mordad["StatisticalPDF"]["SummaryPage"] == 1
    assert mordad["StatisticalPDF"]["BalanceSheetPage"] == 3
    assert attrs["SourceDiscrepancies"][0]["ReportPeriod"] == "1405-05"


def test_range_bounds_and_gaps():
    recent = get_cbi_monetary_base("1404-12")
    assert recent.attrs["RequestedStart"] == "1404-12" and recent.attrs["RequestedEnd"] is None
    assert len(recent) == 7 and recent.attrs["CoverageComplete"]
    assert recent.attrs["MissingPeriods"] == []
    assert get_cbi_monetary_base(end_period="1404-02")["JalaliMonth"].tolist() == ["1404-01", "1404-02"]

    missing = get_cbi_monetary_base("1404-07", "1404-11")
    assert missing.empty and missing.attrs["MissingPeriods"] == _GAPS
    assert missing.dtypes.astype(str).tolist() == ["string", "float64", "float64", "float64"]
    assert missing.attrs["CoverageStart"] is None and missing.attrs["CoverageEnd"] is None
    assert missing.attrs["SourceCoverageEnd"] == "1405-06" and missing.attrs["Provenance"] == {}

    future = get_cbi_monetary_base("1405-06", "1405-08")
    assert future["JalaliMonth"].tolist() == ["1405-06"]
    assert future.attrs["MissingPeriods"] == ["1405-07", "1405-08"]
    assert isinstance(future.index, pd.RangeIndex)


@pytest.mark.parametrize("start,end", [("1405-13", None), (None, "۱۴۰۵-۰۶"), ("1405-02", "1405-01")])
def test_invalid_bounds(start, end):
    with pytest.raises(ValueError):
        get_cbi_monetary_base(start, end)


@pytest.mark.parametrize("update_hash,message", [(False, "checksum"), (True, "accounting identity")])
def test_archive_validates_checksum_and_identity_before_filtering(tmp_path, monkeypatch, update_hash, message):
    original = _cbi_monetary_base_archive.files("fima").joinpath("data")
    archive = tmp_path / "data"
    archive.mkdir()
    filename = "cbi_monetary_base"
    raw = original.joinpath(filename + ".csv").read_bytes().replace(b"13639.1", b"13640.1")
    metadata = json.loads(original.joinpath(filename + ".json").read_bytes())
    if update_hash:
        metadata["SHA256"] = hashlib.sha256(raw).hexdigest()
    (archive / (filename + ".csv")).write_bytes(raw)
    (archive / (filename + ".json")).write_text(json.dumps(metadata), encoding="utf-8")
    monkeypatch.setattr(_cbi_monetary_base_archive, "files", lambda name: tmp_path)
    with pytest.raises(ValueError, match=message):
        get_cbi_monetary_base("1405-01")
