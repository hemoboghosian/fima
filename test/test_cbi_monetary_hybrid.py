"""Deterministic tests of the CBI hybrid path, with no live network or CBI data."""
import csv
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest
import requests

from fima import CBI
from fima import _cbi_monetary_hybrid as hybrid


def _html(content):
    return f'<div id="PrintArea"><div class="Content"><ul class="simplelist">{content}</ul></div></div>'


def _response(url, body, status=200, **headers):
    response = requests.Response()
    response.url, response.status_code = url, status
    response._content = body.encode("utf-8") if isinstance(body, str) else body
    response._content_consumed = True
    response.headers.update(headers)
    return response


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    header = ["JalaliMonth", "Liquidity", "Money", "QuasiMoney"]
    period = "1404-09"
    path = tmp_path / "cbi_monetary.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows([header, [period, "100.0", "40.0", "60.0"]])
    meta = dict(SHA256=hashlib.sha256(path.read_bytes()).hexdigest(), Unit="TrillionRials",
                RedistributionPermission=None, Observations={period: {"Synthetic": True}})
    (tmp_path / "cbi_monetary.json").write_text(json.dumps(meta), encoding="utf-8")
    monkeypatch.setenv("FIMA_CBI_MONETARY_ARCHIVE", str(tmp_path))
    return tmp_path


@pytest.fixture
def transport(monkeypatch):
    clock = SimpleNamespace(now=10000.0)
    def sleep(seconds):
        clock.now += seconds
    monkeypatch.setattr(hybrid, "time", SimpleNamespace(time=lambda: clock.now, monotonic=lambda: clock.now,
                                                        sleep=sleep))
    monkeypatch.setattr(hybrid, "_completed", None)
    monkeypatch.setattr(hybrid, "jdatetime",
                        SimpleNamespace(date=SimpleNamespace(today=lambda: SimpleNamespace(year=1405, month=9))))
    monkeypatch.setattr(hybrid, "_SEED", {**hybrid._SEED, 1404: "https://cbi.ir/simplelist/1.aspx"})
    root = "https://cbi.ir"
    urls = [root + "/simplelist/1.aspx", root + "/simplelist/2.aspx",
            root + "/page/3.aspx", root + "/reports/140410.xls"]
    raw = (Path(__file__).parent / "fixtures/cbi_monetary/monthly.xls").read_bytes()
    months = _html('<a href="https://cbi.ir/simplelist/2.aspx">&#1583;&#1740;</a>')
    responses = dict(zip(urls, [
        _response(urls[0], months),
        _response(urls[1], _html('<a href="/page/3.aspx">Excel</a>')),
        _response(urls[2], _html('<a href="/reports/140410.xls">Workbook</a>')),
        _response(urls[3], raw, **{"Content-Type": "application/vnd.ms-excel"}),
    ], strict=True))
    calls = []

    class Session:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def get(self, url, **kwargs):
            assert kwargs == dict(timeout=(5, 12), stream=True, allow_redirects=False)
            calls.append((url, clock.now))
            return responses[url]

    monkeypatch.setattr(hybrid.requests, "Session", Session)
    return SimpleNamespace(now=clock, urls=urls, responses=responses, calls=calls, raw=raw, year_html=months)


def test_public_call_refresh_and_cache_after_validated_workbook(bundle, transport):
    first = CBI.get_cbi_monetary_aggregates(end_period="1404-10")
    assert list(first.JalaliMonth) == ["1404-09", "1404-10"]
    assert first.attrs["UpdateStatus"] == "Updated"
    assert first.attrs["ArchiveCoverageEnd"] == "1404-09"
    assert first.attrs["CoverageEnd"] == "1404-10"
    assert len(transport.calls) == 4
    assert [t for _, t in transport.calls] == [10000, 10021, 10042, 10063]
    source, = first.attrs["Provenance"]["1404-10"]["Workbooks"]
    assert source["SourceURL"] == transport.urls[3]
    assert (bundle / "cache" / (source["SHA256"] + ".xls")).read_bytes() == transport.raw
    pd.testing.assert_frame_equal(first, CBI.get_cbi_monetary_aggregates(end_period="1404-10"))
    assert len(transport.calls) == 4

    transport.now.now += 86401
    transport.responses[transport.urls[0]] = _response(transport.urls[0], "<title>Request Rejected</title>")
    with pytest.warns(RuntimeWarning, match=r"through 1404-10.*denied"):
        last = CBI.get_cbi_monetary_aggregates(end_period="1404-10")
    assert last.attrs["UpdateStatus"] == "Fallback"
    assert last.attrs["CoverageEnd"] == "1404-10"
    assert len(transport.calls) == 5


def test_rejection_200_blocks_sibling_and_repeat_requests(bundle, transport):
    transport.responses[transport.urls[1]] = _response(transport.urls[1], "<title>Request Rejected</title>")
    for _ in range(2):
        with pytest.warns(RuntimeWarning, match=r"through 1404-09.*denied"):
            result = CBI.get_cbi_monetary_aggregates("1404-10", "1404-10")
        assert result.empty
        assert result.attrs["MissingPeriods"] == ["1404-10"]
        assert result.attrs["SourceCoverageEnd"] == "1404-09"
        assert result.attrs["CoverageEnd"] is None
        assert result.attrs["UpdateStatus"] == "Fallback"
    assert len(transport.calls) == 2


def test_retry_after_survives_later_call_and_different_filter(bundle, transport):
    transport.responses[transport.urls[0]] = _response(transport.urls[0], "", 429, **{"Retry-After": "172800"})
    for end in ("1404-10", "1404-11"):
        with pytest.warns(RuntimeWarning, match="HTTP 429"):
            CBI.get_cbi_monetary_aggregates(end_period=end)
        transport.now.now += 86401
    assert len(transport.calls) == 1


def test_redirect_allowlist_checks_before_opening(bundle, transport):
    transport.responses[transport.urls[0]] = _response(transport.urls[0], "", 302, Location="http://cbi.ir/x")
    with pytest.warns(RuntimeWarning, match="redirected outside"):
        CBI.get_cbi_monetary_aggregates(end_period="1404-10")
    assert len(transport.calls) == 1


def test_same_host_redirect_is_also_spaced(bundle, transport):
    hop = "https://www.cbi.ir/simplelist/10.aspx"
    transport.responses[transport.urls[0]] = _response(transport.urls[0], "", 302, Location=hop)
    transport.responses[hop] = _response(hop, transport.year_html)
    result = CBI.get_cbi_monetary_aggregates(end_period="1404-10")
    assert result.attrs["UpdateStatus"] == "Updated"
    assert transport.calls[1] == (hop, transport.calls[0][1] + 21)


def test_mismatched_catalog_period_never_enters_cache(bundle, transport):
    wrong = _html('<a href="/simplelist/2.aspx">&#1576;&#1607;&#1605;&#1606;</a>')
    transport.responses[transport.urls[0]] = _response(transport.urls[0], wrong)
    with pytest.warns(RuntimeWarning, match=r"1404-10.*does not match catalog month 1404-11"):
        result = CBI.get_cbi_monetary_aggregates(end_period="1404-11")
    assert result.attrs["SourceCoverageEnd"] == "1404-09"
    assert not list((bundle / "cache").glob("*.xls"))


def test_older_vintage_remains_selected_and_conflict_is_retained():
    initial = {"Liquidity": Decimal("100.0"), "Money": Decimal("40.0"), "QuasiMoney": Decimal("60.0")}
    revised = {"Liquidity": Decimal("101.0"), "Money": Decimal("40.0"), "QuasiMoney": Decimal("61.0")}
    period = "1404-04"
    source = {"ReportPeriod": "1405-04"}
    evidence, revisions = {}, []
    data = {period: initial}
    hybrid._merge(data, evidence, revisions, [(period, revised, source)])
    assert data == {period: initial} and evidence == {}
    assert revisions == [{"JalaliMonth": period, "Differences": {
        "Liquidity": ("100.0", "101.0"), "QuasiMoney": ("60.0", "61.0")}, "Source": source}]


def test_private_archive_permission_not_implicitly_package_permission(bundle, monkeypatch):
    monkeypatch.delenv("FIMA_CBI_MONETARY_ARCHIVE")
    monkeypatch.setattr(hybrid, "files", lambda _: bundle.parent)
    location = bundle.parent / "data"
    location.mkdir()
    for name in ("cbi_monetary.csv", "cbi_monetary.json"):
        (location / name).write_bytes((bundle / name).read_bytes())
    with pytest.raises(ValueError, match="permission"):
        CBI.get_cbi_monetary_aggregates()


def test_archive_checksum_checked_before_network(bundle, transport):
    with (bundle / "cbi_monetary.csv").open("ab") as f:
        f.write(b"\n")
    with pytest.raises(ValueError, match="archive hash"):
        CBI.get_cbi_monetary_aggregates()
    assert transport.calls == []


def test_explicit_historical_end_does_not_refresh(bundle, transport):
    result = CBI.get_cbi_monetary_aggregates(end_period="1404-08")
    assert result.empty and result.attrs["UpdateStatus"] == "NotChecked"
    assert transport.calls == []
