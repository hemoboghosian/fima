"""Deterministic checks for the verified CPI and PPI snapshots."""
import json

import pandas as pd
import pytest
import requests

import fima
from fima import CBI, _cbi_price_archive as archive


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("The bundled price indices must load offline")
    monkeypatch.setattr(requests.Session, "request", fail)


@pytest.mark.parametrize("kind, first, last, source_page, source_hash", [
    ("cpi", 83.3, [875.5, 4.6, 85.8, 81.4, 74.5], "37334",
     "68cbb2fa86997ca5553c7d775260235c826595542d0e9e4f35ea018e2e3c7916"),
    ("ppi", 82.1, [911.8, 8.8, 134.9, 117.1, 104.8], "37335",
     "b8d23bd9f7cdd67c0d32914d09a56c593b7602a8c44027bc6b56c9167a1583de"),
])
def test_price_archive_observations_and_provenance(kind, first, last, source_page, source_hash, monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    function = getattr(CBI, f"get_cbi_{kind}")
    assert function is getattr(fima, f"get_cbi_{kind}")
    result = function()
    expected = [f"{1400 + i // 12}-{i % 12 + 1:02d}" for i in range(68)]
    assert result.JalaliMonth.tolist() == expected
    assert result.columns.tolist() == ["JalaliMonth", "IndexLevel", "MonthOverMonthPct", "YearOverYearPct",
                                      "YearToDateAveragePct", "Trailing12MonthAveragePct"]
    assert result.dtypes.astype(str).tolist() == ["string", *(["float64"] * 5)]
    assert result.IndexLevel.iat[0] == first
    assert result.iloc[-1, 1:].tolist() == last
    assert result.iloc[:, 2:].isna().sum().tolist() == [1, 12, 12, 23]
    assert result.iloc[0, 2:].isna().all()
    assert result.attrs["MissingPeriods"] == [] and result.attrs["CoverageComplete"]
    assert result.attrs["CoverageStart"] == result.attrs["SourceCoverageStart"] == "1400-01"
    assert result.attrs["CoverageEnd"] == result.attrs["ArchiveCoverageEnd"] == "1405-08"
    assert result.attrs["BaseYear"] == 1400 and result.attrs["BaseValue"] == 100
    assert result.attrs["RateUnit"] == "Percent" and result.attrs["Unit"] == "IndexPoints"
    assert result.attrs["SourceMode"] == "HistoricalArchive" and result.attrs["UpdateStatus"] == "NotChecked"
    assert result.attrs["LastCheckedAt"] is None
    assert result.attrs["Methodology"]["MissingRateMarker"] == "*"
    provenance = result.attrs["Provenance"]
    assert list(provenance) == expected
    assert provenance["1400-01"]["Page"] == 6 and provenance["1400-01"]["Row"] == 1
    assert provenance["1403-01"]["Page"] == 7 and provenance["1403-01"]["Row"] == 1
    assert provenance["1405-08"]["Page"] == 7 and provenance["1405-08"]["Row"] == 32
    assert provenance["1405-08"]["ReportPeriod"] == "1405-08"
    assert provenance["1405-08"]["SourceURL"] == f"https://www.cbi.ir/page/{source_page}.aspx"
    assert provenance["1405-08"]["SHA256"] == source_hash
    assert not list(tmp_path.iterdir())


def test_price_archive_filter_and_typed_empty():
    result = CBI.get_cbi_cpi("1405-07", "1405-09")
    assert result.JalaliMonth.tolist() == ["1405-07", "1405-08"]
    assert list(result.attrs["Provenance"]) == result.JalaliMonth.tolist()
    assert result.attrs["MissingPeriods"] == ["1405-09"] and not result.attrs["CoverageComplete"]
    assert result.attrs["CoverageStart"] == "1405-07" and result.attrs["CoverageEnd"] == "1405-08"
    assert CBI.get_cbi_cpi(start_period="1405-08").JalaliMonth.tolist() == ["1405-08"]
    assert CBI.get_cbi_cpi(end_period="1400-01").JalaliMonth.tolist() == ["1400-01"]
    empty = CBI.get_cbi_cpi("1405-09", "1405-09")
    pd.testing.assert_frame_equal(empty, result.iloc[0:0].reset_index(drop=True))
    assert empty.attrs["CoverageStart"] is empty.attrs["CoverageEnd"] is None
    assert empty.attrs["MissingPeriods"] == ["1405-09"] and empty.attrs["Provenance"] == {}


@pytest.mark.parametrize("start,end", [("1405-8", None), (None, "1405-13"), ("1405-08", "1405-07")])
def test_invalid_price_periods_fail_before_archive_access(start, end, monkeypatch):
    monkeypatch.setattr(archive, "files", lambda _: pytest.fail("Unexpected archive access"))
    with pytest.raises(ValueError):
        CBI.get_cbi_ppi(start, end)


@pytest.mark.parametrize("filename", ["cbi_cpi.csv", "cbi_cpi.json"])
def test_missing_price_archive_file(tmp_path, monkeypatch, filename):
    data = tmp_path / "data"
    data.mkdir()
    source = archive.files("fima").joinpath("data")
    other, = {"cbi_cpi.csv", "cbi_cpi.json"} - {filename}
    (data / other).write_bytes(source.joinpath(other).read_bytes())
    monkeypatch.setattr(archive, "files", lambda _: tmp_path)
    with pytest.raises(RuntimeError, match="bundled CBI CPI archive is missing"):
        CBI.get_cbi_cpi()


def test_price_archive_rejects_bad_hash_and_provenance(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    source = archive.files("fima").joinpath("data")
    raw = source.joinpath("cbi_ppi.csv").read_bytes()
    csv_path = data / "cbi_ppi.csv"
    json_path = data / "cbi_ppi.json"
    meta = json.loads(source.joinpath("cbi_ppi.json").read_bytes())
    json_path.write_text(json.dumps(meta), encoding="utf-8")
    csv_path.write_bytes(raw + b"\n")
    monkeypatch.setattr(archive, "files", lambda _: tmp_path)
    with pytest.raises(ValueError, match="archive checksum"):
        CBI.get_cbi_ppi()
    csv_path.write_bytes(raw)
    del meta["Observations"]["1400-01"]
    json_path.write_text(json.dumps(meta), encoding="utf-8")
    with pytest.raises(ValueError, match="provenance periods disagree"):
        CBI.get_cbi_ppi("1405-08", "1405-08")
