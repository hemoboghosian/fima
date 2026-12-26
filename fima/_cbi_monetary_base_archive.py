"""Read and validate the bundled CBI monetary base archive."""
import csv
from decimal import Decimal, InvalidOperation
import hashlib
from importlib.resources import files
import io
import json

import pandas as pd

from ._cbi_monetary import _identity, _period


_STOCKS = ["MonetaryBase", "CurrencyInCirculation", "BankDepositsAtCBI"]
_COLUMNS = ["JalaliMonth", *_STOCKS]


def _read_archive():
    root = files("fima").joinpath("data")
    try:
        raw = root.joinpath("cbi_monetary_base.csv").read_bytes()
        meta = json.loads(root.joinpath("cbi_monetary_base.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError("The bundled CBI monetary base archive is missing") from exc
    if meta.get("SHA256") != hashlib.sha256(raw).hexdigest():
        raise ValueError("Invalid CBI monetary base archive checksum")
    if (meta.get("Series"), meta.get("Unit")) != ("MonetaryBase", "TrillionRials"):
        raise ValueError("Invalid CBI monetary base archive series or unit")

    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    if next(reader, None) != _COLUMNS:
        raise ValueError("Invalid CBI monetary base archive columns")
    data = {}
    for row in reader:
        if len(row) != len(_COLUMNS):
            raise ValueError("Invalid CBI monetary base archive row length")
        period = _period(row[0])
        if data and period <= next(reversed(data)):
            raise ValueError("Duplicate or unordered CBI monetary base periods")
        try:
            stocks = tuple(Decimal(value) for value in row[1:])
        except InvalidOperation as exc:
            raise ValueError(f"{period}: invalid CBI monetary base stock") from exc
        if any(not stock.is_finite() or stock < 0 or stock.as_tuple().exponent != -1 for stock in stocks):
            raise ValueError(f"{period}: invalid CBI monetary base stock")
        _identity(dict(zip(_STOCKS, stocks)), _STOCKS[0], _STOCKS[1:], period)
        data[period] = stocks
    observations = meta["Observations"]
    if not data or data.keys() != observations.keys():
        raise ValueError("CBI monetary base archive and provenance periods disagree")
    if any(not entries or any(entry["ReportPeriod"] not in meta["Sources"] for entry in entries)
           for entries in observations.values()):
        raise ValueError("Invalid CBI monetary base archive provenance source")
    return data, meta


def _month_number(period):
    return int(period[:4]) * 12 + int(period[5:]) - 1


def load(start_period, end_period):
    start = _period(start_period) if start_period is not None else None
    end = _period(end_period) if end_period is not None else None
    if start and end and start > end:
        raise ValueError("start_period must not be after end_period")
    data, meta = _read_archive()
    source_start, source_end = next(iter(data)), next(reversed(data))
    lower, upper = start or source_start, end or source_end
    periods = [period for period in data if lower <= period <= upper]
    missing = [period for n in range(_month_number(lower), _month_number(upper) + 1)
               if (period := f"{n // 12:04d}-{n % 12 + 1:02d}") not in data]
    result = pd.DataFrame.from_records([(p, *data[p]) for p in periods], columns=_COLUMNS)
    result = result.astype({"JalaliMonth": "string", **dict.fromkeys(_STOCKS, "float64")})
    provenance = {
        period: [{**meta["Sources"][entry["ReportPeriod"]], **entry}
                 for entry in meta["Observations"][period]]
        for period in periods
    }
    result.attrs.update({key: meta[key] for key in (
        "Series", "Publisher", "Unit", "CoverageDescription", "Methodology", "SourceDiscrepancies"
    )})
    result.attrs.update(Calendar="Jalali", Currency="IRR", StockTiming="PeriodEnd", Frequency="monthly",
                        SourceMode="HistoricalArchive", ArchiveSHA256=meta["SHA256"],
                        RequestedStart=start, RequestedEnd=end, SourceCoverageStart=source_start,
                        SourceCoverageEnd=source_end, ArchiveCoverageEnd=source_end,
                        CoverageStart=periods[0] if periods else None, CoverageEnd=periods[-1] if periods else None,
                        CoverageComplete=bool(periods) and not missing, MissingPeriods=missing,
                        Provenance=provenance, UpdateStatus="NotChecked", LastCheckedAt=None)
    return result
