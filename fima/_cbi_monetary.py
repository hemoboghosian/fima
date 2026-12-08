"""Validated local CBI monetary stocks; no bundled observations or HTTP access."""
import datetime as dt
from decimal import Decimal, InvalidOperation
import hashlib
from pathlib import Path
import re
import struct

import jdatetime
import pandas as pd
import xlrd
from xlrd.compdoc import CompDocError


_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


def _text(value):
    if not isinstance(value, str):
        return ''
    value = value.translate(_DIGITS).replace('ي', 'ی').replace('ك', 'ک')
    return re.sub(r'[\s\u200b-\u200f\u202a-\u202e\u2066-\u2069]', '', value)


_MONTHS = {_text(name): i for i, name in enumerate([
    'فروردین', 'اردیبهشت', 'خرداد', 'تیر', 'مرداد', 'شهریور',
    'مهر', 'آبان', 'آذر', 'دی', 'بهمن', 'اسفند'], 1)}
_LABELS = {
    'Liquidity': 'نقدينگي', 'Money': 'پول', 'QuasiMoney': 'شبه پول',
    'CurrencyOutsideBanks': 'اسكناس و مسكوك در دست اشخاص',
    'DemandDeposits': 'ديداري', 'PrivateDeposits': 'سپرده هاي بخش غير دولتي',
    'CurrentAccounts': 'سپرده هاي جاري', 'NetChecks': 'خالص چک ها',
    'NonDemandDeposits': 'غير ديداري', 'Savings': 'قرض الحسنه پس انداز',
    'HousingSavings': 'صندوق پس اندار مسكن', 'TimeDeposits': 'سرمايه گذاري مدت دار',
    'ShortTerm': 'كوتاه مدت', 'LongTerm': 'بلند مدت', 'Miscellaneous': 'متفرقه',
}
_IDENTITIES = [
    ('Liquidity', ['Money', 'QuasiMoney']),
    ('Money', ['CurrencyOutsideBanks', 'DemandDeposits']),
    ('DemandDeposits', ['CurrentAccounts', 'NetChecks', 'OtherDemand']),
    ('QuasiMoney', ['NonDemandDeposits']),
    ('NonDemandDeposits', ['Savings', 'TimeDeposits', 'Miscellaneous']),
    ('Savings', ['HousingSavings', 'OtherSavings']),
    ('TimeDeposits', ['ShortTerm', 'LongTerm']),
    ('PrivateDeposits', ['DemandDeposits', 'NonDemandDeposits']),
    ('Liquidity', ['PrivateDeposits', 'CurrencyOutsideBanks']),
]
_COLUMNS = ['JalaliMonth', 'Liquidity', 'Money', 'QuasiMoney']


def _period(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])', value):
        raise ValueError('Periods must be Jalali ASCII YYYY-MM strings')
    jdatetime.date(int(value[:4]), int(value[5:]), 1)
    return value


def _year(value):
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    value = str(value).translate(_DIGITS)
    if not re.fullmatch(r'[0-9]{4}', value):
        raise ValueError(f'Invalid stock-column year: {value!r}')
    _period(value + '-01')
    return int(value)


def _sheet(book, name):
    matches = [s for s in book.sheets() if _text(s.name) == _text(name)]
    if len(matches) != 1:
        raise ValueError(f'Missing or ambiguous worksheet {name!r}')
    return matches[0]


def _find(sheet, label, *, columns=None, start=0, end=None):
    columns = range(sheet.ncols) if columns is None else columns
    found = [(r, c) for r in range(start, sheet.nrows if end is None else end)
             for c in columns if _text(sheet.cell_value(r, c)) == _text(label)]
    if len(found) != 1:
        raise ValueError(f'{sheet.name}: missing or ambiguous label {label!r}')
    return found[0]


def _group(sheet, label):
    r, c = _find(sheet, label)
    groups = [(c0, c1) for r0, r1, c0, c1 in sheet.merged_cells
              if (r0, r1, c0) == (r, r + 1, c) and c1 > c0 + 1]
    if len(groups) != 1:
        raise ValueError(f'{sheet.name}: unsupported merged stock heading {label!r}')
    c0, c1 = groups[0]
    if c1 - c0 != 5:
        raise ValueError(f'{sheet.name}: expected five validated stock columns')
    return r, list(range(c0, c1))


def _report_period(summary):
    r, _ = _find(summary, 'مانده برخي از متغيرهاي عمده پولي و اعتباري در پايان')
    candidates = []
    for value in summary.row_values(r):
        match = re.fullmatch(r'(' + '|'.join(_MONTHS) + r')([0-9]{4})', _text(value))
        if match:
            candidates.append(_period(f'{match[2]}-{_MONTHS[match[1]]:02d}'))
    if len(candidates) != 1:
        raise ValueError('Missing or ambiguous internal report period')
    return candidates[0]


def _period_columns(sheet, report):
    r, columns = _group(sheet, 'مانده در پايان')
    return r, _column_periods(sheet, report, r, columns)


def _column_periods(sheet, report, r, columns):
    year, month = map(int, report.split('-'))
    if month == 12:
        periods = [f'{_year(sheet.cell_value(r + 1, c))}-12' for c in columns]
        expected = [f'{y}-12' for y in range(year - 4, year + 1)]
    else:
        periods = []
        for c in columns:
            m = _MONTHS.get(_text(sheet.cell_value(r + 1, c)))
            if m is None:
                raise ValueError(f'{sheet.name}: invalid stock-column month')
            periods.append(_period(f'{_year(sheet.cell_value(r + 2, c))}-{m:02d}'))
        expected = [f'{year - 2}-{month:02d}', f'{year - 2}-12',
                    f'{year - 1}-{month:02d}', f'{year - 1}-12', report]
    if len(set(periods)) != len(periods):
        raise ValueError(f'{sheet.name}: duplicate stock periods')
    if periods != expected:
        raise ValueError(f'{sheet.name}: stock periods disagree with report {report}')
    # Require the separately labelled rate section outside the balance group.
    rate_row, rate_col = _find(sheet, 'درصد تغيير')
    if rate_row != r or rate_col <= columns[-1]:
        raise ValueError(f'{sheet.name}: stock/rate sections are ambiguous')
    return dict(zip(periods, columns))


def _unit(sheet, header_row):
    units = [value for r in range(header_row) for value in sheet.row_values(r)
             if isinstance(value, str) and 'ریال' in _text(value)]
    if len(units) != 1 or _text(units[0]).strip('()') != _text('هزار ميليارد ريال'):
        raise ValueError(f'{sheet.name}: unsupported or ambiguous stock unit; expected 10^12 IRR')


def _number(sheet, r, c):
    cell = sheet.cell(r, c)
    location = f'{sheet.name}!{xlrd.formula.colname(c)}{r + 1}'
    if cell.ctype != xlrd.XL_CELL_NUMBER:
        raise ValueError(f'Missing or nonnumeric stock at {location}')
    value = Decimal(str(cell.value))
    if not value.is_finite() or value != value.quantize(Decimal('0.1')):
        raise ValueError(f'Nonfinite or unexpected stock precision at {location}')
    return value


def _identity(values, parent, children, context):
    # n independently rounded components and one rounded total, precision 0.1.
    tolerance = Decimal('0.05') * (len(children) + 1)
    if abs(values[parent] - sum(values[k] for k in children)) > tolerance:
        raise ValueError(f'{context}: accounting identity failed for {parent}')


def _notes(book):
    return [{'SourceSheet': s.name, 'SourceCell': f'{xlrd.formula.colname(c)}{r + 1}',
             'Text': value.strip()}
            for s in book.sheets() for r in range(s.nrows)
            for c, value in enumerate(s.row_values(r))
            if isinstance(value, str) and re.match(r'^[0-9]+-[^\W\d_]', _text(value))]


def _read(book, path, digest, ingested, *, headline_only=False):
    primary = _sheet(book, 'ارقام عمده')
    summary = _sheet(book, 'متغیرهای عمده')
    banking = _sheet(book, 'سيستم بانكى')
    report = _report_period(summary)
    _find(primary, 'ارقام عمده پولي و اعتباري')
    header, columns = _period_columns(primary, report)
    _unit(primary, header)
    banking_header, heading_col = _find(banking, 'مانده در پايان')
    bank_locations = {key: _find(banking, _LABELS[key], start=banking_header + 3)
                      for key in _COLUMNS[1:]}
    label_columns = {c for _, c in bank_locations.values()}
    if len(label_columns) != 1:
        raise ValueError('Ambiguous banking-system label columns')
    first = label_columns.pop() + 1
    if not first <= heading_col < first + 5:
        raise ValueError('Unsupported banking-system stock heading')
    banking_columns = _column_periods(banking, report, banking_header, list(range(first, first + 5)))
    _unit(banking, banking_header)
    _find(summary, '(هزار ميليارد ريال- درصد- واحد درصد)')
    labels = {key: _find(primary, label, columns=range(min(columns.values())),
                         start=header + 3)[0] for key, label in _LABELS.items()}
    for key, begin, end in [('OtherDemand', 'NetChecks', 'NonDemandDeposits'),
                            ('OtherSavings', 'HousingSavings', 'TimeDeposits')]:
        labels[key] = _find(primary, 'ساير', columns=range(min(columns.values())),
                            start=labels[begin] + 1, end=labels[end])[0]
    # Validate the deposit hierarchy, not arbitrary same-label rows in another table.
    order = ['PrivateDeposits', 'DemandDeposits', 'CurrentAccounts', 'NetChecks',
             'OtherDemand', 'NonDemandDeposits', 'Savings', 'HousingSavings',
             'OtherSavings', 'TimeDeposits', 'ShortTerm', 'LongTerm', 'Miscellaneous',
             'CurrencyOutsideBanks', 'Money', 'QuasiMoney', 'Liquidity']
    positions = [labels[k] for k in order]
    if positions != sorted(set(positions)):
        raise ValueError('Unsupported deposit row hierarchy')
    bank_rows = {key: r for key, (r, _) in bank_locations.items()}
    notes = _notes(book)
    records = []
    for period, c in columns.items():
        values = {key: _number(primary, r, c) for key, r in labels.items()}
        for key in [*_COLUMNS[1:], 'CurrencyOutsideBanks', 'DemandDeposits']:
            if values[key] < 0:
                raise ValueError(f'{period}: negative {key} stock')
        for parent, children in _IDENTITIES:
            _identity(values, parent, children, period)
        for key, r in bank_rows.items():
            if _number(banking, r, banking_columns[period]) != values[key]:
                raise ValueError(f'{period}: {key} disagrees with banking-system table')
        records.append((period, values, {
            'ReportPeriod': report, 'SourceURL': None, 'PublicationDate': None,
            'SourceFile': str(path.resolve()), 'FileName': path.name,
            'SourceSheet': primary.name,
            'SourceCells': {key: f'{xlrd.formula.colname(c)}{r + 1}' for key, r in labels.items()},
            'SHA256': digest, 'Unit': 'TrillionRials', 'Status': 'Unspecified',
            'IngestedAt': ingested, 'Notes': notes,
            'Values': {key: float(value) for key, value in values.items()},
        }))
    disagreements = _summary_checks(summary, report, {p: v for p, v, _ in records},
                                    headline_only=headline_only)
    for period, _, source in records:
        if period in disagreements:
            source['SupplementaryDisagreements'] = disagreements[period]
    return records


def _summary_checks(sheet, report, records, *, headline_only=False):
    disagreements = {}
    # Summary stock group has three columns; its older month-header zeros are
    # permitted only for verified Esfand reports, never interpreted as dates.
    r, c = _find(sheet, 'مانده')
    groups = [(c0, c1) for r0, r1, c0, c1 in sheet.merged_cells
              if (r0, r1, c0) == (r, r + 1, c) and c1 - c0 == 3]
    if len(groups) != 1:
        raise ValueError('Unsupported summary stock heading')
    year, month = map(int, report.split('-'))
    expected = ([f'{y}-12' for y in range(year - 2, year + 1)] if month == 12 else
                [f'{year - 1}-{month:02d}', f'{year - 1}-12', report])
    fields = {'Liquidity': 'نقدينگي برحسب اجزاي تشکيل‌دهنده', 'Money': 'پول',
              'QuasiMoney': 'شبه پول', 'CurrencyOutsideBanks': _LABELS['CurrencyOutsideBanks'],
              'DemandDeposits': 'سپرده هاي ديداري', 'Savings': _LABELS['Savings'],
              'ShortTerm': _LABELS['ShortTerm'], 'Miscellaneous': _LABELS['Miscellaneous']}
    rows = {key: _find(sheet, label, columns=range(c), start=r + 3)[0]
            for key, label in fields.items()}
    maturity_rows = [_find(sheet, label, columns=range(c), start=r + 3)[0]
                     for label in ['يك ساله', 'دو ساله', 'سه ساله', 'چهار ساله', 'پنج ساله']]
    for i, col in enumerate(range(*groups[0])):
        period = expected[i]
        if _year(sheet.cell_value(r + 2, col)) != int(period[:4]):
            raise ValueError('Summary year disagrees with report period')
        m = sheet.cell_value(r + 1, col)
        if not (month == 12 and m == 0) and _MONTHS.get(_text(m)) != int(period[5:]):
            raise ValueError('Summary month disagrees with report period')
        summary = {key: _number(sheet, row, col) for key, row in rows.items()}
        for key, value in summary.items():
            if value != records[period][key]:
                if not headline_only or key in _COLUMNS[1:]:
                    raise ValueError(f'{period}: {key} disagrees with summary table')
                disagreements.setdefault(period, {})[key] = {
                    'Summary': str(value), 'Detailed': str(records[period][key])}
        maturities = {f'Term{i}': _number(sheet, row, col) for i, row in enumerate(maturity_rows)}
        if headline_only:
            _identity(summary, 'Liquidity', ['Money', 'QuasiMoney'], period)
            _identity(summary, 'Money', ['CurrencyOutsideBanks', 'DemandDeposits'], period)
            _identity(summary | maturities, 'QuasiMoney', ['Savings', 'ShortTerm',
                      'Miscellaneous', *maturities], period)
            if sum(maturities.values()) != records[period]['LongTerm']:
                disagreements.setdefault(period, {})['LongTerm'] = {
                    'Summary': str(sum(maturities.values())), 'Detailed': str(records[period]['LongTerm'])}
        else:
            _identity({'LongTerm': records[period]['LongTerm'], **maturities},
                      'LongTerm', list(maturities), period)
    return disagreements


def _parse_workbook(path, content, ingested, *, headline_only=False):
    book = None
    try:
        book = xlrd.open_workbook(file_contents=content, formatting_info=True)
        if book.biff_version != 80:
            raise ValueError('Only the validated BIFF8 .xls report format is supported')
        records = _read(book, path, hashlib.sha256(content).hexdigest(), ingested,
                        headline_only=headline_only)
    except (xlrd.XLRDError, CompDocError, ValueError, IndexError, struct.error, InvalidOperation) as exc:
        raise ValueError(f'Invalid CBI monetary workbook {path.name}: {exc}') from exc
    finally:
        if book is not None:
            book.release_resources()
    return records


def load(start_period, end_period, source_dir):
    start = None if start_period is None else _period(start_period)
    end = None if end_period is None else _period(end_period)
    if start is not None and end is not None and start > end:
        raise ValueError('start_period must not be after end_period')
    if source_dir is None:
        raise RuntimeError('CBI monetary online retrieval is unavailable and no verified '
                           'redistributable archive is packaged. Supply source_dir pointing '
                           'to your official CBI .xls reports.')
    if not isinstance(source_dir, (str, Path)):
        raise ValueError('source_dir must be a directory path (str or pathlib.Path)')
    directory = Path(source_dir)
    if not directory.exists():
        raise FileNotFoundError(f'CBI source_dir does not exist: {directory}')
    if not directory.is_dir():
        raise NotADirectoryError(f'CBI source_dir is not a directory: {directory}')
    paths = sorted((p for p in directory.iterdir() if p.is_file() and p.suffix.lower() == '.xls'),
                   key=lambda p: p.name)
    if not paths:
        raise ValueError(f'No .xls monetary reports found in source_dir: {directory}')
    observations = {}
    provenance = {}
    ingested = dt.datetime.now(dt.timezone.utc).isoformat()
    for path in paths:
        content = path.read_bytes()
        records = _parse_workbook(path, content, ingested)
        for period, values, source in records:
            if period in observations and values != observations[period]:
                key = next(k for k in values if values[k] != observations[period][k])
                previous = provenance[period][0]
                raise ValueError(f'Unresolved CBI revision at {period}, {key}: '
                                 f'{previous["FileName"]} (report {previous["ReportPeriod"]}) '
                                 f'={observations[period][key]} versus {path.name} '
                                 f'(report {source["ReportPeriod"]}) ={values[key]}; unit 10^12 IRR')
            observations[period] = values
            provenance.setdefault(period, []).append(source)
    available = sorted(observations)
    lower, upper = start or available[0], end or available[-1]
    selected = [p for p in available if lower <= p <= upper]
    result = pd.DataFrame([[p, *(float(observations[p][k]) for k in _COLUMNS[1:])]
                           for p in selected], columns=_COLUMNS).astype(
                               {'JalaliMonth': 'string', **dict.fromkeys(_COLUMNS[1:], 'float64')})
    first = int(lower[:4]) * 12 + int(lower[5:]) - 1
    last = int(upper[:4]) * 12 + int(upper[5:]) - 1
    missing = [f'{n // 12:04d}-{n % 12 + 1:02d}' for n in range(first, last + 1)
               if f'{n // 12:04d}-{n % 12 + 1:02d}' not in observations]
    result.attrs = {
        'Currency': 'IRR', 'Unit': 'TrillionRials', 'Calendar': 'Jalali',
        'Frequency': 'monthly', 'StockTiming': 'PeriodEnd', 'SourceMode': 'LocalExcel',
        'RequestedStart': start, 'RequestedEnd': end,
        'SourceCoverageStart': available[0], 'SourceCoverageEnd': available[-1],
        'CoverageStart': selected[0] if selected else None,
        'CoverageEnd': selected[-1] if selected else None,
        'MissingPeriods': missing, 'CoverageComplete': bool(selected) and not missing,
        'Provenance': [{'JalaliMonth': p, 'Sources': provenance[p]} for p in selected],
    }
    return result
