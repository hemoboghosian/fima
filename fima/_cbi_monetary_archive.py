"""Validated CBI monetary snapshots without a network or cache dependency."""
import csv
from decimal import Decimal
import hashlib
from importlib.resources import files
import io
import json
from pathlib import Path

import pandas as pd

from . import _cbi_monetary as m

_STOCKS = m._COLUMNS[1:]


def bounds(start, end):
    start = m._period(start) if start is not None else None
    end = m._period(end) if end is not None else None
    if start and end and start > end:
        raise ValueError("start_period must not be after end_period")
    return start, end


def archive_evidence(meta):
    return {p: {"Historical": item, "Workbooks": []} for p, item in meta.items()}


def read_archive(directory=None):
    root = files("fima").joinpath("data") if directory is None else Path(directory)
    path_csv = root.joinpath("cbi_monetary.csv")
    if directory is None and not path_csv.is_file():
        raise RuntimeError("No verified redistributable CBI monetary archive is packaged. "
                           "Supply source_dir pointing to your official CBI .xls reports.")
    raw = path_csv.read_bytes()
    meta = json.loads(root.joinpath("cbi_monetary.json").read_text(encoding="utf-8"))
    permission = meta.get("RedistributionPermission") or {}
    if (meta["SHA256"] != hashlib.sha256(raw).hexdigest() or meta["Unit"] != "TrillionRials"
            or (directory is None and (permission.get("Status") != "Granted" or not permission.get("Reference")))):
        raise ValueError("Invalid CBI monetary archive hash, unit, or permission")
    table = csv.DictReader(io.StringIO(raw.decode("utf-8")))
    if table.fieldnames != m._COLUMNS:
        raise ValueError("Invalid CBI monetary archive columns")
    data = {}
    for row in table:
        period = m._period(row["JalaliMonth"])
        if period in data or (data and period <= next(reversed(data))):
            raise ValueError("Duplicate or unordered CBI archive periods")
        values = {k: Decimal(row[k]) for k in _STOCKS}
        if any(not v.is_finite() or v < 0 for v in values.values()):
            raise ValueError(f"{period}: invalid CBI monetary archive stock")
        # Precision comes from the normalized decimal representation of each stock.
        tolerance = sum(Decimal(1).scaleb(v.as_tuple().exponent) for v in values.values()) / 2
        if abs(values["Liquidity"] - values["Money"] - values["QuasiMoney"]) > tolerance:
            raise ValueError(f"{period}: invalid CBI archive M2 identity")
        data[period] = values
    if not data or data.keys() != meta["Observations"].keys():
        raise ValueError("CBI monetary archive and provenance periods disagree")
    return data, meta["Observations"]


def frame(start, end, data, evidence, revisions, archive_end,
          status="NotChecked", message=None, checked=None):
    bound_start, bound_end = start or min(data), end or max(data)
    periods = [p for p in sorted(data) if bound_start <= p <= bound_end]
    result = pd.DataFrame([[p, *(float(data[p][k]) for k in _STOCKS)] for p in periods],
                          columns=m._COLUMNS)
    result = result.astype({"JalaliMonth": "string", **dict.fromkeys(_STOCKS, "float64")})
    first = int(bound_start[:4]) * 12 + int(bound_start[5:]) - 1
    last = int(bound_end[:4]) * 12 + int(bound_end[5:]) - 1
    missing = [p for n in range(first, last + 1)
               if (p := f"{n // 12:04d}-{n % 12 + 1:02d}") not in data]
    result.attrs.update(Calendar="Jalali", Currency="IRR", Unit="TrillionRials",
                        StockTiming="PeriodEnd", Frequency="Mixed",
                        SourceMode="Hybrid" if any(item["Workbooks"] for item in evidence.values()) else "HistoricalArchive",
                        SourceCoverageStart=min(data), SourceCoverageEnd=max(data), ArchiveCoverageEnd=archive_end,
                        CoverageStart=periods[0] if periods else None, CoverageEnd=periods[-1] if periods else None,
                        RequestedStart=start, RequestedEnd=end, CoverageComplete=bool(periods) and not missing,
                        MissingPeriods=missing, UpdateStatus=status, UpdateError=message, LastCheckedAt=checked,
                        Provenance={p: evidence[p] for p in periods}, RevisionConflicts=revisions)
    return result


def load(start=None, end=None, *, directory=None):
    """Read only the historical snapshot. A directory is for private validation."""
    start, end = bounds(start, end)
    data, meta = read_archive(directory)
    return frame(start, end, data, archive_evidence(meta), [], max(data))
