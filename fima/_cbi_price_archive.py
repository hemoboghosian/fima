"""Read the verified offline CBI headline price-index archives."""
import csv
import hashlib
from importlib.resources import files
import io
import json
from math import isfinite

import pandas as pd

from ._cbi_monetary import _period


_COLUMNS = ["JalaliMonth", "IndexLevel", "MonthOverMonthPct", "YearOverYearPct",
            "YearToDateAveragePct", "Trailing12MonthAveragePct"]


def _read_archive(kind):
    root = files("fima").joinpath("data")
    series = kind.upper()
    try:
        raw = root.joinpath(f"cbi_{kind}.csv").read_bytes()
        meta = json.loads(root.joinpath(f"cbi_{kind}.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError(f"The bundled CBI {series} archive is missing") from exc
    if meta.get("SHA256") != hashlib.sha256(raw).hexdigest():
        raise ValueError(f"Invalid CBI {series} archive checksum")
    if (meta.get("Series"), meta.get("Unit"), meta.get("BaseYear"), meta.get("BaseValue")) != (
            series, "IndexPoints", 1400, 100):
        raise ValueError(f"Invalid CBI {series} archive series, unit or base year")

    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    if next(reader, None) != _COLUMNS:
        raise ValueError(f"Invalid CBI {series} archive columns")
    data = {}
    for row in reader:
        if len(row) != len(_COLUMNS):
            raise ValueError(f"Invalid CBI {series} archive row length")
        period = _period(row[0])
        if data and period <= next(reversed(data)):
            raise ValueError(f"Duplicate or unordered CBI {series} archive periods")
        values = tuple(float(value) if value else None for value in row[1:])
        if (values[0] is None or values[0] <= 0 or
                any(value is not None and not isfinite(value) for value in values)):
            raise ValueError(f"{period}: invalid CBI {series} archive value")
        data[period] = values
    if not data or data.keys() != meta["Observations"].keys():
        raise ValueError(f"CBI {series} archive and provenance periods disagree")
    if any(entry["Source"] not in meta["Sources"] for entry in meta["Observations"].values()):
        raise ValueError(f"Invalid CBI {series} archive provenance source")
    return data, meta


def _month_number(period):
    return int(period[:4]) * 12 + int(period[5:]) - 1


def load(kind, start_period, end_period):
    start = _period(start_period) if start_period is not None else None
    end = _period(end_period) if end_period is not None else None
    if start and end and start > end:
        raise ValueError("start_period must not be after end_period")
    data, meta = _read_archive(kind)
    source_start, source_end = next(iter(data)), next(reversed(data))
    lower, upper = start or source_start, end or source_end
    periods = [period for period in data if lower <= period <= upper]
    missing = [period for n in range(_month_number(lower), _month_number(upper) + 1)
               if (period := f"{n // 12:04d}-{n % 12 + 1:02d}") not in data]
    result = pd.DataFrame.from_records([(p, *data[p]) for p in periods], columns=_COLUMNS)
    result = result.astype({"JalaliMonth": "string", **dict.fromkeys(_COLUMNS[1:], "float64")})

    provenance = {}
    for period in periods:
        entry = meta["Observations"][period]
        provenance[period] = {**meta["Sources"][entry["Source"]], "Page": entry["Page"], "Row": entry["Row"]}
    result.attrs.update({key: meta[key] for key in (
        "Series", "Publisher", "Unit", "RateUnit", "BaseYear", "BaseValue", "CoverageDescription", "Methodology"
    )})
    result.attrs.update(Calendar="Jalali", Frequency="monthly", SourceMode="HistoricalArchive",
                        ArchiveSHA256=meta["SHA256"], RequestedStart=start, RequestedEnd=end,
                        SourceCoverageStart=source_start, SourceCoverageEnd=source_end,
                        ArchiveCoverageEnd=source_end, CoverageStart=periods[0] if periods else None,
                        CoverageEnd=periods[-1] if periods else None, CoverageComplete=bool(periods) and not missing,
                        MissingPeriods=missing, Provenance=provenance, UpdateStatus="NotChecked", LastCheckedAt=None)
    return result
