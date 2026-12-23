"""Drive the public IME CDC statistics UI and reconcile its page exports."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
import re

from ._ime_cdc import (
    DIGITS, STATISTICS_URL, TABLE_HEADER, compare_export, date_windows, export_id, parse_date,
)


_TIMEOUT = 12_000
_NAVIGATION = 30_000
_PAGE_SIZE = 100
_ARABIC_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_TAB_ALIASES = {
    "GoldBar": "شمش طلای +995",
    "GoldCoin": "تمام سکه بهار آزادی طرح جدید",
    "SilverBar": "شمش نقره 999.9",
    "KMCT9": "وانت کرمان خودرو",
}
_ACTIVE_TAB = "button.pill-tab.active:not(.more-btn)"
_FORM_ERROR = re.compile(r"تاریخ پایان نمی.?تواند|بازه انتخابی نباید")
# An unchanged table can be an unchanged query or a stale result. Observe both
# the table and the page status rather than trusting a successful button click.
_TABLE_STATE = """() => [
    document.querySelector('tbody')?.innerText,
    document.querySelector('.pagination-info')?.innerText,
    document.querySelector('.page-btn.active')?.textContent,
]"""
_SUMMARY = re.compile(r"\s*نمایش ردیف ([0-9]+)\s+تا ([0-9]+)\s+از ([0-9]+)\s+ردیف\s*")
_TABLE_RESULT = """() => {
    const table = document.querySelector('table');
    const rows = [...(table?.tBodies[0]?.rows ?? [])];
    const summary = document.querySelector('.pagination-info')?.innerText ?? null;
    const first = rows[0]?.cells[0];
    const empty = rows.length === 1 && rows[0].cells.length === 1 &&
        first.colSpan === 20 && !first.childElementCount && !first.textContent.trim();
    const data = rows.length && rows.every(row => row.cells.length === 9 &&
        row.cells[0].classList.contains('ganjnameh'));
    if (!(summary === null ? empty : data)) return null;
    return {
        summary,
        headers: [...table.querySelectorAll('thead th')].map(cell => cell.textContent.trim()),
        rows: empty ? [] : rows.map(row => [...row.cells].map(cell => cell.innerText.trim())),
    };
}"""


def _named_buttons(locator, label):
    return locator.filter(has_text=re.compile(rf"^\s*{re.escape(label)}\s*$"))


async def _activate(control, selected):
    from playwright.async_api import TimeoutError

    for attempt in range(2):
        if await selected.is_visible():
            return
        await control.click()
        try:
            await selected.wait_for(timeout=5_000)
            return
        except TimeoutError:
            if attempt:
                raise


def _summary(text, page_number, count):
    match = _SUMMARY.fullmatch((text or "").translate(DIGITS))
    if not match:
        raise ValueError(f"Unrecognized CDC pagination summary: {text!r}")
    first, last, total = map(int, match.groups())
    offset = (page_number - 1) * _PAGE_SIZE
    # IME labels later pages with their zero-based offset, e.g. 100 to 145.
    if (first not in {max(1, offset), offset + 1} or last != min(offset + _PAGE_SIZE, total)
            or count != last - offset or not 1 <= count <= _PAGE_SIZE):
        raise ValueError(f"Incomplete CDC page {page_number}: {count} rows for {text!r}")
    return total


@asynccontextmanager
async def _open_page():
    from playwright.async_api import Error, async_playwright

    async with async_playwright() as playwright:
        for channel in (None, "chrome", "msedge"):
            try:
                browser = await playwright.chromium.launch(channel=channel, timeout=_NAVIGATION)
                break
            except Error as exc:
                cause = exc
        else:
            raise RuntimeError(
                "Could not start the IME CDC browser. Run python -m playwright install chromium "
                "or install Google Chrome or Microsoft Edge."
            ) from cause
        try:
            context = await browser.new_context(accept_downloads=True, viewport={"width": 1800, "height": 920})
            try:
                page = await context.new_page()
                page.set_default_timeout(_TIMEOUT)
                response = await page.goto(STATISTICS_URL, wait_until="domcontentloaded", timeout=_NAVIGATION)
                if response is None or response.status != 200 or page.url.rstrip("/") != STATISTICS_URL:
                    status = response.status if response is not None else "no response"
                    raise ValueError(f"Unexpected CDC statistics document (HTTP {status}, {page.url})")
                await page.locator("tbody tr").first.wait_for()
                # The default gold table is prerendered. A public date control
                # must respond before a month change can be applied by Blazor.
                year = page.locator(".jalali-selects:visible").first.locator("button.grid-dropdown-trigger").first
                calendar = year.locator("..").locator(".grid-dropdown-panel")
                await _activate(year, calendar)
                await calendar.locator("button.grid-dropdown-item.active").click()
                await calendar.wait_for(state="hidden")
                yield page
            finally:
                await context.close()
        finally:
            await browser.close()


class _Statistics:
    def __init__(self, page, instrument):
        self.page = page
        self.label = _TAB_ALIASES.get(instrument.symbol, instrument.name)
        self.identifier = None
        self.reference_days = []
        self.overflow = False

    async def open_instrument(self):
        page = self.page
        categories = page.locator(".commodity-btn:visible")
        active = await page.locator(".commodity-btn.active:visible").inner_text()
        for category in dict.fromkeys((active, *await categories.all_inner_texts())):
            navigation = _named_buttons(categories, category)
            selected = _named_buttons(page.locator(".commodity-btn.active:visible"), category)
            if not await selected.count():
                previous = await page.locator(".table-card-tabs").first.inner_text()
                await _activate(navigation, selected)
                await page.wait_for_function(
                    "(old) => document.querySelector('.table-card-tabs')?.innerText !== old", arg=previous
                )
            tabs = page.locator("button.pill-tab:visible")
            tab = _named_buttons(tabs, self.label)
            if await tab.count():
                await _activate(tab, _named_buttons(page.locator(_ACTIVE_TAB), self.label))
                break
            more = page.locator("button.pill-tab.more-btn:visible")
            if await more.count():
                await more.click()
                menu = page.locator("button.table-more-item:visible")
                await menu.first.wait_for()
                tab = _named_buttons(menu, self.label)
                if await tab.count():
                    await tab.click()
                    self.overflow = True
                    break
                await self._close_overflow()
        else:
            raise ValueError(f"IME CDC statistics has no exact tab for {self.label!r}")
        await self._validate_instrument()
        _, rows = await self._visible_table()
        self.reference_days = [parse_date(row[0].translate(DIGITS)) for row in rows]

    async def _validate_instrument(self):
        if self.overflow:
            more = self.page.locator("button.pill-tab.more-btn.active:visible")
            await more.click()
            await _named_buttons(self.page.locator("button.table-more-item.active"), self.label).wait_for()
            await self._close_overflow()
        else:
            await _named_buttons(self.page.locator(_ACTIVE_TAB), self.label).wait_for()

    async def _close_overflow(self):
        backdrop = self.page.locator(".table-more-backdrop")
        await backdrop.click()
        await backdrop.wait_for(state="hidden")

    async def _set_date(self, index, day):
        from playwright.async_api import expect

        field = self.page.locator(".jalali-selects:visible").nth(index)
        month = field.locator(".jalali-month-select")
        buttons = field.locator("button.grid-dropdown-trigger")
        for part, value in ((0, day.year), (1, day.day)):
            if part and await month.input_value() != str(day.month):
                await month.select_option(str(day.month))
            button = buttons.nth(part)
            exact = re.compile(rf"^\s*{str(value).translate(_ARABIC_DIGITS)}\s*$")
            if (await button.inner_text()).strip().translate(DIGITS) != str(value):
                calendar = button.locator("..").locator(".grid-dropdown-panel")
                await _activate(button, calendar)
                await calendar.locator("button.grid-dropdown-item").filter(has_text=exact).click()
                await expect(button).to_have_text(exact)

    async def _verify_dates(self, start, end):
        for index, day in enumerate((start, end)):
            field = self.page.locator(".jalali-selects:visible").nth(index)
            parts = await field.locator("button.grid-dropdown-trigger").all_inner_texts()
            month = await field.locator(".jalali-month-select").input_value()
            if [part.strip().translate(DIGITS) for part in parts] != [str(day.year), str(day.day)] or month != str(day.month):
                raise ValueError("The CDC date controls differ from the requested interval")

    async def _submit(self, start, end):
        from playwright.async_api import TimeoutError

        page = self.page
        await self._set_date(0, start)
        await self._set_date(1, end)
        await self._verify_dates(start, end)
        prior = await page.evaluate(_TABLE_STATE)
        submit = page.locator("button.btn-apple-primary[type=submit]:visible")
        await submit.click()
        try:
            await page.wait_for_function(
                f"([prior, pattern]) => JSON.stringify(({_TABLE_STATE})()) !== JSON.stringify(prior) "
                "|| new RegExp(pattern).test(document.querySelector('form:has(button[type=submit])')?.innerText)",
                arg=[prior, _FORM_ERROR.pattern], timeout=6_000,
            )
        except TimeoutError:
            return False
        error = _FORM_ERROR.search(await submit.locator("xpath=ancestor::form").inner_text())
        if error:
            raise ValueError("IME rejected the CDC date filter")
        await self._verify_dates(start, end)
        return True

    async def _apply(self, start, end):
        if await self._submit(start, end):
            return
        # A repeat query and two consecutive no-trade windows may render
        # identically. Establish a visibly different, known one-day selection.
        _, rows = await self._visible_table()
        current_dates = [parse_date(row[0].translate(DIGITS)) for row in rows]
        known_inside = [day for day in self.reference_days if start <= day <= end]
        for day in self.reference_days:
            if current_dates == [day] or (start <= day <= end and len(known_inside) < 2):
                continue
            if await self._submit(day, day):
                _, reference = await self._visible_table()
                if (len(reference) == 1 and parse_date(reference[0][0].translate(DIGITS)) == day
                        and await self._submit(start, end)):
                    return
            break
        raise ValueError("Could not verify that IME applied the CDC date filter; the table did not refresh")

    async def _visible_table(self):
        # Read the table and pagination from a single DOM state. Blazor can
        # replace both between separate browser operations after a tab change.
        snapshot = await self.page.wait_for_function(_TABLE_RESULT)
        try:
            result = await snapshot.json_value()
        finally:
            await snapshot.dispose()
        if tuple(result["headers"]) != TABLE_HEADER:
            raise ValueError("Unexpected columns in the official CDC table")
        return result["summary"], result["rows"]

    async def _page_size(self):
        from playwright.async_api import expect

        size = self.page.locator("button.size-btn:visible")
        if (await size.inner_text()).strip().translate(DIGITS) != str(_PAGE_SIZE):
            await size.click()
            option = self.page.locator("button.size-option:visible")
            await _named_buttons(option, "١٠٠").click()
            await expect(size).to_have_text(re.compile(r"١٠٠"))

    async def _download(self, displayed, start, end):
        button = self.page.locator("button.btn-apple-warning:visible")
        async with self.page.expect_download(timeout=_TIMEOUT) as event:
            await button.click()
        download = await event.value
        identifier = export_id(download.suggested_filename)
        if self.identifier is not None and identifier != self.identifier:
            raise ValueError("CDC export identifier changed for the selected instrument")
        path = await asyncio.wait_for(download.path(), _TIMEOUT / 1_000)
        rows = compare_export(Path(path), displayed, start, end)
        self.identifier = identifier
        await download.delete()
        return rows

    async def window(self, start, end):
        from playwright.async_api import expect

        await self._apply(start, end)
        summary, _ = await self._visible_table()
        if summary is None:
            await self._validate_instrument()
            return []
        await self._page_size()
        rows, total, page_number = [], None, 1
        while True:
            await self._validate_instrument()
            await self._verify_dates(start, end)
            active_page = self.page.locator("button.page-btn.active")
            if (await active_page.inner_text()).strip().translate(DIGITS) != str(page_number):
                raise ValueError(f"IME CDC did not show the requested page {page_number}")
            summary, displayed = await self._visible_table()
            reported = _summary(summary, page_number, len(displayed))
            if reported > (end - start).days + 1 or (total is not None and total != reported):
                raise ValueError("Official CDC row count changed or exceeds the requested date range")
            total = reported
            rows.extend(await self._download(displayed, start, end))
            if len(rows) == total:
                if len({row[0] for row in rows}) != total:
                    raise ValueError("Duplicate observation dates in the official CDC pages")
                return rows
            await self.page.locator("button.page-btn:has(.bi-chevron-left)").click()
            page_number += 1
            await expect(active_page).to_have_text(str(page_number).translate(_ARABIC_DIGITS))


async def _retrieve(instrument, start, end):
    from playwright.async_api import Error

    window_start, window_end = start, end
    try:
        async with _open_page() as page:
            reader = _Statistics(page, instrument)
            await reader.open_instrument()
            rows = []
            for window_start, window_end in date_windows(start, end):
                rows.extend(await reader.window(window_start, window_end))
            return rows
    except (Error, asyncio.TimeoutError, AssertionError, ValueError) as exc:
        raise RuntimeError(
            f"IME CDC history for {instrument.symbol}, "
            f"{window_start.isoformat()} through {window_end.isoformat()}: {exc}"
        ) from exc


def retrieve(instrument, start, end):
    # Keep the synchronous API usable from notebooks with an active event loop.
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        running_loop = False
    else:
        running_loop = True
    if running_loop:
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(retrieve, instrument, start, end).result()
    return asyncio.run(_retrieve(instrument, start, end))
