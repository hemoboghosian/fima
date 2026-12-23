import asyncio
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pandas as pd
import pytest
from openpyxl import Workbook

from fima import IME, _ime_cdc as cdc, _ime_cdc_browser as browser


def catalog_html(*rows):
    head = (cdc.CATALOG_HEADER, *rows)
    return "<table>" + "".join(
        "<tr>" + "".join(f"<td>{value}</td>" for value in row) + "</tr>" for row in head
    ) + "</table>"


def catalog_row(name, symbol, size, maturity="ندارد"):
    return name, "انبار", symbol, size, maturity, "زمان", "پیوسته"


def test_catalog_discovers_exact_symbols_and_current_units():
    html = catalog_html(
        catalog_row("فلز", "NewSymbol7", "١ کیلوگرم"),
        catalog_row("سکه", "GoldCoin", "هر هزار گواهی معادل یک سکه"),
        catalog_row("ناشناخته", "Other", "مطابق اطلاعیه"),
        catalog_row("زعفران", "Saffron123", "1 گرم", "1405/10/30"),
    )
    instruments = cdc.parse_catalog(html)
    frame = cdc.catalog_frame(instruments)
    assert frame["Symbol"].tolist() == ["NewSymbol7", "GoldCoin", "Other"]
    assert frame.loc[0, "CertificateSize"] == 1
    assert frame.loc[0, "CertificateSizeUnit"] == "kg"
    assert frame.loc[1, "CertificateSize"] == 0.001
    assert pd.isna(frame.loc[2, "CertificateSize"])
    with pytest.raises(ValueError, match="repeated"):
        row = catalog_row("فلز", "NewSymbol7", "١ کیلوگرم")
        cdc.parse_catalog(catalog_html(row, row))


def test_public_api_validates_identity_and_date_order_before_opening_browser(monkeypatch):
    item = cdc.Instrument("MixedCase", "فلز", 1, "kg")
    monkeypatch.setattr(cdc, "fetch_catalog", lambda: {item.symbol: item})
    retrieve = Mock(return_value=[])
    monkeypatch.setattr(browser, "retrieve", retrieve)
    with pytest.raises(ValueError, match="Unknown IME CDC symbol"):
        IME.get_ime_cdc_history("mixedcase", "1405-09-29", "1405-09-30")
    with pytest.raises(ValueError, match="on or after"):
        IME.get_ime_cdc_history("MixedCase", "1405-09-30", "1405-09-29")
    retrieve.assert_not_called()
    empty = IME.get_ime_cdc_history("MixedCase", "1405/09/29", "1405-09-30")
    assert list(empty) == list(cdc.HISTORY_COLUMNS)
    assert empty.empty
    assert str(empty["TradeVolume"].dtype) == "Int64"
    retrieve.assert_called_once_with(item, cdc.parse_date("1405-09-29"), cdc.parse_date("1405-09-30"))


def test_windows_are_inclusive_contiguous_and_under_six_calendar_months():
    start = cdc.parse_date("1404-12-29")
    end = cdc.parse_date("1405-12-29")
    windows = list(cdc.date_windows(start, end))
    assert len(windows) == 3
    assert windows[0][0] == start
    assert windows[-1][1] == end
    assert all(0 <= (last - first).days <= 174 for first, last in windows)
    assert all(left[1] + timedelta(days=1) == right[0] for left, right in zip(windows, windows[1:]))
    with pytest.raises(ValueError):
        cdc.parse_date("1405/09-29")


@pytest.fixture
def copper_export(tmp_path):
    path = tmp_path / "extensionless-browser-download"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Report"
    sheet.append(cdc.WORKBOOK_HEADER)
    sheet.append(("1405/09/30", 27558840, 27000000, 518299238810,
                  27000000, 27558840, 27057066, 27171651, 0.4235, 19075))
    sheet.append(("1405/09/28", 0, 0, 0, 0, 0, 27171651, 27171651, 0, 0))
    workbook.save(path)
    workbook.close()
    return path


def display_rows():
    return [
        ["١٤٠٥/٠٩/٣٠", "٢٧,٥٥٨,٨٤٠", "٢٧,٠٠٠,٠٠٠", "١٩,٠٧٥", "٢٧,٠٠٠,٠٠٠",
         "٢٧,٥٥٨,٨٤٠", "٠.٤٢%", "٢٧,١٧١,٦٥١", "٥١٨,٢٩٩,٢٣٨,٨١٠"],
        ["1405/09/28", "0", "0", "0", "0", "0", "0.00%", "27,171,651", "0"],
    ]


def test_export_reconciles_every_value_and_preserves_a_zero_volume_day(copper_export):
    start, end = map(cdc.parse_date, ("1405-09-28", "1405-09-30"))
    rows = cdc.compare_export(copper_export, display_rows(), start, end)
    frame = cdc.history_frame(cdc.Instrument("CopperCthd", "مس کاتد", 1, "kg"), rows)
    assert frame["JalaliDate"].tolist() == ["1405-09-28", "1405-09-30"]
    assert frame.loc[1, "GregorianDate"] == pd.Timestamp("2026-12-21")
    assert frame["TradeVolume"].tolist() == [0, 19075]
    assert frame["TradeValue"].tolist() == [0, 518299238810]
    assert frame["ClosingPricePercentageChange"].tolist() == [0, 0.4235]
    assert frame["ClosingPrice"].tolist() == [27171651, 27171651]
    assert frame["CertificateSizeUnit"].tolist() == ["kg", "kg"]


@pytest.mark.parametrize("index", range(9))
def test_a_same_length_stale_export_is_rejected(copper_export, index):
    rows = display_rows()
    rows[0][index] = ["1405/09/29", "1", "1", "1", "1", "1", "0%", "1", "1"][index]
    start, end = map(cdc.parse_date, ("1405-09-28", "1405-09-30"))
    with pytest.raises(ValueError, match="Stale CDC export"):
        cdc.compare_export(copper_export, rows, start, end)


def test_rejects_truncated_file_row_count_and_dates(copper_export, tmp_path):
    start, end = map(cdc.parse_date, ("1405-09-29", "1405-09-30"))
    with pytest.raises(ValueError, match="Incomplete or stale"):
        cdc.compare_export(copper_export, display_rows()[:1], start, end)
    with pytest.raises(ValueError, match="outside"):
        cdc.compare_export(copper_export, display_rows(), start, end)
    broken = tmp_path / "incomplete"
    broken.write_bytes(copper_export.read_bytes()[:100])
    with pytest.raises(ValueError, match="complete CDC XLSX"):
        cdc.compare_export(broken, display_rows(), start, end)
    assert cdc.export_id("MainTransactionStatistics-14-20261223.xlsx") == "14"
    with pytest.raises(ValueError, match="filename"):
        cdc.export_id("Transactions-IR123.xlsx")


def test_gold_coin_quotation_boundary_and_unknown_historical_sizes():
    observations = [
        (cdc.parse_date("1405-09-13"), 2_500_000_000, 1, 1, 1, 1, 1, 0, 1, 1),
        (cdc.parse_date("1405-09-14"), 2_500_000, 1, 1, 1, 1, 1, 0, 1, 1),
    ]
    frame = cdc.history_frame(cdc.Instrument("GoldCoin", "سکه", 0.001, "coin"), observations)
    assert frame["CertificateSize"].tolist() == [1, 0.001]
    assert frame["OpeningPrice"].tolist() == [2_500_000_000, 2_500_000]
    unknown = cdc.history_frame(cdc.Instrument("MOX", "فلز", 1, "kg"), observations)
    assert unknown["CertificateSize"].isna().all()
    assert unknown.attrs["current_certificate_size"] == 1


def test_pages_reconcile_provider_offsets_and_reject_missing_observations():
    assert browser._summary("نمایش ردیف ١ تا ١٠٠ از ١٤٥ ردیف", 1, 100) == 145
    assert browser._summary("نمایش ردیف ١٠٠ تا ١٤٥ از ١٤٥ ردیف", 2, 45) == 145
    with pytest.raises(ValueError, match="Incomplete CDC page"):
        browser._summary("نمایش ردیف ١٠٠ تا ١٤٥ از ١٤٥ ردیف", 2, 44)


def test_activation_retries_when_initial_markup_has_not_connected():
    from playwright.async_api import TimeoutError

    control = SimpleNamespace(click=AsyncMock())
    selected = SimpleNamespace(
        is_visible=AsyncMock(return_value=False),
        wait_for=AsyncMock(side_effect=[TimeoutError("initial markup is still static"), None]),
    )
    asyncio.run(browser._activate(control, selected))
    assert control.click.await_count == 2
    assert selected.wait_for.await_count == 2


@pytest.mark.parametrize("repeat_last_day", [False, True])
def test_window_downloads_every_page_and_checks_duplicates(monkeypatch, repeat_last_day):
    day = cdc.parse_date("1405-06-01")
    stop = day + timedelta(days=100)
    page_number = 1

    async def next_page():
        nonlocal page_number
        page_number += 1

    async def active_text():
        return str(page_number)

    pager = SimpleNamespace(click=next_page, inner_text=active_text)
    page = SimpleNamespace(locator=Mock(return_value=pager))
    statistics = browser._Statistics(page, cdc.Instrument("X", "", None, None))
    for method in ("_apply", "_page_size", "_verify_dates", "_validate_instrument"):
        monkeypatch.setattr(statistics, method, AsyncMock())
    first = ("نمایش ردیف ١ تا ١٠٠ از ١٠١ ردیف", [["first"]] * 100)
    second = ("نمایش ردیف ١٠٠ تا ١٠١ از ١٠١ ردیف", [["second"]])
    monkeypatch.setattr(statistics, "_visible_table", AsyncMock(side_effect=[first, first, second]))
    download = AsyncMock(side_effect=[
        [(day + timedelta(days=index),) for index in range(100)],
        [(day if repeat_last_day else stop,)],
    ])
    monkeypatch.setattr(statistics, "_download", download)
    import playwright.async_api
    monkeypatch.setattr(playwright.async_api, "expect", lambda _: SimpleNamespace(to_have_text=AsyncMock()))
    if repeat_last_day:
        with pytest.raises(ValueError, match="Duplicate observation"):
            asyncio.run(statistics.window(day, stop))
    else:
        assert len(asyncio.run(statistics.window(day, stop))) == 101
    assert [call.args[0] for call in download.await_args_list] == [first[1], second[1]]


def test_rejected_filter_stops_before_export(monkeypatch):
    submit = Mock()
    submit.click = AsyncMock()
    submit.locator.return_value.inner_text = AsyncMock(return_value="بازه انتخابی نباید بیشتر از 6 ماه باشد.")
    page = SimpleNamespace(locator=Mock(return_value=submit), evaluate=AsyncMock(), wait_for_function=AsyncMock())
    statistics = browser._Statistics(page, cdc.Instrument("X", "فلز", 1, "kg"))
    monkeypatch.setattr(statistics, "_set_date", AsyncMock())
    monkeypatch.setattr(statistics, "_verify_dates", AsyncMock())
    with pytest.raises(ValueError, match="rejected"):
        asyncio.run(statistics.window(cdc.parse_date("1405-01-01"), cdc.parse_date("1405-09-30")))
    submit.click.assert_awaited_once()


def test_identical_empty_table_requires_a_fresh_acknowledged_filter(monkeypatch):
    statistics = browser._Statistics(None, cdc.Instrument("X", "فلز", 1, "kg"))
    start, end, reference = map(cdc.parse_date, ("1404-01-01", "1404-01-02", "1405-09-30"))
    statistics.reference_days = [reference]
    submit = AsyncMock(side_effect=[False, True, True])
    monkeypatch.setattr(statistics, "_submit", submit)
    monkeypatch.setattr(statistics, "_visible_table", AsyncMock(side_effect=[
        (None, []), ("total", [display_rows()[0]]), (None, []),
    ]))
    monkeypatch.setattr(statistics, "_validate_instrument", AsyncMock())
    download = AsyncMock()
    monkeypatch.setattr(statistics, "_download", download)
    assert asyncio.run(statistics.window(start, end)) == []
    assert [call.args for call in submit.await_args_list] == [(start, end), (reference, reference), (start, end)]
    download.assert_not_called()
