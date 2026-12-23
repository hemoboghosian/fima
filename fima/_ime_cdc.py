"""Catalog, workbook validation and public frames for the IME CDC market."""
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
import re
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from bs4 import BeautifulSoup
import jdatetime as jd
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
import pandas as pd
import requests


CATALOG_URL = "https://ime.co.ir/CDCsymbols.html"
STATISTICS_URL = "https://cdc.ime.co.ir/Main/TransactionStatistics"
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
CATALOG_COLUMNS = ("Symbol", "InstrumentName", "CertificateSize", "CertificateSizeUnit")
PRICE_COLUMNS = ("OpeningPrice", "LastPrice", "LowPrice", "HighPrice",
                 "YesterdayPrice", "ClosingPrice")
HISTORY_COLUMNS = (
    "Symbol", "JalaliDate", "GregorianDate", *PRICE_COLUMNS,
    "ClosingPricePercentageChange", "TradeVolume", "TradeValue",
    "PriceCurrency", "PriceUnit", "VolumeUnit", "CertificateSize", "CertificateSizeUnit",
)
CATALOG_HEADER = ("دارایی پایه", "نام انبار", "نماد معاملاتی", "واحد", "تاریخ سررسید",
                  "ساعت و روزهای معاملاتی", "نحوه انجام معامله")
WORKBOOK_HEADER = ("تاریخ", "اولین", "آخرین", "ارزش", "کمترین", "بیشترین",
                   "قیمت پایانی روز قبل", "قیمت پایانی", "درصد تغییر", "حجم")
TABLE_HEADER = ("تاریخ", "اولین", "آخرین", "حجم", "کمترین", "بیشترین", "قیمت پایانی", "ارزش")
UNIT_NAMES = {"گرم": "g", "کیلوگرم": "kg", "خودرو": "vehicle"}
GOLD_COIN_CHANGE = jd.date(1405, 9, 14)


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    size: float | None
    unit: str | None


def _catalog_size(text):
    normalized = text.translate(DIGITS)
    if normalized == "هر هزار گواهی معادل یک سکه":
        return 0.001, "coin"
    match = re.fullmatch(r"(?:هر گواهی سپرده )?([0-9]+(?:\.[0-9]+)?) (گرم|کیلوگرم|خودرو)", normalized)
    if match:
        return float(match[1]), UNIT_NAMES[match[2]]
    return None, None


def parse_catalog(content):
    html = BeautifulSoup(content, "lxml")
    for table in html.find_all("table"):
        rows = [tuple(cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"], recursive=False))
                for row in table.find_all("tr")]
        if not rows or rows[0] != CATALOG_HEADER:
            continue
        instruments = {}
        for row in rows[1:]:
            if len(row) != len(CATALOG_HEADER) or row[4] != "ندارد" or row[6] != "پیوسته":
                continue
            name, _, symbol, specification, *_ = row
            if not name or not symbol or any(char.isspace() for char in symbol) or symbol in instruments:
                raise ValueError(f"Missing, invalid or repeated CDC catalog symbol: {symbol!r}")
            instruments[symbol] = Instrument(symbol, name, *_catalog_size(specification))
        if instruments:
            return instruments
    raise ValueError("The IME CDC catalog table is missing or empty")


def fetch_catalog():
    try:
        response = requests.get(CATALOG_URL, timeout=(10, 25))
        response.raise_for_status()
        return parse_catalog(response.content)
    except (requests.RequestException, ValueError) as exc:
        raise RuntimeError(f"Could not read the official IME CDC catalog: {exc}") from exc


def catalog_frame(instruments):
    result = pd.DataFrame(
        [(item.symbol, item.name, item.size, item.unit) for item in instruments.values()],
        columns=CATALOG_COLUMNS,
    ).astype({"Symbol": "string", "InstrumentName": "string", "CertificateSize": "Float64",
              "CertificateSizeUnit": "string"})
    result.attrs["source"] = CATALOG_URL
    return result


def parse_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}([-\/])[0-9]{2}\1[0-9]{2}", value):
        raise ValueError("Expected a Jalali date in YYYY-MM-DD or YYYY/MM/DD format")
    return jd.date.fromisoformat(value.replace("/", "-"))


def date_windows(start, end):
    # 175 days stays within six calendar months regardless of month lengths.
    while True:
        stop = start + timedelta(days=min((end - start).days, 174))
        yield start, stop
        if stop == end:
            return
        start = stop + timedelta(days=1)


def _number(value, *, percent=False):
    text = str(value).strip().translate(DIGITS).replace(",", "").replace("٬", "").replace("٫", ".")
    if percent:
        text = text.removesuffix("%").removesuffix("٪")
    if not re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", text):
        raise ValueError(f"Invalid CDC financial value: {value!r}")
    number = Decimal(text)
    if percent:
        return number
    if number < 0 or number != int(number):
        raise ValueError(f"Expected a nonnegative whole rial or certificate count: {value!r}")
    return int(number)


def _workbook_rows(path):
    # Playwright's temporary downloads use extensionless filenames.
    with path.open("rb") as stream:
        workbook = load_workbook(stream, read_only=True, data_only=True)
        try:
            if workbook.sheetnames != ["Report"]:
                raise ValueError("Unexpected CDC workbook sheets")
            rows = iter(workbook["Report"].values)
            if next(rows, None) != WORKBOOK_HEADER:
                raise ValueError("Unexpected CDC workbook columns")
            return list(rows)
        finally:
            workbook.close()


def compare_export(path: Path, displayed, start, end):
    """Return only rows with a corresponding date and financial values in the UI."""
    try:
        exported = _workbook_rows(path)
    except (OSError, KeyError, BadZipFile, ParseError, InvalidFileException) as exc:
        raise ValueError("Could not read the complete CDC XLSX export") from exc
    if not exported or len(exported) != len(displayed):
        raise ValueError(f"Incomplete or stale XLSX export ({len(exported)} of {len(displayed)} rows)")
    verified = []
    for cells, row in zip(displayed, exported):
        if len(cells) != 9 or len(row) != 10:
            raise ValueError("Unexpected CDC row layout")
        day = parse_date(row[0])
        first, last, value, low, high, previous, close = map(_number, row[1:8])
        change = _number(row[8], percent=True)
        volume = _number(row[9])
        screen_day = parse_date(cells[0].translate(DIGITS))
        screen_values = tuple(map(_number, (*cells[1:6], cells[8])))
        if (day != screen_day or screen_values != (first, last, volume, low, high, value)
                or _number(cells[7]) != close
                or abs(_number(cells[6], percent=True) - change) > Decimal("0.005")):
            raise ValueError(f"Stale CDC export: worksheet values differ from the displayed row for {screen_day.isoformat()}")
        if not start <= day <= end:
            raise ValueError(f"CDC statistics contain a date outside the requested interval: {day.isoformat()}")
        verified.append((day, first, last, low, high, previous, close, float(change), volume, value))
    return verified


def export_id(filename):
    match = re.fullmatch(r"MainTransactionStatistics-([0-9]+)-[0-9]{8}\.xlsx", filename)
    if not match:
        raise ValueError(f"Unexpected CDC export filename: {filename!r}")
    return match[1]


def _observation_size(instrument, day):
    if instrument.symbol == "GoldCoin":
        return (0.001 if day >= GOLD_COIN_CHANGE else 1.0), "coin"
    # These amounts are also documented in the launch terms. Other catalog
    # amounts describe today's instrument and have no verified historical series.
    return {"GoldBar": (0.1, "g"), "SilverBar": (1.0, "g"), "CopperCthd": (1.0, "kg")}.get(
        instrument.symbol, (None, None)
    )


def history_frame(instrument, observations):
    data = [
        (instrument.symbol, day.isoformat(), day.togregorian(), *values,
         "IRR", "certificate", "certificate", *_observation_size(instrument, day))
        for day, *values in sorted(observations)
    ]
    frame = pd.DataFrame(data, columns=HISTORY_COLUMNS).astype({
        **dict.fromkeys(("Symbol", "JalaliDate", "PriceCurrency", "PriceUnit", "VolumeUnit",
                         "CertificateSizeUnit"), "string"),
        **dict.fromkeys((*PRICE_COLUMNS, "TradeVolume", "TradeValue"), "Int64"),
        "ClosingPricePercentageChange": "Float64", "CertificateSize": "Float64",
    })
    frame["GregorianDate"] = pd.to_datetime(frame["GregorianDate"]).astype("datetime64[ns]")
    frame.attrs.update({"source": STATISTICS_URL, "catalog_source": CATALOG_URL,
                        "current_certificate_size": instrument.size,
                        "current_certificate_size_unit": instrument.unit})
    return frame
