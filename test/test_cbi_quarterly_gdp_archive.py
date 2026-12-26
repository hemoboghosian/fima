import hashlib
import json
import socket

import pandas as pd
import pytest
import requests

from fima import CBI, _cbi_quarterly_gdp_archive, get_cbi_quarterly_gdp


_COLUMNS = [
    "JalaliQuarter", "NominalGDP", "RealGDP", "NominalGDPExcludingOil", "RealGDPExcludingOil",
    "NominalAgriculture", "RealAgriculture", "NominalOilAndGas", "RealOilAndGas",
    "NominalIndustryAndMining", "RealIndustryAndMining", "NominalServices", "RealServices",
]


def test_published_quarterly_levels_without_network(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("The quarterly GDP archive attempted to use the network")

    monkeypatch.setattr(requests.Session, "request", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    assert get_cbi_quarterly_gdp is CBI.get_cbi_quarterly_gdp
    result = get_cbi_quarterly_gdp()
    assert result.columns.tolist() == _COLUMNS
    assert result.dtypes.astype(str).tolist() == ["string", *["int64"] * 12]
    assert isinstance(result.index, pd.RangeIndex)
    assert result["JalaliQuarter"].tolist() == [
        f"{year}-Q{quarter}" for year in range(1395, 1405) for quarter in range(1, 5)
    ]
    assert list(result.iloc[[0, 20, -1]].itertuples(index=False, name=None)) == [
        ("1395-Q1", 3369616, 15690568, 2891046, 13865257, 295993, 1665819, 478571, 1825311,
         759953, 4792544, 1835100, 7406894),
        ("1400-Q1", 14209876, 16916954, 13585693, 15658602, 1383245, 1613573, 624182, 1258352,
         5158457, 5817934, 7043992, 8227094),
        ("1404-Q4", 87714547, 17745690, 77600702, 16245920, 1221878, 179196, 10113845, 1499770,
         29700968, 6650964, 46677856, 9415760),
    ]
    attrs = result.attrs
    assert attrs["Frequency"] == "quarterly" and attrs["Calendar"] == "Jalali"
    assert attrs["Currency"] == "IRR" and attrs["Unit"] == "BillionRials"
    assert attrs["Measure"] == "QuarterlyFlow" and attrs["AccountsApproach"] == "Production"
    assert attrs["ValuationBasis"] == "BasicPrices" and attrs["RealBaseYear"] == 1400
    assert attrs["PriceBasis"] == {"Nominal": "CurrentPrices", "Real": "ConstantPrices"}
    assert attrs["SeasonallyAdjusted"] is False
    assert attrs["CoverageComplete"] and attrs["MissingPeriods"] == []
    assert attrs["SourceCoverageStart"] == attrs["CoverageStart"] == "1395-Q1"
    assert attrs["SourceCoverageEnd"] == attrs["CoverageEnd"] == "1404-Q4"
    assert attrs["SourceMode"] == "HistoricalArchive" and attrs["UpdateStatus"] == "NotChecked"
    assert list(attrs["Provenance"]) == result["JalaliQuarter"].tolist()
    assert attrs["Provenance"]["1395-Q1"] == {"WorkbookRow": 5, "HistoricalPDFQuarter": 1}
    assert attrs["Provenance"]["1404-Q4"] == {
        "WorkbookRow": 44, "HistoricalPDFQuarter": 40, "Preliminary1404PDFQuarter": 4,
    }
    assert attrs["Sources"]["HistoricalPDF"]["RealPage"] == 75
    assert attrs["Sources"]["Preliminary1404PDF"]["RealPage"] == 11
    assert attrs["SourceDiscrepancies"] == []


def test_inclusive_bounds_and_missing_quarters():
    selected = get_cbi_quarterly_gdp("1403-Q4", "1404-Q2")
    assert selected["JalaliQuarter"].tolist() == ["1403-Q4", "1404-Q1", "1404-Q2"]
    assert selected.attrs["CoverageComplete"]
    assert list(selected.attrs["Provenance"]) == selected["JalaliQuarter"].tolist()
    assert len(get_cbi_quarterly_gdp("1404-Q4")) == 1
    assert len(get_cbi_quarterly_gdp(end_period="1395-Q1")) == 1

    requested = get_cbi_quarterly_gdp("1404-Q4", "1405-Q2")
    assert requested["JalaliQuarter"].tolist() == ["1404-Q4"]
    assert requested.attrs["MissingPeriods"] == ["1405-Q1", "1405-Q2"]
    assert not requested.attrs["CoverageComplete"]

    empty = get_cbi_quarterly_gdp("1405-Q1", "1405-Q2")
    assert empty.empty and empty.dtypes.equals(selected.dtypes)
    assert empty.attrs["CoverageStart"] is None and empty.attrs["CoverageEnd"] is None
    assert empty.attrs["Provenance"] == {} and empty.attrs["SourceCoverageEnd"] == "1404-Q4"


@pytest.mark.parametrize("start,end", [
    ("1404-Q5", None), (None, "1404-12"), ("۱۴۰۴-Q4", None), ("1404-q4", None), ("1404-Q4", "1404-Q1"),
])
def test_invalid_bounds(start, end):
    with pytest.raises(ValueError):
        get_cbi_quarterly_gdp(start, end)


@pytest.mark.parametrize("published,update_hash,message", [
    (b"3369616", False, "checksum"),
    (b"3369616", True, "sector value added"),
    (b"2891046", True, "GDP excluding oil"),
])
def test_archive_validates_checksum_and_both_identities_before_filtering(
    tmp_path, monkeypatch, published, update_hash, message,
):
    original = _cbi_quarterly_gdp_archive.files("fima").joinpath("data")
    archive = tmp_path / "data"
    archive.mkdir()
    filename = "cbi_quarterly_gdp"
    bad = str(int(published) + 10).encode("ascii")
    raw = original.joinpath(filename + ".csv").read_bytes().replace(published, bad, 1)
    metadata = json.loads(original.joinpath(filename + ".json").read_bytes())
    if update_hash:
        metadata["SHA256"] = hashlib.sha256(raw).hexdigest()
    (archive / (filename + ".csv")).write_bytes(raw)
    (archive / (filename + ".json")).write_text(json.dumps(metadata), encoding="utf-8")
    monkeypatch.setattr(_cbi_quarterly_gdp_archive, "files", lambda name: tmp_path)
    with pytest.raises(ValueError, match=message):
        get_cbi_quarterly_gdp("1404-Q1")
