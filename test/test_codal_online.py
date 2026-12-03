"""Contracts for CODAL's public search and HTML retrieval, without network access."""

from contextlib import contextmanager
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
from pandas.testing import assert_frame_equal

from fima import (
    fetch_codal_report, get_codal_data, get_codal_tables,
    list_codal_report_types, retrieve_codal_batch, search_codal_filings,
)
from fima import codal
from fima.codal import CodalRequestError
from test.test_codal_financial_statements import _payload as statement_payload
from test.test_codal_monthly_activity import CURRENT, payload as monthly_payload


def _category(code, name, *types):
    return {"Code": code, "Name": name, "PublisherTypes": [
        {"Code": 1, "Name": "ناشران", "LetterTypes": [
            {"Id": identifier, "Name": label} for identifier, label in types
        ]}
    ]}


@pytest.fixture
def provider(monkeypatch, tmp_path):
    routes = {}
    calls = []
    categories = [
        _category(1, "اطلاعات و صورت مالی سالانه", (6, "اطلاعات و صورتهای مالی میاندوره ای")),
        _category(2, "افشااطلاعات با اهمیت و شفاف سازی", (11, "افشای اطلاعات با اهمیت")),
        _category(3, "گزارش عملکرد ماهانه", (8, "صورت وضعیت پورتفوی"), (58, "گزارش فعالیت ماهانه")),
        _category(6, "آگهی دعوت به مجامع و تصمیمات",
                  (16, "آگهی دعوت به مجمع عمومی عادی سالیانه"), (18, "آگهی دعوت به مجمع عمومی فوق العاده"),
                  (20, "تصمیمات مجمع عمومی عادی سالیانه"), (22, "تصمیمات مجمع عمومی فوق‌العاده")),
    ]

    def get(session, url, *, params, timeout, allow_redirects, headers):
        assert timeout == (10, 25)
        assert not allow_redirects
        assert headers["User-Agent"] == "fima"
        calls.append((url, params))
        path = urlsplit(url).path
        key = path
        if path == "/api/search/v2/q":
            key = (params["Category"], params["LetterType"], params["PageNumber"])
        elif path.startswith("/Reports/"):
            query = parse_qs(urlsplit(url).query)
            key = (query["LetterSerial"][0], query.get("sheetId", [None])[0])
            if (path, *key) in routes:
                key = (path, *key)
        item = routes[key]
        if isinstance(item, Exception):
            raise item
        response = requests.Response()
        response.url = url
        response.status_code = 200
        response.headers["Content-Type"] = "application/json"
        if isinstance(item, tuple):
            response.status_code, extra_headers, item = item
            response.headers.update(extra_headers)
        if isinstance(item, bytes):
            response._content = item
            response.headers["Content-Type"] = "text/html; charset=utf-8"
        else:
            response._content = json.dumps(item).encode()
        return response

    monkeypatch.setattr(requests.Session, "get", get)
    monkeypatch.setattr(codal, "_taxonomy_cache", None)
    monkeypatch.setattr(codal, "_taxonomy_path", lambda: tmp_path / "taxonomy.json")
    monkeypatch.setattr(codal, "_rate_limit", None)
    routes["/api/search/v1/categories"] = categories
    return routes, calls


@pytest.fixture
def taxonomy_clock(monkeypatch):
    clock = [1000]
    monkeypatch.setattr(codal, "time", lambda: clock[0])
    monkeypatch.setattr(codal, "monotonic", lambda: clock[0] - 900)
    return clock


def _letter(tracing, serial, *, date=CURRENT, corrected=False, months=1, title=None,
            symbol="نمونه", type_id=58, published=None):
    if title is None:
        name = ("گزارش فعالیت ماهانه" if type_id == 58
                else "اطلاعات و صورت‌های مالی میاندوره‌ای")
        title = f"{name} دوره {months} ماهه منتهی به  {date}"
        if type_id == 6:
            title += " (حسابرسی نشده)"
        if corrected:
            title += "(اصلاحیه)"
    return {
        "TracingNo": tracing, "Title": title, "HasHtml": True, "Symbol": symbol,
        "CompanyName": "نمونه", "LetterCode": "ن-۳۰" if type_id == 58 else "ن-۱۰",
        "PublishDateTime": published or ("۱۴۰۴/۰۸/۰۹ ۱۲:۳۰:۰۰" if corrected else "۱۴۰۴/۰۸/۰۵ ۱۲:۳۰:۰۰"),
        "Url": f"/Reports/Decision.aspx?LetterSerial={serial}&let={type_id}",
    }


def _results(*letters, total=None, pages=1):
    return {"Letters": list(letters), "Total": len(letters) if total is None else total,
            "Page": pages, "IsAttacker": False}


def _html(payload, serial, *, extra="", symbol="نمونه"):
    return (
        f'<html><span id="ctl00_txbSymbol">{symbol}</span>'
        '<span id="ctl00_txbCompanyName">شرکت نمونه</span>'
        f'<span id="ctl00_lblPeriodEndToDate">{payload["periodEndToDate"]}</span>'
        f'<span id="ctl00_lblYearEndToDate">{payload["yearEndToDate"]}</span>'
        f'<span id="ctl00_lblIsAudited">({"حسابرسی شده" if payload.get("isAudited") else "حسابرسی نشده"})</span>'
        f'<span id="ctl00_pPriceNote">کلیه مبالغ درج شده به میلیون ریال می باشد</span>'
        f'<input id="ctl00_cphBody_ucDynamicFinancialStatement_hdfLetterRef" value="{serial}">'
        f'{extra}<script>\nvar datasource = {json.dumps(payload)};\n</script></html>'
    ).encode()


def _revision(which, serial, trace):
    return (
        f'<a id="ctl00_cphBody_ucNavigateToNextPrevLetter_hl{which}Version" '
        f'href="MonthlyActivity.aspx?LetterSerial={serial}">اطلاعیه شماره ( {trace} )</a>'
    )


@pytest.mark.parametrize("name", [
    "گزارش  عملكرد ماهانه", "گزارش فعاليت‌ ماهانه", "گزارش ماهانه",
])
def test_aliases_use_category_and_type_not_letter_code(provider, name):
    routes, calls = provider
    routes[3, 58, 1] = _results(_letter(12, "a"))
    data = search_codal_filings(" نمونه ", name, "مهر ١٤٠٤")
    assert data.iloc[0][["CategoryId", "LetterTypeId", "LetterCode", "ReportingPeriodEnd"]].tolist() == [
        3, 58, "ن-۳۰", CURRENT,
    ]
    assert calls[-1][1] == {"Category": 3, "LetterType": 58, "Symbol": "نمونه", "PageNumber": 1}
    assert list_codal_report_types().query("LetterTypeId == 58").iloc[0].CategoryName == "گزارش عملکرد ماهانه"


def test_unknown_and_conflicting_taxonomy(provider, monkeypatch):
    routes, calls = provider
    clock = [1000]
    monkeypatch.setattr(codal, "time", lambda: clock[0])
    monkeypatch.setattr(codal, "monotonic", lambda: clock[0])
    with pytest.raises(ValueError, match="صورت‌های مالی"):
        search_codal_filings("نمونه", "گزارش خیالی")
    assert len(calls) == 1
    routes["/api/search/v1/categories"].append(_category(9, "مقوله دیگر", (58, "گزارش فعالیت ماهانه")))
    clock[0] += codal._TAXONOMY_TTL
    with pytest.raises(CodalRequestError, match="conflicting categories"):
        search_codal_filings("نمونه", "گزارش ماهانه")


def test_taxonomy_cache_refreshes_conservatively(provider, monkeypatch):
    routes, calls = provider
    monkeypatch.setattr(codal, "monotonic", lambda: 1)
    monkeypatch.setattr(codal, "time", lambda: 1000)
    first = list_codal_report_types()
    assert len(calls) == 1
    first.loc[0, "CategoryName"] = "changed"
    again = list_codal_report_types()
    assert len(calls) == 1
    assert again.iloc[0].CategoryName != "changed"
    monkeypatch.setattr(codal, "monotonic", lambda: 602)
    monkeypatch.setattr(codal, "time", lambda: 1601)
    routes["/api/search/v1/categories"] = (429, {}, {})
    with pytest.raises(CodalRequestError, match="rate-limited"):
        list_codal_report_types()
    assert len(calls) == 2


@pytest.mark.parametrize("cache", ["memory", "snapshot"])
@pytest.mark.parametrize("expires_at", [1600, 1601])
def test_taxonomy_expires_from_fetch_with_slow_validation(
    provider, monkeypatch, taxonomy_clock, cache, expires_at,
):
    routes, calls = provider
    validate = codal._taxonomy

    def slow_validation(payload):
        taxonomy_clock[0] += 5
        return validate(payload)

    monkeypatch.setattr(codal, "_taxonomy", slow_validation)
    first = list_codal_report_types()
    assert taxonomy_clock[0] == 1005
    assert calls == [(codal._TAXONOMY, None)]
    monkeypatch.setattr(codal, "_taxonomy", validate)

    taxonomy_clock[0] = 1599
    assert_frame_equal(list_codal_report_types(), first)
    assert len(calls) == 1

    if cache == "snapshot":
        # Simulate a separate interpreter with no cached records and its own monotonic origin.
        monkeypatch.setattr(codal, "_taxonomy_cache", None)
        monkeypatch.setattr(codal, "monotonic", lambda: taxonomy_clock[0] + 2000)
    routes["/api/search/v1/categories"].append(_category(9, "مقوله جدید", (101, "گزارش جدید")))
    taxonomy_clock[0] = expires_at
    assert 101 in list_codal_report_types().LetterTypeId.tolist()
    assert calls == [(codal._TAXONOMY, None)] * 2


def test_slow_snapshot_serialization_does_not_extend_expiry(provider, monkeypatch, taxonomy_clock):
    _, calls = provider
    dump = json.dump

    def slow_dump(snapshot, file):
        taxonomy_clock[0] += 5
        return dump(snapshot, file)

    monkeypatch.setattr(codal.json, "dump", slow_dump)
    first = list_codal_report_types()
    assert taxonomy_clock[0] == 1005
    monkeypatch.setattr(codal, "_taxonomy_cache", None)

    taxonomy_clock[0] = 1599
    assert_frame_equal(list_codal_report_types(), first)
    assert calls == [(codal._TAXONOMY, None)]
    taxonomy_clock[0] = 1600
    assert_frame_equal(list_codal_report_types(), first)
    assert calls == [(codal._TAXONOMY, None)] * 2


@pytest.mark.parametrize("delay_during", ["clock sampling", "validation"])
def test_snapshot_expiring_during_load_requires_refresh(
    provider, monkeypatch, taxonomy_clock, delay_during,
):
    _, calls = provider
    list_codal_report_types()
    monkeypatch.setattr(codal, "_taxonomy_cache", None)

    if delay_during == "clock sampling":
        def delayed_wall_clock():
            now = taxonomy_clock[0]
            taxonomy_clock[0] += 1
            return now

        monkeypatch.setattr(codal, "time", delayed_wall_clock)
    else:
        validate = codal._taxonomy

        def slow_validation(payload):
            taxonomy_clock[0] += 1
            return validate(payload)

        monkeypatch.setattr(codal, "_taxonomy", slow_validation)

    taxonomy_clock[0] = 1599
    list_codal_report_types()
    assert calls == [(codal._TAXONOMY, None)] * 2


def test_snapshot_age_is_preserved_and_provider_changes_are_discovered(provider, monkeypatch):
    routes, calls = provider
    clock = [1000]
    monkeypatch.setattr(codal, "time", lambda: clock[0])
    monkeypatch.setattr(codal, "monotonic", lambda: clock[0])
    categories = "/api/search/v1/categories"
    routes[3, 58, 1] = _results(_letter(12, "a"))
    assert search_codal_filings("نمونه", "گزارش عملکرد ماهانه").TracingNo.tolist() == [12]

    routes[categories].append(_category(9, "مقوله جدید", (101, "گزارش جدید")))
    routes[9, 101, 1] = _results(_letter(13, "b", type_id=101))
    clock[0] += codal._TAXONOMY_TTL - 1
    monkeypatch.setattr(codal, "_taxonomy_cache", None)
    calls.clear()
    assert search_codal_filings("نمونه", "گزارش ماهانه").TracingNo.tolist() == [12]
    assert calls == [(codal._SEARCH, {"Category": 3, "LetterType": 58, "Symbol": "نمونه", "PageNumber": 1})]

    clock[0] += 1
    assert search_codal_filings("نمونه", "گزارش جدید").TracingNo.tolist() == [13]
    assert [url for url, _ in calls] == [codal._SEARCH, codal._TAXONOMY, codal._SEARCH]
    assert 101 in list_codal_report_types().LetterTypeId.tolist()


@pytest.mark.parametrize("snapshot", [
    "invalid JSON", "invalid taxonomy", "future", "expired", "legacy timestamp", "unwritable",
])
def test_unusable_snapshot_falls_back_to_validated_provider_taxonomy(provider, monkeypatch, snapshot):
    routes, calls = provider
    monkeypatch.setattr(codal, "time", lambda: 1000)
    path = codal._taxonomy_path()
    payload = routes["/api/search/v1/categories"]
    if snapshot == "unwritable":
        path.mkdir()
    elif snapshot == "invalid JSON":
        path.write_bytes(bytes([255]))
    else:
        timestamp_key = "fetched_at" if snapshot == "legacy timestamp" else "fetch_started_at"
        invalid_payload = [_category(3, "Monthly", (True, "Report"))]
        path.write_text(json.dumps({
            timestamp_key: {"future": 1001, "expired": 400}.get(snapshot, 1000),
            "payload": invalid_payload if snapshot == "invalid taxonomy" else payload,
        }), encoding="utf-8")

    assert 58 in list_codal_report_types().LetterTypeId.tolist()
    assert calls == [(codal._TAXONOMY, None)]
    assert not list(path.parent.glob("*.tmp"))
    if snapshot != "unwritable":
        assert json.loads(path.read_text(encoding="utf-8")) == {"fetch_started_at": 1000, "payload": payload}


def test_malformed_provider_taxonomy_is_never_cached(provider):
    routes, calls = provider
    routes["/api/search/v1/categories"] = {"unexpected": "shape"}
    for _ in range(2):
        with pytest.raises(CodalRequestError, match="Unexpected CODAL"):
            list_codal_report_types()
    assert calls == [(codal._TAXONOMY, None)] * 2
    assert codal._taxonomy_cache is None
    assert not codal._taxonomy_path().exists()


@pytest.mark.parametrize("expired_snapshot", [False, True])
def test_rate_limited_taxonomy_is_never_cached_or_sent_to_browser(
    provider, browser_transport, monkeypatch, taxonomy_clock, expired_snapshot,
):
    routes, calls = provider
    path = codal._taxonomy_path()
    if expired_snapshot:
        list_codal_report_types()
        stale = path.read_bytes()
        monkeypatch.setattr(codal, "_taxonomy_cache", None)
        taxonomy_clock[0] = 1600
        calls.clear()
    routes["/api/search/v1/categories"] = (429, {"Retry-After": "60"}, {})
    with pytest.raises(CodalRequestError, match=r"HTTP 429.*Retry-After: 60.*Avoid retrying immediately"):
        search_codal_filings("نمونه", "گزارش ماهانه", interactive=True)
    taxonomy_clock[0] += 59
    with pytest.raises(CodalRequestError, match=r"HTTP 429.*Retry-After: 60"):
        search_codal_filings("نمونه", "گزارش ماهانه", interactive=True)
    assert calls == [(codal._TAXONOMY, None)]
    if expired_snapshot:
        assert path.read_bytes() == stale
    else:
        assert not path.exists()
    assert codal._taxonomy_cache is None
    assert not browser_transport.events


def test_search_families_use_verified_type_or_period(provider):
    routes, _ = provider
    financial = _letter(1, "f", months=6, type_id=6)
    annual = _letter(2, "a", months=12, type_id=6)
    routes[1, 6, 1] = _results(financial, annual)
    assert set(search_codal_filings("نمونه", "صورت هاى مالى").TracingNo) == {1, 2}
    assert search_codal_filings("نمونه", "صورت‌های مالی سالانه").TracingNo.tolist() == [2]
    assert search_codal_filings("نمونه", "صورت مالی میان‌دوره‌ای").TracingNo.tolist() == [1]
    routes[6, 16, 1] = _results(_letter(16, "g", type_id=16))
    routes[6, 18, 1] = _results(_letter(18, "h", type_id=18))
    assert set(search_codal_filings("نمونه", "دعوت به مجمع").LetterTypeId) == {16, 18}
    with pytest.raises(ValueError, match="reporting-period"):
        search_codal_filings("نمونه", "اطلاعات با اهميت", "1404/07")


def test_pagination_keeps_corrections_filters_false_issuer_and_is_complete(provider):
    routes, _ = provider
    one, two = _letter(1, "a"), _letter(2, "b", corrected=True)
    wrong = _letter(3, "c", symbol="نمونه دیگر")
    routes[3, 58, 1] = _results(two, wrong, total=3, pages=2)
    routes[3, 58, 2] = _results(one, total=3, pages=2)
    results = search_codal_filings("نمونه", "گزارش ماهانه", CURRENT)
    assert results.TracingNo.tolist() == [2, 1]
    assert results.IsCorrected.tolist() == [True, False]
    with pytest.raises(CodalRequestError, match="incomplete"):
        search_codal_filings("نمونه", "گزارش ماهانه", max_pages=1)
    routes[3, 58, 2] = _results(two, total=3, pages=2)
    with pytest.raises(CodalRequestError, match="changed"):
        search_codal_filings("نمونه", "گزارش ماهانه")
    routes[3, 58, 2] = _results(one, total=4, pages=2)
    with pytest.raises(CodalRequestError, match="changed"):
        search_codal_filings("نمونه", "گزارش ماهانه")
    routes[3, 58, 1] = _results(pages=0)
    assert search_codal_filings("نمونه", "گزارش ماهانه").empty


def test_monthly_download_validates_revisions_and_normalizes_real_grid_contract(
    provider, monthly_payload, taxonomy_clock,
):
    routes, calls = provider
    one, two = _letter(11, "a"), _letter(12, "b", corrected=True)
    routes[3, 58, 1] = _results(two, one)
    original = dict(monthly_payload, tracingNo=11, kind=0)
    corrected = dict(monthly_payload, tracingNo=12, kind=1)
    routes["a", None] = _html(original, "a", extra=_revision("New", "b", 12))
    routes["b", None] = _html(corrected, "b", extra=_revision("Prev", "a", 11))
    result = get_codal_data("نمونه", "گزارش عملکرد ماهانه", "۱۴۰۴/۰۷")
    assert len(result) == 230
    assert result.attrs["RevisionTracingNos"] == [11, 12]
    assert result.attrs["Filing"]["LetterCode"] == "ن-۳۰"
    assert result.attrs["Filing"]["IsCorrected"] is True
    assert set(result.TracingNo) == {12}
    assert set(result.Symbol) == {"نمونه"}
    assert set(result.ReportPeriodEndJalaliDate) == {CURRENT}
    assert set(result.ContentSha256) == {sha256(routes["b", None]).hexdigest()}

    calls.clear()
    taxonomy_clock[0] = 1600
    refreshed = get_codal_data("نمونه", "گزارش عملکرد ماهانه", "۱۴۰۴/۰۷")
    assert calls[0] == (codal._TAXONOMY, None)
    assert_frame_equal(refreshed, result, check_exact=True)
    assert refreshed.attrs == result.attrs

    ambiguous = _letter(13, "c")
    unrelated = dict(monthly_payload, tracingNo=13, kind=0)
    routes["c", None] = _html(unrelated, "c")
    routes[3, 58, 1] = _results(two, one, ambiguous)
    with pytest.raises(ValueError, match="incompatible"):
        get_codal_data("نمونه", "گزارش ماهانه", CURRENT)
    routes[3, 58, 1] = _results(two, one)
    sale = result.loc[result.Address.eq("Q4")].iloc[0]
    assert (sale.Value, sale.PeriodBasis, sale.Unit, sale.Scale) == (Decimal("75"), "CurrentMonth", "IRR", 10**6)
    assert result.loc[result.Address.eq("O4"), "Value"].item() == Decimal("0")
    assert result.loc[result.Address.eq("O5"), "Value"].item() is None
    routes["b", None] = _html(corrected, "b", extra=_revision("Prev", "conflicting", 11))
    with pytest.raises(ValueError, match="conflicting identity"):
        get_codal_data("نمونه", "گزارش ماهانه", CURRENT)


def test_financial_sheet_is_selected_from_form_and_validated(provider):
    routes, calls = provider
    report = statement_payload()
    report["sheets"][0]["title_Fa"] = "صورت سود و زیان"
    first = _letter(report["tracingNo"], "f", date=report["periodEndToDate"], months=6, type_id=6)
    routes[1, 6, 1] = _results(first)
    options = '<select id="ddlTable"><option value="19">نظر حسابرس</option>{}</select>'
    routes["f", None] = (
        "<html>" + options.format('<option value="1">صورت سود و زیان</option>'
                                 '<option value="71">صورت سود و زیان جامع</option>') + "</html>"
    ).encode()
    selected = options.format('<option value="1" selected="selected">صورت سود و زیان</option>')
    routes["f", "1"] = _html(report, "f", extra=selected)
    result = get_codal_data("نمونه", "صورت سود و زيان", report["periodEndToDate"])
    assert result.attrs["Coverage"]["RequestedSheetId"] == "1"
    assert set(result.StatementType) == {"IncomeStatement"}
    assert result.loc[result.Address.eq("B4"), "Value"].item() == Decimal("12.125")
    assert {check["Status"] for check in result.attrs["Reconciliations"]} == {"Passed"}
    assert calls[-1][0].endswith("sheetId=1")
    row = search_codal_filings("نمونه", "صورت مالی").iloc[0]
    assert fetch_codal_report(row, statement="سود و زیان")["Content"] == routes["f", "1"]
    with pytest.raises(ValueError, match="no unique sheet"):
        fetch_codal_report(row, statement="ترازنامه")
    routes["f", "1"] = _html(report, "f", extra=selected, symbol="نماد متفاوت")
    with pytest.raises(ValueError, match="symbol disagrees"):
        fetch_codal_report(row, statement="سود و زیان")


def test_unsupported_template_raw_mode_uses_menu_id_without_guessing(provider):
    routes, _ = provider
    report = statement_payload()
    report["title_En"] = "FinancialStatement-Listed-Product-V9"
    report["sheets"][0].update(code=47, title_Fa="صورت سود و زیان")
    first = _letter(report["tracingNo"], "f", date=report["periodEndToDate"], months=6, type_id=6)
    routes[1, 6, 1] = _results(first)
    routes["f", None] = b'<select id="ctl00_ddlTable"><option value="47">placeholder</option></select>'.replace(
        b"placeholder", "صورت سود و زیان".encode(),
    )
    routes["f", "47"] = _html(report, "f")
    with pytest.raises(ValueError, match="CODAL"):
        get_codal_data("نمونه", "صورت‌های مالی")
    result = get_codal_data("نمونه", "صورت‌های مالی", raw=True)
    assert set(result.SheetId) == {"47"}
    assert result.loc[result.Address.eq("B4"), "Value"].item() == "12.125"
    assert result.attrs["Tables"][0]["TitleFa"] is None
    assert get_codal_tables(fetch_codal_report(
        search_codal_filings("نمونه", "صورت‌های مالی").iloc[0], statement="صورت سود و زیان",
    ))[0]["Cells"].equals(result)


def test_no_arbitrary_choice_across_audit_statuses(provider):
    routes, _ = provider
    one = _letter(11, "a", months=6, type_id=6)
    two = _letter(12, "b", months=6, type_id=6)
    two["Title"] = two["Title"].replace("نشده", "شده")
    subsidiary = deepcopy(one)
    subsidiary.update(TracingNo=13, Title=one["Title"] + " (شرکت فرعی)")
    routes[1, 6, 1] = _results(one, two, subsidiary)
    assert search_codal_filings("نمونه", "صورت مالی").IsIssuerReport.tolist() == [False, True, True]
    with pytest.raises(ValueError, match="audit statuses"):
        get_codal_data("نمونه", "صورت مالی", CURRENT)


@pytest.mark.parametrize(("response", "message"), [
    (requests.Timeout("read timeout"), "request .* failed"),
    ((429, {"Retry-After": "60"}, {}), "rate-limited .*Retry-After: 60"),
    ((503, {}, {}), "HTTP 503"),
    ({"IsAttacker": True}, "human verification"),
    ((302, {"Location": "https://example.org/redirect"}, {}), "outside the expected HTTPS hosts"),
])
def test_provider_errors_are_not_empty_rows(provider, response, message):
    routes, _ = provider
    routes[3, 58, 1] = response
    with pytest.raises(CodalRequestError, match=message):
        search_codal_filings("نمونه", "گزارش ماهانه")


def test_captcha_and_wrong_letter_type_are_detected(provider):
    routes, _ = provider
    routes[3, 58, 1] = _results(_letter(12, "a"))
    routes["a", None] = b'<html><h1 id="captchaTitle">Verify</h1></html>'
    with pytest.raises(CodalRequestError, match="human verification"):
        get_codal_data("نمونه", "گزارش ماهانه", CURRENT)
    routes[3, 58, 1] = _results(_letter(12, "a", type_id=8))
    with pytest.raises(CodalRequestError, match="different letter type"):
        search_codal_filings("نمونه", "گزارش ماهانه")


def test_monthly_request_budget_includes_redirects_and_all_history(provider, monthly_payload, monkeypatch):
    routes, calls = provider
    newest = _letter(12, "b", corrected=True)
    oldest = _letter(11, "a")
    routes[3, 58, 1] = _results(newest, total=9, pages=9)
    for page_number in range(2, 9):
        unrelated = _letter(100 + page_number, "unused", date="1404/06/31")
        routes[3, 58, page_number] = _results(unrelated, total=9, pages=9)
    routes[3, 58, 9] = _results(oldest, total=9, pages=9)
    for serial in ("a", "b"):
        routes["/Reports/Decision.aspx", serial, None] = (
            302, {"Location": f"/Reports/MonthlyActivity.aspx?LetterSerial={serial}"}, {},
        )
    routes["/Reports/MonthlyActivity.aspx", "a", None] = _html(
        dict(monthly_payload, tracingNo=11, kind=0), "a", extra=_revision("New", "b", 12),
    )
    routes["/Reports/MonthlyActivity.aspx", "b", None] = _html(
        dict(monthly_payload, tracingNo=12), "b", extra=_revision("Prev", "a", 11),
    )

    def check(searches):
        assert [params["PageNumber"] for _, params in searches] == list(range(1, 10))
        assert all(set(params) == {"PageNumber", "Symbol", "Category", "LetterType"}
                   for _, params in searches)

    cold = None
    for first_search in (1, 0):
        monkeypatch.setattr(codal, "_taxonomy_cache", None)
        calls.clear()
        result = get_codal_data("نمونه", "گزارش عملکرد ماهانه", "1404/07")
        if cold is None:
            cold = result
        else:
            assert result.equals(cold)
            assert result.attrs == cold.attrs
        assert result.attrs["RevisionTracingNos"] == [11, 12]
        assert result.attrs["Filing"]["TracingNo"] == 12
        assert len(calls) == first_search + 12
        check(calls[first_search:-3])
        assert [urlsplit(url).path for url, _ in calls[-3:]] == [
            "/Reports/Decision.aspx", "/Reports/MonthlyActivity.aspx", "/Reports/MonthlyActivity.aspx",
        ]
        assert "LetterSerial=a" in calls[-1][0]

    calls.clear()
    rows = search_codal_filings("نمونه", "گزارش ماهانه", CURRENT)
    check(calls)
    assert rows.TracingNo.tolist() == [12, 11]
    calls.clear()
    reused = get_codal_data("نمونه", "گزارش ماهانه", CURRENT, filings=rows)
    assert len(calls) == 3 and all("/Reports/" in url for url, _ in calls)
    assert_frame_equal(reused, cold, check_exact=True)

    calls.clear()
    blocked = routes["/Reports/MonthlyActivity.aspx", "a", None]
    routes["/Reports/MonthlyActivity.aspx", "a", None] = b'<html><h1 id="captchaTitle">Verify</h1></html>'
    with pytest.raises(CodalRequestError, match="human verification"):
        get_codal_data("نمونه", "گزارش ماهانه", CURRENT)
    assert len(calls) == 12
    routes["/Reports/MonthlyActivity.aspx", "a", None] = blocked

    calls.clear()
    monkeypatch.setattr(codal, "_monthly_predecessor_url", lambda *args: None)
    baseline = get_codal_data("نمونه", "گزارش ماهانه", CURRENT)
    assert len(calls) == 13
    assert baseline.equals(result)
    assert baseline.attrs == result.attrs


@pytest.fixture
def correction_chain(provider, monthly_payload):
    routes, calls = provider
    one = _letter(11, "a")
    two = _letter(12, "b", corrected=True)
    routes[3, 58, 1] = _results(two, total=2, pages=2)
    routes[3, 58, 2] = _results(one, total=2, pages=2)
    routes["a", None] = _html(dict(monthly_payload, tracingNo=11, kind=0), "a",
                              extra=_revision("New", "b", 12))
    routes["b", None] = _html(dict(monthly_payload, tracingNo=12, kind=1), "b",
                              extra=_revision("Prev", "a", 11))
    return routes, calls


def test_verified_filings_reuse_preserves_revisions_and_avoids_search(correction_chain, monkeypatch):
    routes, calls = correction_chain
    args = ("نمونه", "گزارش ماهانه", CURRENT)
    filings = search_codal_filings(*args)
    calls.clear()
    expected = get_codal_data(*args)
    assert len(calls) == 4  # Two discovery pages and two report pages.
    calls.clear()
    monkeypatch.setattr(codal, "_issuer_taxonomy", lambda _: pytest.fail("unexpected taxonomy lookup"))
    reused = get_codal_data(*args, filings=filings)
    assert len(calls) == 2 and all("/Reports/" in url for url, _ in calls)
    assert reused.attrs.pop("FilingSelection") == {
        "Mode": "ProvidedFilings", "LatestCorrectionVerified": False,
    }
    assert_frame_equal(reused, expected, check_exact=True)
    assert reused.attrs == expected.attrs
    assert reused.attrs["RevisionTracingNos"] == [11, 12]
    assert reused.ContentSha256.unique().tolist() == [sha256(routes["b", None]).hexdigest()]


def test_verified_filings_fail_if_new_correction_is_missing(correction_chain, monthly_payload):
    routes, _ = correction_chain
    args = ("نمونه", "گزارش ماهانه", CURRENT)
    filings = search_codal_filings(*args)
    routes["b", None] = _html(dict(monthly_payload, tracingNo=12, kind=1), "b",
                              extra=_revision("Prev", "a", 11) + _revision("New", "c", 13))
    with pytest.raises(ValueError, match="outside the matching filings"):
        get_codal_data(*args, filings=filings)
    with pytest.raises(ValueError, match="incompatible"):
        get_codal_data(*args, filings=filings.iloc[:1])


def test_verified_filings_cannot_combine_two_issuers_with_the_same_symbol(correction_chain):
    routes, calls = correction_chain
    routes[3, 58, 2]["Letters"][0]["CompanyName"] = "ناشر دیگر"
    args = ("نمونه", "گزارش ماهانه", CURRENT)
    filings = search_codal_filings(*args)
    calls.clear()
    with pytest.raises(ValueError, match="do not identify one issuer"):
        get_codal_data(*args, filings=filings)
    assert not calls


@pytest.mark.parametrize("column, value", [
    ("IsConsolidated", True), ("TracingNo", 900), ("ReportingPeriodEnd", "1404/06/31"),
    ("IsCorrected", False), ("Url", "https://codal.ir/Reports/Decision.aspx?LetterSerial=forged"),
])
def test_verified_filings_reject_changed_identity_before_downloading(correction_chain, column, value):
    _, calls = correction_chain
    args = ("نمونه", "گزارش ماهانه", CURRENT)
    filings = search_codal_filings(*args)
    filings.loc[0, column] = value
    calls.clear()
    with pytest.raises(ValueError, match="disagrees with provider metadata"):
        get_codal_data(*args, filings=filings)
    with pytest.raises(ValueError, match="different issuer"):
        get_codal_data("دیگر", args[1], args[2], filings=filings.iloc[1:])
    assert not calls


def _batch_job(**kwargs):
    return dict(symbol="نمونه", report_type="گزارش ماهانه", period=CURRENT, **kwargs)


def test_batch_single_request_budget_resumes_taxonomy_pages_and_redirect(provider, monthly_payload):
    routes, calls = provider
    routes[3, 58, 1] = _results(_letter(99, "unused", date="1404/06/31"), total=2, pages=2)
    routes[3, 58, 2] = _results(_letter(11, "a"), total=2, pages=2)
    routes["/Reports/Decision.aspx", "a", None] = (
        302, {"Location": "/Reports/MonthlyActivity.aspx?LetterSerial=a"}, {},
    )
    routes["/Reports/MonthlyActivity.aspx", "a", None] = _html(
        dict(monthly_payload, tracingNo=11, kind=0), "a",
    )
    result = retrieve_codal_batch([_batch_job()], request_budget=1)
    for _ in range(4):
        assert result["stop_reason"] == "budget_exhausted"
        assert result["requests_made"] == 1
        assert not result["completed"]
        result = retrieve_codal_batch(request_budget=1, checkpoint=result["checkpoint"])
    assert result["stop_reason"] == "complete"
    assert result["requests_made"] == 1 and result["checkpoint"] is None
    assert len(result["completed"]) == 1 and len(calls) == 5
    assert [params["PageNumber"] for _, params in calls if params] == [1, 2]


@pytest.mark.parametrize("status, header, reason", [
    (429, "60", "rate_limited"),
    (429, "Tue, 14 Nov 2023 22:14:20 GMT", "rate_limited"),
    (429, None, "rate_limited"),
    (429, "bad header", "rate_limited"),
    (503, "60", "provider_unavailable"),
])
def test_batch_preserves_completed_work_and_honors_retry_after(
    correction_chain, monkeypatch, status, header, reason,
):
    routes, calls = correction_chain
    tick = [1_700_000_000]
    monkeypatch.setattr(codal, "time", lambda: tick[0])
    monkeypatch.setattr(codal, "monotonic", lambda: tick[0] - 1_700_000_000)
    filings = search_codal_filings("نمونه", "گزارش ماهانه", CURRENT)
    calls.clear()
    result = retrieve_codal_batch([_batch_job(filings=filings), _batch_job(), _batch_job(filings=filings)],
                                  request_budget=3)
    assert result["stop_reason"] == "budget_exhausted"
    assert len(result["completed"]) == 1 and len(calls) == 3
    second_page = routes[3, 58, 2]
    routes[3, 58, 2] = (status, {"Retry-After": header} if header else {}, {})
    paused = retrieve_codal_batch(request_budget=20, checkpoint=result["checkpoint"])
    assert paused["stop_reason"] == reason
    assert len(paused["completed"]) == 1 and paused["requests_made"] == 1 and len(calls) == 4
    assert paused["retry_after"] == header
    routes[3, 58, 2] = second_page
    if header and header != "bad header":
        assert paused["retry_in_seconds"] == 60
        tick[0] += 59
        cooldown = retrieve_codal_batch(request_budget=20, checkpoint=paused["checkpoint"])
        assert cooldown["stop_reason"] == reason and cooldown["requests_made"] == 0
        assert cooldown["retry_in_seconds"] == 1
        tick[0] += 1
    else:
        assert paused["retry_in_seconds"] is None
    complete = retrieve_codal_batch(request_budget=20, checkpoint=paused["checkpoint"])
    assert complete["stop_reason"] == "complete" and len(complete["completed"]) == 3
    assert complete["requests_made"] == 5
    assert [params["PageNumber"] for _, params in calls if params] == [1, 2, 2]
    for frame in complete["completed"]:
        assert frame.attrs["RevisionTracingNos"] == [11, 12]


@pytest.mark.parametrize("blocked, reason", [
    (b'<html><h1 id="captchaTitle">Verify</h1></html>', "verification_required"),
    (requests.ReadTimeout(), "request_error"),
])
def test_batch_stops_at_interrupted_correction_chain(correction_chain, blocked, reason):
    routes, calls = correction_chain
    filings = search_codal_filings("نمونه", "گزارش ماهانه", CURRENT)
    original = routes["a", None]
    routes["a", None] = blocked
    calls.clear()
    result = retrieve_codal_batch([_batch_job(filings=filings)] * 2, request_budget=20)
    assert result["stop_reason"] == reason and not result["completed"]
    assert len(calls) == result["requests_made"] == 2
    routes["a", None] = original
    resumed = retrieve_codal_batch(request_budget=1, checkpoint=result["checkpoint"])
    assert resumed["stop_reason"] == "budget_exhausted"
    assert len(resumed["completed"]) == 1 and len(calls) == 3
    assert resumed["completed"][0].attrs["RevisionTracingNos"] == [11, 12]


@pytest.mark.parametrize("kwargs", [
    {"request_budget": 0}, {"request_budget": True},
    {"request_budget": 1, "jobs": []},
    {"request_budget": 1, "jobs": [_batch_job(interactive=True)]},
    {"request_budget": 1, "checkpoint": {}},
])
def test_invalid_batch_arguments_do_not_make_requests(provider, kwargs):
    _, calls = provider
    with pytest.raises(ValueError):
        retrieve_codal_batch(**kwargs)
    assert not calls


@pytest.mark.parametrize("usable_predecessor", [True, False])
def test_only_returned_revision_needs_requested_statement(provider, usable_predecessor):
    routes, calls = provider
    corrected = statement_payload()
    corrected.update(tracingNo=12, kind=1)
    corrected["sheets"][0]["title_Fa"] = "صورت سود و زیان"
    date = corrected["periodEndToDate"]
    original = statement_payload(sheets=("0",))
    original.update(tracingNo=11, kind=0)
    original["sheets"][0]["title_Fa"] = "صورت وضعیت مالی"
    older_income = dict(corrected, kind=0, tracingNo=11)
    rows = (_letter(12, "b", date=date, corrected=True, months=6, type_id=6),
            _letter(11, "a", date=date, months=6, type_id=6))
    routes[1, 6, 1] = _results(*rows)
    menu = ('<select id="ddlTable"><option value="0" selected="selected">صورت وضعیت مالی</option>'
            '<option value="1">صورت سود و زیان</option></select>')
    selected = '<select id="ddlTable"><option value="1" selected="selected">صورت سود و زیان</option></select>'
    routes["b", None] = menu.encode()
    routes["b", "1"] = _html(corrected, "b", extra=selected + _revision("Prev", "a", 11))
    routes["a", None] = (
        _html(original, "a", extra=menu + _revision("New", "b", 12))
        if usable_predecessor else menu.encode()
    )
    if not usable_predecessor:
        routes["a", "1"] = _html(older_income, "a", extra=selected + _revision("New", "b", 12))

    result = get_codal_data("نمونه", "صورت سود و زیان", date)
    assert result.attrs["RevisionTracingNos"] == [11, 12]
    assert result.attrs["Coverage"]["RequestedSheetId"] == "1"
    assert result.loc[result.Address.eq("B4"), "Value"].item() == Decimal("12.125")
    assert len(calls) == (5 if usable_predecessor else 6)
    if usable_predecessor:
        routes["a", None] = _html(original, "a", extra=menu + _revision("New", "b", 12),
                                  symbol="ناشر دیگر")
        with pytest.raises(ValueError, match="symbol disagrees"):
            get_codal_data("نمونه", "صورت سود و زیان", date)


def test_definitive_ambiguity_uses_only_first_page_but_search_stays_complete(provider):
    routes, calls = provider
    one = _letter(11, "a", months=6, type_id=6)
    two = _letter(12, "b", months=6, type_id=6)
    two["Title"] = two["Title"].replace("نشده", "شده")
    late = _letter(13, "c", months=6, type_id=6, corrected=True)
    routes[1, 6, 1] = _results(one, two, total=3, pages=35)
    with pytest.raises(ValueError, match="audit statuses"):
        get_codal_data("نمونه", "صورت‌های مالی", CURRENT)
    assert len(calls) == 2

    routes[1, 6, 1] = _results(one, two, total=3, pages=2)
    routes[1, 6, 2] = _results(late, total=3, pages=2)
    assert search_codal_filings("نمونه", "صورت‌های مالی", CURRENT).TracingNo.tolist() == [13, 12, 11]


@pytest.mark.parametrize("func", [get_codal_data, search_codal_filings])
def test_invalid_search_inputs_use_no_requests(provider, func):
    _, calls = provider
    with pytest.raises(ValueError, match="symbol"):
        func(" ", "گزارش ماهانه")
    with pytest.raises(ValueError, match="max_pages"):
        func("نمونه", "گزارش ماهانه", max_pages=0)
    assert not calls


@pytest.mark.parametrize("retry_after", ["60", "Tue, 14 Nov 2023 22:14:20 GMT"])
def test_retry_after_is_respected_across_calls_without_sleeping(provider, monkeypatch, retry_after):
    routes, calls = provider
    tick = [10]
    monkeypatch.setattr(codal, "monotonic", lambda: tick[0])
    monkeypatch.setattr(codal, "time", lambda: 1_700_000_000)
    routes[3, 58, 1] = _results(_letter(11, "a"))
    row = search_codal_filings("نمونه", "گزارش ماهانه").iloc[0]
    routes[3, 58, 1] = _results(_letter(11, "a"), total=3, pages=3)
    routes[3, 58, 2] = (429, {"Retry-After": retry_after}, {})
    routes["a", None] = b'<html><h1 id="captchaTitle">Verify</h1></html>'
    calls.clear()
    with pytest.raises(CodalRequestError) as error:
        get_codal_data("نمونه", "گزارش ماهانه")
    assert retry_after in str(error.value)
    assert [params["PageNumber"] for _, params in calls] == [1, 2]

    tick[0] = 69
    with pytest.raises(CodalRequestError, match="429"):
        fetch_codal_report(row)
    with pytest.raises(CodalRequestError, match="429"):
        search_codal_filings("نمونه", "گزارش ماهانه")
    assert len(calls) == 2

    tick[0] = 70
    with pytest.raises(CodalRequestError, match="human verification"):
        fetch_codal_report(row)
    assert len(calls) == 3


@pytest.mark.parametrize("headers", [{}, {"Retry-After": "invalid"}])
def test_rate_limit_without_usable_retry_after_stops_the_operation(provider, headers):
    routes, calls = provider
    routes[3, 58, 1] = (429, headers, {})
    with pytest.raises(CodalRequestError, match="rate-limited"):
        get_codal_data("نمونه", "گزارش ماهانه")
    assert len(calls) == 2


@pytest.fixture
def browser_transport(monkeypatch):
    from fima import _codal_browser

    class Browser:
        def __init__(self):
            self.events = []
            self.responses = []

        def verify(self, url, *, search, params):
            self.events.append(("verify", url, search, params))

        def get(self, url, params, report):
            self.events.append(("get", url, params, report))
            item = self.responses.pop(0)
            status, headers, content = item if isinstance(item, tuple) else (200, {}, item)
            is_html = isinstance(content, bytes)
            return _codal_browser._Response(
                url, status, {"Content-Type": "text/html" if is_html else "application/json", **headers},
                content if is_html else json.dumps(content).encode(),
            )

    session = Browser()

    @contextmanager
    def open_browser():
        session.events.append(("open",))
        try:
            yield session
        finally:
            session.events.append(("close",))

    monkeypatch.setattr(_codal_browser, "open_browser", open_browser)
    return session


_CHALLENGE = b'<form id="challenge-form"><input name="code"><button>Verify</button></form>'


@pytest.mark.parametrize("interactive", [False, True])
def test_interactive_search_success_uses_only_http(provider, browser_transport, interactive):
    routes, calls = provider
    routes[3, 58, 1] = _results(_letter(11, "a"))
    result = search_codal_filings("نمونه", "گزارش ماهانه", interactive=interactive)
    assert result.TracingNo.tolist() == [11]
    assert len(calls) == 2
    assert browser_transport.events == []


@pytest.mark.parametrize("status", [200, 403])
def test_interactive_report_preserves_original_bytes_and_sha(provider, browser_transport, monthly_payload, status):
    routes, calls = provider
    routes[3, 58, 1] = _results(_letter(11, "a"))
    routes["a", None] = (status, {}, _CHALLENGE)
    filing = search_codal_filings("نمونه", "گزارش ماهانه").iloc[0]
    with pytest.raises(CodalRequestError, match="human verification"):
        fetch_codal_report(filing)
    assert browser_transport.events == []
    source = b'\xef\xbb\xbf' + _html(dict(monthly_payload, tracingNo=11, kind=0), "a") + b'\r\n'
    browser_transport.responses.append(source)

    report = fetch_codal_report(filing, interactive=True)
    assert report["Content"] == source
    assert report["Source"]["ContentSha256"] == sha256(source).hexdigest()
    assert browser_transport.events == [
        ("open",),
        ("verify", filing.Url, False, None),
        ("get", filing.Url, None, True),
        ("close",),
    ]
    assert len(calls) == 4


def test_search_continues_the_interrupted_page_and_revisions_in_browser(provider, browser_transport, monthly_payload):
    routes, calls = provider
    one, two = _letter(11, "a"), _letter(12, "b", corrected=True)
    routes[3, 58, 1] = _results(two, total=2, pages=2)
    routes[3, 58, 2] = {"IsAttacker": True}
    corrected = _html(dict(monthly_payload, tracingNo=12, kind=1), "b",
                      extra=_revision("Prev", "a", 11))
    original = _html(dict(monthly_payload, tracingNo=11, kind=0), "a",
                     extra=_revision("New", "b", 12))
    browser_transport.responses.extend([_results(one, total=2, pages=2), corrected, original])

    result = get_codal_data("نمونه", "گزارش ماهانه", CURRENT, interactive=True)
    assert result.attrs["RevisionTracingNos"] == [11, 12]
    assert set(result.TracingNo) == {12}
    assert set(result.ContentSha256) == {sha256(corrected).hexdigest()}
    assert result.loc[result.Address.eq("Q4"), "Value"].item() == Decimal("75")
    assert len(calls) == 3
    events = browser_transport.events
    assert [event[0] for event in events] == ["open", "verify", "get", "get", "get", "close"]
    assert events[1] == ("verify", codal._SEARCH, True, calls[2][1])
    assert events[2] == ("get", codal._SEARCH, calls[2][1], False)
    assert [parse_qs(urlsplit(event[1]).query)["LetterSerial"] for event in events[3:-1]] == [["b"], ["a"]]


@pytest.mark.parametrize(("body", "message"), [
    ((403, {}, {}), "HTTP 403"),
    ((429, {"Retry-After": "60"}, {}), "HTTP 429"),
    (b"<html>Unexpected page</html>", "application/json"),
    (requests.ConnectionError("offline"), "request .* failed"),
])
def test_interactive_search_does_not_open_browser_for_other_failures(provider, browser_transport, body, message):
    routes, calls = provider
    routes[3, 58, 1] = body
    with pytest.raises(CodalRequestError, match=message):
        search_codal_filings("نمونه", "گزارش ماهانه", interactive=True)
    assert len(calls) == 2
    assert browser_transport.events == []


@pytest.mark.parametrize(("body", "message"), [
    ((403, {}, b"<html>Forbidden</html>"), "HTTP 403"),
    ((429, {}, _CHALLENGE), "HTTP 429"),
    (b'<h1 id="captchaTitle">Verify</h1>', "human verification"),
])
def test_interactive_report_requires_a_form_and_respects_rate_limits(provider, browser_transport, body, message):
    routes, _ = provider
    routes[3, 58, 1] = _results(_letter(11, "a"))
    routes["a", None] = body
    with pytest.raises(CodalRequestError, match=message):
        get_codal_data("نمونه", "گزارش ماهانه", interactive=True)
    assert browser_transport.events == []


@pytest.mark.parametrize(("body", "message"), [
    ({"IsAttacker": True}, "still requires human verification"),
    ((403, {}, {}), "HTTP 403"),
    ((429, {"Retry-After": "60"}, {}), "HTTP 429.*Retry-After: 60"),
])
def test_browser_failure_ends_operation_without_http_retry(provider, browser_transport, body, message):
    routes, calls = provider
    routes[3, 58, 1] = {"IsAttacker": True}
    browser_transport.responses.append(body)
    with pytest.raises(CodalRequestError, match=message):
        search_codal_filings("نمونه", "گزارش ماهانه", interactive=True)
    assert len(calls) == 2
    assert [event[0] for event in browser_transport.events] == ["open", "verify", "get", "close"]
    if isinstance(body, tuple) and body[0] == 429:
        with pytest.raises(CodalRequestError, match="HTTP 429"):
            search_codal_filings("نمونه", "گزارش ماهانه")
        assert len(calls) == 2
