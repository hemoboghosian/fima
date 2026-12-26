"""Read and validate the bundled CBI production-side quarterly accounts."""
import csv
import hashlib
from importlib.resources import files
import io
import json
import re

import pandas as pd

from ._cbi_monetary import _period


_MEASURES = ("GDP", "GDPExcludingOil", "Agriculture", "OilAndGas", "IndustryAndMining", "Services")
_COLUMNS = ["JalaliQuarter", *(basis + measure for measure in _MEASURES for basis in ("Nominal", "Real"))]


def _quarter(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-Q[1-4]", value):
        raise ValueError("Periods must be Jalali ASCII YYYY-Q1 through YYYY-Q4 strings")
    _period(f"{value[:4]}-01")
    return value


def _quarter_number(period):
    return int(period[:4]) * 4 + int(period[-1]) - 1


def _validate_identities(values, period):
    for basis in ("Nominal", "Real"):
        gdp, non_oil, agriculture, oil, industry, services = (values[basis + key] for key in _MEASURES)
        # Half a billion IRR per rounded term, including GDP. The residual is integral.
        if abs(gdp - agriculture - oil - industry - services) > 2:
            raise ValueError(f"{period}: {basis} GDP does not reconcile with sector value added")
        if abs(gdp - non_oil - oil) > 1:
            raise ValueError(f"{period}: {basis} GDP does not reconcile with GDP excluding oil")


def _read_archive():
    root = files("fima").joinpath("data")
    try:
        raw = root.joinpath("cbi_quarterly_gdp.csv").read_bytes()
        meta = json.loads(root.joinpath("cbi_quarterly_gdp.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError("The bundled CBI quarterly GDP archive is missing") from exc
    if meta.get("SHA256") != hashlib.sha256(raw).hexdigest():
        raise ValueError("Invalid CBI quarterly GDP archive checksum")
    if (meta.get("Series"), meta.get("Unit"), meta.get("ValuationBasis"),
            meta.get("AccountsApproach"), meta.get("RealBaseYear")) != (
            "QuarterlyGDP", "BillionRials", "BasicPrices", "Production", 1400
    ) or meta.get("SeasonallyAdjusted") is not False or meta.get("PriceBasis") != {
            "Nominal": "CurrentPrices", "Real": "ConstantPrices"
    }:
        raise ValueError("Invalid CBI quarterly GDP archive methodology")

    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    if next(reader, None) != _COLUMNS:
        raise ValueError("Invalid CBI quarterly GDP archive columns")
    data = {}
    for row in reader:
        if len(row) != len(_COLUMNS):
            raise ValueError("Invalid CBI quarterly GDP archive row length")
        period = _quarter(row[0])
        if data and period <= next(reversed(data)):
            raise ValueError("Duplicate or unordered CBI quarterly GDP periods")
        values = tuple(int(value) for value in row[1:])
        if any(value <= 0 for value in values):
            raise ValueError(f"{period}: invalid CBI quarterly GDP value")
        _validate_identities(dict(zip(_COLUMNS[1:], values)), period)
        data[period] = values
    if not data or data.keys() != meta["Observations"].keys():
        raise ValueError("CBI quarterly GDP archive and provenance periods disagree")
    return data, meta


def load(start_period, end_period):
    start = _quarter(start_period) if start_period is not None else None
    end = _quarter(end_period) if end_period is not None else None
    if start and end and start > end:
        raise ValueError("start_period must not be after end_period")
    data, meta = _read_archive()
    source_start, source_end = next(iter(data)), next(reversed(data))
    lower, upper = start or source_start, end or source_end
    periods = [period for period in data if lower <= period <= upper]
    missing = [period for n in range(_quarter_number(lower), _quarter_number(upper) + 1)
               if (period := f"{n // 4:04d}-Q{n % 4 + 1}") not in data]
    result = pd.DataFrame.from_records([(p, *data[p]) for p in periods], columns=_COLUMNS)
    result = result.astype({"JalaliQuarter": "string", **dict.fromkeys(_COLUMNS[1:], "int64")})
    result.attrs.update({key: meta[key] for key in (
        "Series", "Publisher", "Country", "Unit", "ValuationBasis", "AccountsApproach", "SeasonallyAdjusted",
        "RealBaseYear", "PriceBasis", "CoverageDescription", "Methodology", "Verification", "SourceDiscrepancies",
    )})
    result.attrs.update(Calendar="Jalali", Currency="IRR", Frequency="quarterly", Measure="QuarterlyFlow",
                        SourceMode="HistoricalArchive", ArchiveSHA256=meta["SHA256"],
                        RequestedStart=start, RequestedEnd=end, SourceCoverageStart=source_start,
                        SourceCoverageEnd=source_end, ArchiveCoverageEnd=source_end,
                        CoverageStart=periods[0] if periods else None, CoverageEnd=periods[-1] if periods else None,
                        CoverageComplete=bool(periods) and not missing, MissingPeriods=missing,
                        Sources=meta["Sources"], Provenance={p: meta["Observations"][p] for p in periods},
                        UpdateStatus="NotChecked", LastCheckedAt=None)
    return result
