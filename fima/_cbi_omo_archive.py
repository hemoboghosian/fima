"""Read and validate the bundled CBI open market operations archive."""
import csv
import hashlib
from importlib.resources import files
import io
import json
from math import isfinite
import re

import jdatetime
import pandas as pd


_COLUMNS = [
    "JalaliDate", "JalaliCatalogDate", "AuctionNumber", "OperationType", "RepoParticipants",
    "SubmittedRepo", "AcceptedRepo", "MaturedRepo", "OutstandingRepo", "RepoMaturityDays",
    "MinimumRepoRate", "MinimumAcceptedRepoRate", "SubmittedOutrightPurchase", "AcceptedOutrightPurchase",
]
_INTS = ("AuctionNumber", "RepoParticipants", "RepoMaturityDays")
_FLOATS = (
    "SubmittedRepo", "AcceptedRepo", "MaturedRepo", "OutstandingRepo", "MinimumRepoRate",
    "MinimumAcceptedRepoRate", "SubmittedOutrightPurchase", "AcceptedOutrightPurchase",
)
_OPTIONAL = ("MinimumAcceptedRepoRate", "SubmittedOutrightPurchase", "AcceptedOutrightPurchase")


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Dates must be Jalali ASCII YYYY-MM-DD strings")
    return jdatetime.date(*map(int, value.split("-")))


def _read_row(row):
    period = row["JalaliDate"]
    _date(period)
    _date(row["JalaliCatalogDate"])
    row.update({name: int(row[name]) for name in _INTS})
    row.update({name: None if name in _OPTIONAL and not row[name] else float(row[name]) for name in _FLOATS})
    if (row["AuctionNumber"] < 1 or row["RepoParticipants"] < 0 or row["RepoMaturityDays"] < 1
            or any(not isfinite(row[name]) or row[name] < 0 for name in _FLOATS if row[name] is not None)
            or row["AcceptedRepo"] > row["SubmittedRepo"]):
        raise ValueError(f"{period}: invalid CBI repo figures or auction identity")
    submitted, accepted = row["SubmittedOutrightPurchase"], row["AcceptedOutrightPurchase"]
    if (submitted is None) != (accepted is None) or (accepted is not None and accepted > submitted):
        raise ValueError(f"{period}: invalid CBI outright purchase figures")
    expected_type = "RepoAndOutrightPurchase" if accepted is not None and accepted > 0 else "Repo"
    if row["OperationType"] != expected_type:
        raise ValueError(f"{period}: invalid CBI operation type")
    return row


def _read_archive():
    root = files("fima").joinpath("data")
    try:
        raw = root.joinpath("cbi_omo.csv").read_bytes()
        meta = json.loads(root.joinpath("cbi_omo.json").read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise RuntimeError("The bundled CBI open market operations archive is missing") from exc
    if meta.get("SHA256") != hashlib.sha256(raw).hexdigest():
        raise ValueError("Invalid CBI open market operations archive checksum")
    if (meta.get("Series"), meta.get("Unit"), meta.get("RateUnit")) != (
            "OpenMarketOperations", "TrillionRials", "PercentagePoints"):
        raise ValueError("Invalid CBI open market operations archive series or units")

    reader = csv.reader(io.StringIO(raw.decode("utf-8")))
    if next(reader, None) != _COLUMNS:
        raise ValueError("Invalid CBI open market operations archive columns")
    data = {}
    for fields in reader:
        if len(fields) != len(_COLUMNS):
            raise ValueError("Invalid CBI open market operations archive row length")
        row = _read_row(dict(zip(_COLUMNS, fields)))
        period = row["JalaliDate"]
        if data:
            previous = next(reversed(data))
            if period <= previous or (period[:4] == previous[:4]
                                      and row["AuctionNumber"] <= data[previous]["AuctionNumber"]):
                raise ValueError("Duplicate or unordered CBI auction dates or numbers")
        data[period] = row
    if not data or data.keys() != meta["Observations"].keys():
        raise ValueError("CBI open market operations archive and provenance dates disagree")
    return data, meta


def load(start_date, end_date):
    start = _date(start_date).isoformat() if start_date is not None else None
    end = _date(end_date).isoformat() if end_date is not None else None
    if start and end and start > end:
        raise ValueError("start_date must not be after end_date")
    data, meta = _read_archive()
    source_start, source_end = next(iter(data)), next(reversed(data))
    lower, upper = start or source_start, end or source_end
    periods = [period for period in data if lower <= period <= upper]
    result = pd.DataFrame.from_records([data[period] for period in periods], columns=_COLUMNS)
    result = result.astype({"JalaliDate": "string", "JalaliCatalogDate": "string", "OperationType": "string",
                            **dict.fromkeys(_INTS, "int64"), **dict.fromkeys(_FLOATS, "float64")})
    result.insert(1, "GregorianDate",
                  pd.to_datetime([_date(period).togregorian() for period in periods]).astype("datetime64[ns]"))
    result.attrs.update({key: meta[key] for key in (
        "Series", "Publisher", "Unit", "RateUnit", "CoverageDescription", "MissingAuctionNumbers",
        "Catalog", "Methodology", "SourceLocator", "SourceDiscrepancies",
    )})
    result.attrs.update(Calendar="Jalali", Currency="IRR", Frequency="Auction",
                        SourceMode="HistoricalArchive", ArchiveSHA256=meta["SHA256"],
                        RequestedStart=start, RequestedEnd=end, SourceCoverageStart=source_start,
                        SourceCoverageEnd=source_end, ArchiveCoverageEnd=source_end,
                        CoverageStart=periods[0] if periods else None, CoverageEnd=periods[-1] if periods else None,
                        CoverageComplete=source_start <= lower <= upper <= source_end
                        and not meta["MissingAuctionNumbers"],
                        Provenance={p: meta["Observations"][p] for p in periods},
                        UpdateStatus="NotChecked", LastCheckedAt=None)
    return result
