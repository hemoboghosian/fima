"""Deterministic checks for the approved offline CBI snapshot."""
import json

import pandas as pd
import pytest
import requests

from fima import CBI, _cbi_monetary_archive as archive


@pytest.fixture(autouse=True)
def no_http(monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("The CBI historical API must not access the network")
    monkeypatch.setattr(requests.Session, "request", fail)


def test_archive_coverage_and_original_provenance(monkeypatch, tmp_path):
    monkeypatch.delenv("FIMA_CBI_MONETARY_ARCHIVE", raising=False)
    monkeypatch.chdir(tmp_path)
    df = CBI.get_cbi_monetary_aggregates()
    assert df.columns.tolist() == ["JalaliMonth", "Liquidity", "Money", "QuasiMoney"]
    assert df.dtypes.astype(str).tolist() == ["string", "float64", "float64", "float64"]
    assert len(df) == 82
    assert df["JalaliMonth"].is_monotonic_increasing and df["JalaliMonth"].is_unique
    assert df.attrs["SourceCoverageStart"] == "1375-12"
    assert df.attrs["ArchiveCoverageEnd"] == df.attrs["SourceCoverageEnd"] == "1405-06"
    assert df.attrs["Unit"] == "TrillionRials" and df.attrs["StockTiming"] == "PeriodEnd"
    assert df.attrs["SourceMode"] == "HistoricalArchive"
    assert df.attrs["UpdateStatus"] == "NotChecked" and df.attrs["LastCheckedAt"] is None
    periods = df.set_index("JalaliMonth")
    assert set(f"{y}-12" for y in range(1375, 1405)) <= set(periods.index)
    assert set(f"1404-{m:02d}" for m in range(1, 13)) <= set(periods.index)
    assert periods.loc["1375-12", "Liquidity"] == pytest.approx(116.5526)
    assert periods.loc["1403-01"].tolist() == pytest.approx([79682.9, 19281.1, 60401.8])
    assert periods.loc["1403-02"].tolist() == pytest.approx([81296.7, 19542.1, 61754.6])
    assert periods.loc["1403-04"].tolist() == pytest.approx([85491.5, 20999.2, 64492.3])
    assert periods.loc["1405-01"].tolist() == pytest.approx([160510.3, 40342.2, 120168.1])
    assert periods.loc["1405-02"].tolist() == pytest.approx([167038.9, 43086.8, 123952.1])
    assert periods.loc["1405-03"].tolist() == pytest.approx([172977.9, 45128.0, 127849.9])
    assert periods.loc["1405-04"].tolist() == pytest.approx([180061.9, 48077.3, 131984.6])
    assert periods.loc["1405-05"].tolist() == pytest.approx([185564.8, 48911.1, 136653.7])
    assert periods.loc["1405-06"].tolist() == pytest.approx([188033.7, 50368.4, 137665.3])

    proof = df.attrs["Provenance"]
    assert len(proof) == 82
    for month in ("01", "02", "04"):
        comparison = proof[f"1403-{month}"]["Historical"]["Vintages"]
        assert [vintage["ReportPeriod"] for vintage in comparison] == [f"1405-{month}"] * 2
        assert [vintage["Original"] for vintage in comparison] == [f"1405{month}.xls", f"1405{month}.pdf"]
        assert comparison[0]["Values"] == comparison[1]["Values"]
    for month in ("1405-05", "1405-06"):
        assert proof[month]["Historical"]["Workbook"]["ReviewedAuthority"]
        assert proof[month]["Historical"]["Workbook"]["ProviderHeadlineConflict"]["Summary"]
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("period, table, note, difference", [
    ("1405-03", "172977.9", "172971.9", "6.0"),
    ("1405-04", "180061.9", "180048.4", "13.5"),
])
def test_archive_preserves_disputed_cbi_note(period, table, note, difference):
    result = CBI.get_cbi_monetary_aggregates(period, period)
    workbook = result.attrs["Provenance"][period]["Historical"]["Workbook"]
    authority = workbook["ReviewedAuthority"]
    conflict = workbook["ProviderHeadlineConflict"]
    assert result.Liquidity.iat[0] == float(table)
    assert authority["Table"]["Stocks"]["Liquidity"] == conflict["TableLiquidity"] == table
    assert authority["Note"]["Liquidity"] == conflict["NoteLiquidity"] == note
    assert conflict["TableMinusNote"] == difference
    assert conflict["Status"] == "TableStocksVerifiedNoteDiscrepancyUnresolved"


def test_archive_filter_includes_boundaries_and_reports_gaps():
    result = CBI.get_cbi_monetary_aggregates("1404-12", "1405-07")
    assert result.JalaliMonth.tolist() == ["1404-12", *(f"1405-{m:02d}" for m in range(1, 7))]
    assert result.attrs["MissingPeriods"] == ["1405-07"]
    assert result.attrs["CoverageStart"] == "1404-12" and result.attrs["CoverageEnd"] == "1405-06"
    assert not result.attrs["CoverageComplete"]
    assert set(result.attrs["Provenance"]) == set(result.JalaliMonth)
    empty = CBI.get_cbi_monetary_aggregates("1405-07", "1405-07")
    pd.testing.assert_frame_equal(empty, result.iloc[0:0].reset_index(drop=True))
    assert empty.attrs["CoverageStart"] is empty.attrs["CoverageEnd"] is None


def test_missing_archive_is_actionable(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "files", lambda _: tmp_path)
    with pytest.raises(RuntimeError, match="Supply source_dir"):
        CBI.get_cbi_monetary_aggregates()


def test_archive_checksum_checked_before_use(tmp_path, monkeypatch):
    root = tmp_path / "data"
    root.mkdir()
    original = archive.files("fima").joinpath("data")
    (root / "cbi_monetary.csv").write_bytes(original.joinpath("cbi_monetary.csv").read_bytes() + b"\n")
    meta = json.loads(original.joinpath("cbi_monetary.json").read_text(encoding="utf-8"))
    (root / "cbi_monetary.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setattr(archive, "files", lambda _: tmp_path)
    with pytest.raises(ValueError, match="archive hash"):
        CBI.get_cbi_monetary_aggregates()
