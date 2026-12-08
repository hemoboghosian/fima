"""CBI monetary archive and bounded refresh. The local XLS API is independent."""
import csv
import datetime as dt
from decimal import Decimal
import hashlib
from importlib.resources import files
import io
import json
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
import warnings

from bs4 import BeautifulSoup
import jdatetime
import pandas as pd
import requests

from . import _cbi_monetary as m

_YEAR_INDEX = "https://cbi.ir/category/2692.aspx"
_SEED = {1405: "https://cbi.ir/simplelist/35919.aspx"}
_HOSTS = {"cbi.ir", "www.cbi.ir"}
_XLS = bytes.fromhex("d0cf11e0a1b11ae1")
_DENIAL = re.compile(r"request rejected|requested url was rejected|access denied|verify you are human|"
                     r"too many requests|captcha|attention required|access to this page has been denied", re.I)
_STOCKS = m._COLUMNS[1:]
_LIMIT = 12 * 1024 * 1024
_GAP = 21
_DAY = 86400
_LOCK = threading.Lock()
_completed = None


class Unavailable(RuntimeError):
    def __init__(self, message, retry_at=0):
        super().__init__(message)
        self.retry_at = retry_at


def _url(base, href):
    u = urlsplit(urljoin(base, href))
    if (u.scheme == "https" and u.hostname in _HOSTS and u.port in (None, 443)
            and not (u.username or u.password or u.query)):
        return u._replace(fragment="").geturl()
    return None


def _retry_at(value):
    if not value:
        return 0
    now = time.time()
    try:
        if value.isascii() and value.isdecimal():
            return now + int(value)
        return parsedate_to_datetime(value).timestamp()
    except (ValueError, TypeError, OverflowError):
        return now + _DAY


def _html(raw):
    soup = BeautifulSoup(raw, "html.parser")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    lead = soup.get_text(" ", strip=True)[:1200]
    if _DENIAL.search(title + " " + lead) or "\u062f\u0631\u062e\u0648\u0627\u0633\u062a \u0631\u062f \u0634\u062f" in title:
        raise Unavailable("CBI denied ordinary public access")
    return soup


def _get(session, url):
    """Use a single in-flight request, including redirects, with verified HTTPS."""
    global _completed
    for _ in range(4):
        if not (url := _url(url, url)):
            raise Unavailable("CBI link is not an allowed public HTTPS URL")
        if _completed is not None:
            time.sleep(max(0, _GAP - (time.monotonic() - _completed)))
        try:
            with session.get(url, timeout=(5, 12), stream=True, allow_redirects=False) as response:
                retry_at = _retry_at(response.headers.get("Retry-After"))
                if response.status_code in {401, 403, 407, 429, 451}:
                    raise Unavailable(f"CBI refused the request (HTTP {response.status_code})", retry_at)
                if retry_at > time.time():
                    raise Unavailable("CBI requested a later retry", retry_at)
                if response.is_redirect:
                    url = _url(url, response.headers["Location"])
                    if url is None:
                        raise Unavailable("CBI redirected outside the verified public path")
                    continue
                response.raise_for_status()
                raw = bytearray()
                deadline = time.monotonic() + 20
                for chunk in response.iter_content(chunk_size=65536):
                    raw.extend(chunk)
                    if len(raw) > _LIMIT or time.monotonic() > deadline:
                        raise Unavailable("CBI response exceeded the download size or time limit")
                return bytes(raw), url
        except requests.RequestException as exc:
            detail = f"HTTP {exc.response.status_code}" if exc.response is not None else type(exc).__name__
            raise Unavailable(f"CBI request failed ({detail})") from exc
        finally:
            _completed = time.monotonic()
    raise Unavailable("CBI exceeded the HTTPS redirect limit")


def _links(raw, base):
    scope = _html(raw).select_one("#PrintArea .Content")
    if scope is None:
        raise Unavailable("Unrecognized CBI public catalog layout")
    result = []
    for a in scope.find_all("a", href=True):
        url = _url(base, a["href"].strip())
        if url:
            label = m._text(a.get_text(" ", strip=True))
            result.append((label, url))
    return result


def _unique(items, what):
    unique = set(items)
    if len(unique) != 1:
        raise Unavailable(f"Missing or ambiguous CBI {what} link")
    return unique.pop()


def _download(session, known, archive_end, end):
    # The year page is evidenced by the saved monthly breadcrumb. Discover
    # later year URLs from the parent rather than generating numeric IDs.
    now = jdatetime.date.today()
    year = min(now.year, int(end[:4])) if end else now.year
    year = max(int(archive_end[:4]), year)
    year_url = _SEED.get(year)
    if not year_url:
        raw, base = _get(session, _YEAR_INDEX)
        year_url = _unique([u for label, u in _links(raw, base) if label == str(year)], "year")
    raw, base = _get(session, year_url)
    months = {}
    for label, url in _links(raw, base):
        month = m._MONTHS.get(label)
        if month and re.fullmatch(r"/simplelist/\d+\.aspx", urlsplit(url).path, re.I):
            months.setdefault(f"{year}-{month:02d}", set()).add(url)
    if not months:
        raise Unavailable("No dated CBI monthly releases in the public year catalog")
    eligible = [p for p in months if p <= f"{now.year}-{now.month:02d}"
                and (end is None or p <= end)]
    missing = [p for p in eligible if p not in known]
    if missing:
        period = max(missing)
    elif eligible and max(eligible) > archive_end:
        # Recheck the latest online vintage for revisions even if coverage did not advance.
        period = max(eligible)
    else:
        return None
    raw, base = _get(session, _unique(months[period], "monthly release"))
    excel = _unique([u for label, u in _links(raw, base)
                     if "excel" in label.casefold() or urlsplit(u).path.lower().endswith(".xls")], "Excel")
    raw, base = _get(session, excel)
    if not raw.startswith(_XLS):
        # Also accept an ordinary static XLS download link on the document page.
        download = _unique([u for _, u in _links(raw, base)
                            if urlsplit(u).path.lower().endswith(".xls")], "workbook download")
        raw, base = _get(session, download)
    if not raw.startswith(_XLS):
        _html(raw)  # Reject challenge pages before opening a workbook.
        raise Unavailable("CBI returned no BIFF8 workbook")
    return period, base, raw


def _archive():
    path = os.environ.get("FIMA_CBI_MONETARY_ARCHIVE")
    root = Path(path) if path else files("fima").joinpath("data")
    path_csv = root.joinpath("cbi_monetary.csv")
    if not path_csv.is_file() and not path:
        raise Unavailable("CBI monetary online retrieval is unavailable and no verified "
                          "redistributable archive is packaged. Supply source_dir pointing "
                          "to your official CBI .xls reports.")
    raw = path_csv.read_bytes()
    meta = json.loads(root.joinpath("cbi_monetary.json").read_text(encoding="utf-8"))
    permission = meta.get("RedistributionPermission") or {}
    if (meta["SHA256"] != hashlib.sha256(raw).hexdigest() or meta["Unit"] != "TrillionRials"
            or (not path and (permission.get("Status") != "Granted" or not permission.get("Reference")))):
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


def _cache():
    path = Path(os.environ.get("LOCALAPPDATA") or os.environ.get("XDG_CACHE_HOME")
                or (Path.home() / ".cache"))
    # Maintainer preview keeps local-only data inside the private archive.
    private = os.environ.get("FIMA_CBI_MONETARY_ARCHIVE")
    return (Path(private) / "cache") if private else (path / "fima" / "cbi-monetary")


def _atomic(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        temp = Path(handle.name)
        try:
            handle.write(content)
        except OSError:
            handle.close()
            temp.unlink(missing_ok=True)
            raise
    try:
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def _cached_reports(directory):
    state = {"Reports": {}, "Checks": {}}
    index = directory / "index.json"
    if index.is_file():
        state = json.loads(index.read_text(encoding="utf-8"))
    return state


def _records(path, raw, when, period, url):
    records = m._parse_workbook(path, raw, when, headline_only=True)
    if records[-1][0] != period:
        raise ValueError(f"CBI report period {records[-1][0]} does not match catalog month {period}")
    for _, _, source in records:
        source.update(SourceURL=url, FileName=f"{period.replace('-', '')}.xls", Status="OfficialWorkbook")
    return records


def _merge(data, evidence, revisions, records):
    for period, values, source in records:
        current = {k: values[k] for k in _STOCKS}
        if period in data:
            old = data[period]
            tolerance = {k: (Decimal(1).scaleb(old[k].as_tuple().exponent) + Decimal("0.1")) / 2
                         for k in _STOCKS}
            difference = {k: (str(old[k]), str(current[k])) for k in _STOCKS
                          if abs(old[k] - current[k]) > tolerance[k]}
            if difference:
                revisions.append({"JalaliMonth": period, "Differences": difference, "Source": source})
                continue
        elif period == source["ReportPeriod"]:
            data[period] = current
        else:
            # Do not silently fill historic holes from a later comparative vintage.
            continue
        evidence.setdefault(period, {"Historical": None, "Workbooks": []})["Workbooks"].append(source)


def _frame(start, end, data, evidence, revisions, archive_end, status, message, checked):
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
    if message:
        warnings.warn(f"CBI monetary update unavailable. Returning verified data through {max(data)}. "
                      f"{message}", RuntimeWarning, stacklevel=3)
    return result


def load(start, end):
    start = m._period(start) if start is not None else None
    end = m._period(end) if end is not None else None
    if start and end and start > end:
        raise ValueError("start_period must not be after end_period")
    data, meta = _archive()
    evidence = {p: {"Historical": item, "Workbooks": []} for p, item in meta.items()}
    archive_end = max(data)
    revisions = []
    status, message, checked = "NotChecked", None, None
    with _LOCK:
        directory = _cache()
        try:
            state = _cached_reports(directory)
            for digest, info in state["Reports"].items():
                if not re.fullmatch(r"[a-f0-9]{64}", digest):
                    raise ValueError("Invalid CBI cached report digest")
                file = directory / (digest + ".xls")
                raw = file.read_bytes()
                if len(raw) > _LIMIT or hashlib.sha256(raw).hexdigest() != digest:
                    raise ValueError("CBI cached workbook checksum or size did not verify")
                _merge(data, evidence, revisions,
                       _records(file, raw, info["CheckedAt"], info["Period"], info["URL"]))
            if not end or end >= max(data):
                key = end or "latest"
                check = state["Checks"].get(key, {})
                global_retry = state.get("RetryAt", 0)
                if time.time() >= max(global_retry, check.get("RetryAt", 0)):
                    checked = dt.datetime.now(dt.timezone.utc).isoformat()
                    retry_at = time.time() + _DAY
                    try:
                        with requests.Session() as session:
                            download = _download(session, data, archive_end, end)
                        status = "NoNewReport"
                        if download:
                            period, url, raw = download
                            digest = hashlib.sha256(raw).hexdigest()
                            if digest in state["Reports"]:
                                if state["Reports"][digest]["Period"] != period:
                                    raise ValueError(f"CBI linked a previously filed workbook under {period}")
                            else:
                                file = directory / (digest + ".xls")
                                records = _records(file, raw, checked, period, url)
                                added = period not in data
                                _atomic(file, raw)
                                state["Reports"][digest] = {"Period": period, "URL": url, "CheckedAt": checked}
                                _merge(data, evidence, revisions, records)
                                status = ("Updated" if added else
                                          "RevisionConflict" if any(r["JalaliMonth"] == period for r in revisions)
                                          else "Checked")
                    except (Unavailable, ValueError, OSError) as exc:
                        status, message = "Fallback", str(exc)
                        if isinstance(exc, Unavailable):
                            retry_at = max(retry_at, exc.retry_at)
                            state.update(RetryAt=retry_at, LastFailure=message, LastFailureAt=checked)
                    state["Checks"][key] = dict(Status=status, Message=message, CheckedAt=checked, RetryAt=retry_at)
                    _atomic(directory / "index.json", json.dumps(state).encode())
                elif time.time() < global_retry:
                    status, message, checked = ("Fallback", state.get("LastFailure"), state.get("LastFailureAt"))
                else:
                    status, message, checked = (check["Status"], check["Message"], check["CheckedAt"])
        except (OSError, ValueError, KeyError) as exc:
            status, message = "Fallback", f"CBI cache unavailable ({exc})"
    return _frame(start, end, data, evidence, revisions, archive_end, status, message, checked)
