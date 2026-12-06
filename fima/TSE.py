"""Daily reports from the Tehran Stock Exchange Database."""

from datetime import date
from decimal import Decimal
from math import isfinite
import re
from typing import Literal

import jdatetime as jd
import pandas as pd
import requests

from ._data import jalali_date, text_or_na

__all__ = [
    "get_market_trading",
    "get_market_liquidity",
    "get_market_size",
    "get_index_history",
    "get_industries",
    "get_industry_trading",
    "get_instruments",
    "get_instrument_trading",
    "get_regions",
    "get_regional_trading",
]

_BASE = "https://webgw.tse.ir/cms/TSD/api/v1/"
_ORDINARY = "بازار اول و دوم (خرد)"
_STOCKS = "بازار سهام و حق تقدم/سهام"
_MARKET_SEGMENTS = {
    "ordinary": (_ORDINARY, (265, 264, 266)),
    "block": ("بازار اول و دوم (بلوک)", (268, 269, 267)),
    "tal": ("معاملات مرحلۀ پایانی (TAL)", (271, 270, 272)),
    "major_off_hours": ("بازار اول و دوم (عمده و خارج از ساعت)", (274, 273, 275)),
    "all": ("کل سهام", (261, 263, 262)),
}
_TRADE_COLUMNS = ("TradeValue", "TradeVolume", "TradeCount")
_TRADE_LABELS = ("ارزش", "حجم", "تعداد")
_REGION_COLUMNS = ("BuyValue", "SellValue", "BuyVolume", "SellVolume", "BuyCount", "SellCount")
_REGION_LABELS = ("ارزش خرید", "ارزش فروش", "حجم خرید", "حجم فروش", "تعداد خرید", "تعداد فروش")
_REGION_FORMS = (2171, 2172, 2169, 2170, 2173, 2174)
_INDUSTRY_FORMS = (324, 325, 326)
_INSTRUMENT_FORMS = (399, 400, 401)
_INDEX_FORMS = {
    "شاخص کل": 432,
    "شاخص کل (هم وزن)": 438,
    "شاخص قیمت": 437,
    "شاخص قیمت (هم وزن)": 441,
    "شاخص آزاد شناور": 434,
    "شاخص بازار اول": 429,
    "شاخص بازار دوم": 436,
    "شاخص صنعت": 435,
    "شاخص مالی": 440,
    "شاخص 30 شرکت بزرگ": 431,
    "شاخص قیمت 50 شرکت": 439,
    "شاخص 50 شرکت فعال‌تر": 430,
}


def _json(path, *, params=None, payload=None):
    kwargs = {"timeout": (8, 40), "allow_redirects": False}
    if payload is None:
        response = requests.get(_BASE + path, params=params, **kwargs)
    else:
        response = requests.post(_BASE + path, json=payload, **kwargs)
    response.raise_for_status()
    if 300 <= response.status_code < 400:
        raise requests.HTTPError(f"TSE Database redirected {path}.", response=response)
    try:
        return response.json(parse_float=Decimal)
    except ValueError as exc:
        raise ValueError(f"TSE Database returned invalid JSON for {path}.") from exc


def _gregorian(value, parameter):
    text = text_or_na(value) if isinstance(value, str) else None
    if not isinstance(text, str) or not re.fullmatch(r"[0-9]{4}([/-])[0-9]{2}\1[0-9]{2}", text):
        raise ValueError(f"{parameter} must be a Jalali date in YYYY-MM-DD format.")
    try:
        return jd.date(*map(int, re.split("[/-]", text))).togregorian()
    except ValueError as exc:
        raise ValueError(f"{parameter} is not a valid Jalali date.") from exc


def _bounds(start_date, end_date) -> tuple[date, date]:
    start = _gregorian(start_date, "start_date")
    end = _gregorian(end_date, "end_date")
    if start > end:
        raise ValueError("start_date must be on or before end_date.")
    return start, end


def _choices(kind, form, columns):
    rows = _json("Public/TSDBaseCollection/fa", params={"ExSeriesTypeId": kind, "FormId": form})
    if not isinstance(rows, list):
        raise ValueError(f"TSE Database returned an invalid {kind} selector list.")
    choices = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError(f"TSE Database returned an invalid {kind} selector.")
        code, name = row.get("value"), row.get("label")
        # The provider sends IDs as JSON strings. A numeric response could already have lost zeros.
        if not isinstance(code, str) or not code.strip() or not isinstance(name, str) or not name.strip():
            raise ValueError(f"TSE Database returned an invalid {kind} code or name.")
        if code in choices:
            raise ValueError(f"TSE Database returned a duplicate {kind} code {code!r}.")
        choices[code] = name
    return pd.DataFrame(list(choices.items()), columns=columns, dtype="string")


def _report_specs(prefix, forms, columns, labels):
    return [(form, column, f"{prefix}/{label}") for form, column, label in zip(forms, columns, labels)]


def _point(observation, start, end, *, integral):
    if not isinstance(observation, list) or len(observation) != 2:
        raise ValueError("TSE Database returned an invalid daily observation.")
    raw_date, raw_value = observation
    if not isinstance(raw_date, str) or not re.fullmatch(r"[0-9]{4}/[0-9]{2}/[0-9]{2}", raw_date):
        raise ValueError("TSE Database returned an invalid daily date.")
    jdate = jalali_date(raw_date)
    gdate = jd.date(*map(int, jdate.split("-"))).togregorian()
    if not start <= gdate <= end:
        raise ValueError(f"TSE Database returned a date outside the requested range: {jdate}.")
    if raw_value is None:
        return jdate, None
    if type(raw_value) not in (int, Decimal) or not Decimal(raw_value).is_finite():
        raise ValueError(f"TSE Database returned a nonnumeric observation for {jdate}.")
    if integral:
        if raw_value != int(raw_value) or not 0 <= raw_value <= 2**63 - 1:
            raise ValueError(f"TSE Database returned an invalid integer observation for {jdate}.")
        return jdate, int(raw_value)
    value = float(raw_value)
    if not isfinite(value):
        raise ValueError(f"TSE Database returned an invalid index level for {jdate}.")
    return jdate, value


def _daily(specs, start, end, *, code=None, label=None, integral=True):
    payload = {
        "period": "day",
        "extradatas": [{"formId": form, "itemId": None if code is None else [code]} for form, _, _ in specs],
        "from": start.isoformat(),
        "to": end.isoformat(),
    }
    chart = _json("Visit/DynamicTSD", payload=payload)
    if not isinstance(chart, list):
        raise ValueError("TSE Database returned an invalid chart response.")
    columns = {name if label is None else f"{name}_{label}": column for _, column, name in specs}
    measurements = {column: {} for column in columns.values()}
    seen = set()
    for series in chart:
        if not isinstance(series, dict) or not isinstance(series.get("name"), str):
            raise ValueError("TSE Database returned an invalid series.")
        name, points = series["name"], series.get("data")
        if name not in columns or name in seen or not isinstance(points, list):
            raise ValueError(f"TSE Database returned an unexpected or duplicate series: {name!r}.")
        seen.add(name)
        values = measurements[columns[name]]
        for observation in points:
            jdate, value = _point(observation, start, end, integral=integral)
            if jdate in values:
                raise ValueError(f"TSE Database returned a duplicate observation for {name!r} on {jdate}.")
            values[jdate] = value

    # The table counts observations across metrics. Its first page detects chart truncation
    # without fetching the entire paginated table for long histories.
    table = _json("Visit/TableTSD", payload={**payload, "pageNumber": 1, "pageSize": 1})
    total = table.get("totalCount") if isinstance(table, dict) else None
    if type(total) is not int or total < 0:
        raise ValueError("TSE Database returned invalid table pagination metadata.")
    items = table.get("items")
    if table.get("pageNumber") != 1 or not isinstance(items, list) or len(items) != min(total, 1):
        raise ValueError("TSE Database returned an invalid first page of the table.")
    if total != sum(map(len, measurements.values())):
        raise ValueError("TSE Database chart and table counts differ. The history could be incomplete.")

    dates = sorted({day for values in measurements.values() for day in values})
    return pd.DataFrame({
        "JalaliDate": pd.array(dates, dtype="string"),
        "GregorianDate": pd.array(
            [jd.date(*map(int, day.split("-"))).togregorian() for day in dates], dtype="datetime64[ns]"
        ),
        **{
            column: pd.array([values.get(day) for day in dates], dtype="Int64" if integral else "Float64")
            for column, values in measurements.items()
        },
    })


def _dimension_daily(code, start_date, end_date, choices, specs):
    start, end = _bounds(start_date, end_date)
    if not isinstance(code, str) or not code or code != code.strip():
        raise ValueError("Use an exact code string from the corresponding TSE selector function.")
    options = choices()
    code_column, name_column = options.columns
    matches = options.loc[options[code_column].eq(code), name_column]
    if matches.empty:
        raise ValueError(f"Unknown TSE Database {code_column}: {code!r}.")
    label = matches.iloc[0]
    if options[name_column].eq(label).sum() != 1:
        raise ValueError(f"TSE Database cannot distinguish codes for {label!r} in the chart response.")
    result = _daily(specs, start, end, code=code, label=label)
    result.insert(2, code_column, pd.array([code] * len(result), dtype="string"))
    result.insert(3, name_column, pd.array([label] * len(result), dtype="string"))
    return result


def get_market_trading(
    start_date: str, end_date: str, *,
    segment: Literal["ordinary", "block", "tal", "major_off_hours", "all"] = "ordinary",
) -> pd.DataFrame:
    """Get daily TSE stock trading totals for a first/second-market segment.

    Pass inclusive Jalali start_date and end_date as YYYY-MM-DD. Select segment
    ordinary, block, tal (Trading at Last), major_off_hours, or all (all stocks).
    Returns JalaliDate, GregorianDate, TradeValue (IRR), TradeVolume (shares)
    and TradeCount (executions). The exchange publishes the all-stocks totals.
    Invalid input or inconsistent data raises ValueError. HTTP errors propagate.
    """
    if not isinstance(segment, str) or segment not in _MARKET_SEGMENTS:
        raise ValueError(f"segment must be one of {', '.join(_MARKET_SEGMENTS)}.")
    start, end = _bounds(start_date, end_date)
    label, forms = _MARKET_SEGMENTS[segment]
    specs = _report_specs(f"آمار معاملات/بازارها/{_STOCKS}/{label}", forms, _TRADE_COLUMNS, _TRADE_LABELS)
    return _daily(specs, start, end)


def get_market_liquidity(start_date: str, end_date: str) -> pd.DataFrame:
    """Get daily individual and institutional traded values for ordinary TSE stocks.

    Pass inclusive Jalali start_date and end_date as YYYY-MM-DD. The result has
    JalaliDate, GregorianDate and Individual/Institutional BuyValue, SellValue
    and NetBuyValue columns, all in IRR. Net buy value is gross buy minus gross
    sell when both are available. Invalid input or data raises ValueError.
    HTTP errors propagate.
    """
    start, end = _bounds(start_date, end_date)
    prefix = f"جریان نقدینگی/بازارها/{_STOCKS}/{_ORDINARY}"
    specs = [
        (1721, "IndividualBuyValue", f"{prefix}/حقیقی/ارزش خرید"),
        (1722, "IndividualSellValue", f"{prefix}/حقیقی/ارزش فروش"),
        (1715, "InstitutionalBuyValue", f"{prefix}/حقوقی/ارزش خرید"),
        (1716, "InstitutionalSellValue", f"{prefix}/حقوقی/ارزش فروش"),
    ]
    result = _daily(specs, start, end)
    result["IndividualNetBuyValue"] = result["IndividualBuyValue"] - result["IndividualSellValue"]
    result["InstitutionalNetBuyValue"] = result["InstitutionalBuyValue"] - result["InstitutionalSellValue"]
    return result


def get_market_size(start_date: str, end_date: str) -> pd.DataFrame:
    """Get the TSE stock market's daily size series.

    Pass inclusive Jalali start_date and end_date as YYYY-MM-DD. The result has
    JalaliDate, GregorianDate, SymbolCount (symbols), ShareCount (shares)
    and MarketCapitalization (IRR). Invalid input or data raises ValueError.
    HTTP errors propagate.
    """
    start, end = _bounds(start_date, end_date)
    specs = [
        (2346, "SymbolCount", "تعداد نماد / بازار سهام / بازارها / اندازه بازار"),
        (2347, "ShareCount", "تعداد سهام / بازار سهام / بازارها / اندازه بازار"),
        (2348, "MarketCapitalization", "ارزش بازار / بازار سهام / بازارها / اندازه بازار"),
    ]
    return _daily(specs, start, end)


def get_index_history(index: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Get daily levels for one TSE Database index, such as شاخص کل.

    Pass the Persian index name and inclusive Jalali start_date and end_date
    as YYYY-MM-DD. Returns JalaliDate, GregorianDate, IndexName and IndexLevel
    (index points). Invalid input or data raises ValueError. HTTP errors propagate.
    """
    if not isinstance(index, str) or index not in _INDEX_FORMS:
        raise ValueError(f"index must be one of {', '.join(_INDEX_FORMS)}.")
    start, end = _bounds(start_date, end_date)
    result = _daily([(_INDEX_FORMS[index], "IndexLevel", f"شاخص‌ها/{index}")], start, end, integral=False)
    result.insert(2, "IndexName", pd.array([index] * len(result), dtype="string"))
    return result


def get_industries() -> pd.DataFrame:
    """List industry selectors for ordinary stock trading statistics.

    Returns IndustryCode and IndustryName as strings. Invalid provider data
    raises ValueError. HTTP errors propagate.
    """
    return _choices("Industry", _INDUSTRY_FORMS[0], ("IndustryCode", "IndustryName"))


def get_industry_trading(industry_code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Get daily ordinary TSE stock trades for one industry.

    Use industry_code from get_industries() and inclusive Jalali start_date
    and end_date as YYYY-MM-DD. Returns JalaliDate, GregorianDate, IndustryCode,
    IndustryName, TradeValue (IRR), TradeVolume (shares), TradeCount (executions).
    Invalid input or data raises ValueError. HTTP errors propagate.
    """
    specs = _report_specs(f"آمار معاملات/صنایع/{_STOCKS}/{_ORDINARY}",
                          _INDUSTRY_FORMS, _TRADE_COLUMNS, _TRADE_LABELS)
    return _dimension_daily(industry_code, start_date, end_date, get_industries, specs)


def get_instruments() -> pd.DataFrame:
    """List instrument selectors for the ordinary shares and rights report.

    Returns exact InstrumentCode strings and source Ticker labels. The list
    reflects the report's historical selectors. Invalid data raises ValueError.
    HTTP errors propagate.
    """
    return _choices("Instrument", _INSTRUMENT_FORMS[0], ("InstrumentCode", "Ticker"))


def get_instrument_trading(instrument_code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Get ordinary TSE trading statistics for one share or rights instrument.

    Use instrument_code from get_instruments() and inclusive Jalali start_date
    and end_date as YYYY-MM-DD. Returns JalaliDate, GregorianDate, InstrumentCode,
    Ticker, TradeValue (IRR), TradeVolume (share or rights units) and TradeCount
    (executions). Invalid input or data raises ValueError. HTTP errors propagate.
    """
    specs = _report_specs(f"آمار معاملات/نمادها/بازار سهام و حق تقدم/{_ORDINARY}",
                          _INSTRUMENT_FORMS, _TRADE_COLUMNS, _TRADE_LABELS)
    return _dimension_daily(instrument_code, start_date, end_date, get_instruments, specs)


def get_regions() -> pd.DataFrame:
    """List region and channel selectors for regional stock trading statistics.

    Returns RegionCode and RegionName as strings, including source categories
    such as online trading. Invalid data raises ValueError. HTTP errors propagate.
    """
    return _choices("City", _REGION_FORMS[0], ("RegionCode", "RegionName"))


def get_regional_trading(region_code: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Get daily TSE stock buy and sell statistics for one regional selector.

    Use region_code from get_regions() and inclusive Jalali start_date and
    end_date as YYYY-MM-DD. Returns JalaliDate, GregorianDate, RegionCode,
    RegionName, BuyValue and SellValue (IRR), BuyVolume and SellVolume (shares),
    BuyCount and SellCount (executions). Invalid input or data raises ValueError.
    HTTP errors propagate.
    """
    specs = _report_specs(f"آمار معاملات/مناطق/{_STOCKS}", _REGION_FORMS, _REGION_COLUMNS, _REGION_LABELS)
    return _dimension_daily(region_code, start_date, end_date, get_regions, specs)
