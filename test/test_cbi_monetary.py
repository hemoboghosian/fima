"""Synthetic monetary reports only; official downloaded workbooks stay local."""
import inspect
import copy
import datetime as dt
import hashlib
from pathlib import Path
import re
from types import SimpleNamespace

import pandas as pd
import pytest
import requests
import xlrd

import fima
import fima.CBI as CBI
import fima._cbi_monetary as monetary


FIXTURES = Path(__file__).parent / 'fixtures/cbi_monetary'
MONTHS = {10: 'دی', 11: 'بهمن', 12: 'اسفند'}


class Sheet:
    def __init__(self, original):
        self.name = original.name
        self.values = [original.row_values(r) for r in range(original.nrows)]
        self.merged_cells = copy.deepcopy(original.merged_cells)
        self.nrows, self.ncols = original.nrows, original.ncols

    def cell_value(self, r, c):
        return self.values[r][c]

    def row_values(self, r):
        return self.values[r][:]

    def cell(self, r, c):
        value = self.cell_value(r, c)
        ctype = (xlrd.XL_CELL_BOOLEAN if isinstance(value, bool) else
                 xlrd.XL_CELL_NUMBER if isinstance(value, (int, float)) else
                 xlrd.XL_CELL_EMPTY if value is None or value == '' else xlrd.XL_CELL_TEXT)
        return SimpleNamespace(value=value, ctype=ctype)


class Book:
    biff_version = 80

    def __init__(self, original):
        self.items = [Sheet(s) for s in original.sheets()]

    def sheets(self):
        return self.items

    def release_resources(self):
        pass

    def sheet(self, name):
        return next(s for s in self.items if s.name.strip() == name.strip())


def put(book, name, address, value):
    letters, number = re.fullmatch(r'([A-Z]+)([0-9]+)', address).groups()
    c = 0
    for letter in letters:
        c = c * 26 + ord(letter) - ord('A') + 1
    book.sheet(name).values[int(number) - 1][c - 1] = value


@pytest.fixture(autouse=True)
def no_http(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError('Monetary tests must never access HTTP')
    monkeypatch.setattr(requests.Session, 'send', fail)


@pytest.fixture
def source(tmp_path, monkeypatch):
    """Edit synthetic cell grids; xlrd itself is exercised by binary tests below."""
    books = {}
    original = xlrd.open_workbook

    def open_book(*args, **kwargs):
        content = kwargs.get('file_contents')
        return books[content] if content in books else original(*args, **kwargs)

    monkeypatch.setattr(xlrd, 'open_workbook', open_book)

    def add(name='report.xls', month=12, year=1404):
        template = FIXTURES / ('year_end.xls' if month == 12 else 'monthly.xls')
        raw = original(str(template), formatting_info=True)
        book = Book(raw)
        raw.release_resources()
        s = book.sheet('متغیرهای عمده')
        s.values[3][7] = MONTHS[month] + str(year)
        a = book.sheet('ارقام عمده')
        b = book.sheet('سيستم بانكى')
        if month == 12:
            for i, c in enumerate(range(4, 9)):
                a.values[4][c] = year - 4 + i
                b.values[4][c + 1] = year - 4 + i
            for i, c in enumerate(range(4, 7)):
                s.values[6][c] = year - 2 + i
        else:
            for i, c in enumerate(range(4, 9)):
                for sheet in [a, b]:
                    sheet.values[4][c] = MONTHS[month] if i % 2 == 0 else 'اسفند'
                    sheet.values[5][c] = [year - 2, year - 2, year - 1, year - 1, year][i]
            for i, c in enumerate(range(4, 7)):
                s.values[5][c] = [MONTHS[month], 'اسفند', MONTHS[month]][i]
                s.values[6][c] = [year - 1, year - 1, year][i]
        content = b'synthetic-book:' + name.encode()
        (tmp_path / name).write_bytes(content)
        books[content] = book
        return book

    return SimpleNamespace(add=add, directory=tmp_path)


def test_public_monetary_signature():
    function = CBI.get_cbi_monetary_aggregates
    assert function is fima.get_cbi_monetary_aggregates
    assert function.__module__ == 'fima.CBI'
    parameters = inspect.signature(function).parameters
    assert list(parameters) == ['start_period', 'end_period', 'source_dir']
    assert all(p.default is None for p in parameters.values())
    assert parameters['source_dir'].kind is inspect.Parameter.KEYWORD_ONLY


@pytest.mark.parametrize('filename', ['monthly.xls', 'year_end.xls'])
def test_real_xlrd_reads_synthetic_binary_fixtures(tmp_path, filename):
    content = (FIXTURES / filename).read_bytes()
    (tmp_path / 'unrelated-filename.xls').write_bytes(content)
    result = CBI.get_cbi_monetary_aggregates(source_dir=tmp_path)
    assert len(result) == 5
    assert result.Liquidity.tolist() == [102.0] * 5
    assert result.Money.tolist() == [40.0] * 5
    assert result.QuasiMoney.tolist() == [62.0] * 5
    assert result.attrs['Provenance'][0]['Sources'][0]['SHA256'] == hashlib.sha256(content).hexdigest()


def test_three_consecutive_months_and_inclusive_bounds(source):
    for month in [10, 11, 12]:
        source.add(f'month-{month}.xls', month=month)
    result = fima.get_cbi_monetary_aggregates('1404-10', '1404-12', source_dir=source.directory)
    assert list(result.columns) == ['JalaliMonth', 'Liquidity', 'Money', 'QuasiMoney']
    assert result.JalaliMonth.tolist() == ['1404-10', '1404-11', '1404-12']
    assert [str(t) for t in result.dtypes] == ['string', 'float64', 'float64', 'float64']
    assert isinstance(result.index, pd.RangeIndex)
    assert result.attrs['MissingPeriods'] == [] and result.attrs['CoverageComplete']
    assert CBI.get_cbi_monetary_aggregates('1404-11', source_dir=source.directory).JalaliMonth.tolist() == ['1404-11', '1404-12']
    assert CBI.get_cbi_monetary_aggregates(end_period='1400-12', source_dir=source.directory).JalaliMonth.tolist() == ['1400-12']


def test_sparse_history_overlaps_duplicates_and_all_vintages(source):
    for name, month, year in [('old.xls', 12, 1403), ('dec.xls', 12, 1404),
                              ('jan.xls', 10, 1404), ('feb.xls', 11, 1404)]:
        source.add(name, month, year)
    source.add('copy.XLS', 12, 1404)
    result = CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    assert result.JalaliMonth.is_unique
    assert not result.attrs['CoverageComplete']
    assert '1404-09' in result.attrs['MissingPeriods']
    assert '1404-09' not in result.JalaliMonth.tolist()
    p = next(p for p in result.attrs['Provenance'] if p['JalaliMonth'] == '1403-12')
    assert len(p['Sources']) == 5
    assert {s['ReportPeriod'] for s in p['Sources']} == {'1403-12', '1404-10', '1404-11', '1404-12'}


def test_provenance_and_explicit_gaps_outside_available_coverage(source):
    source.add('not-a-period.xls')
    result = CBI.get_cbi_monetary_aggregates('1404-11', '1405-01', source_dir=str(source.directory))
    assert result.JalaliMonth.tolist() == ['1404-12']
    assert result.attrs['MissingPeriods'] == ['1404-11', '1405-01']
    assert result.attrs['Unit'] == 'TrillionRials' and result.attrs['Currency'] == 'IRR'
    assert result.attrs['StockTiming'] == 'PeriodEnd'
    p = result.attrs['Provenance'][0]
    assert p['JalaliMonth'] == '1404-12'
    s = p['Sources'][0]
    assert s['SourceSheet'] == 'ارقام عمده '
    assert s['SourceCells']['Liquidity'] == 'I46'
    assert s['ReportPeriod'] == '1404-12' and s['Status'] == 'Unspecified'
    assert s['PublicationDate'] is None and s['SourceURL'] is None
    assert s['FileName'] == 'not-a-period.xls'
    assert s['SourceFile'] == str((source.directory / s['FileName']).resolve())
    assert dt.datetime.fromisoformat(s['IngestedAt']).utcoffset() == dt.timedelta(0)
    assert any(n['SourceCell'] == 'C51' for n in s['Notes'])
    assert not any(n['SourceCell'] == 'B127' for n in s['Notes'])
    assert s['Values']['CurrencyOutsideBanks'] == 2


@pytest.mark.parametrize('start,end', [('1500-01', None), (None, '1300-12'), ('1404-01', '1404-02')])
def test_legitimate_empty_filter_has_types_and_coverage(source, start, end):
    source.add()
    result = CBI.get_cbi_monetary_aggregates(start, end, source_dir=source.directory)
    assert result.empty
    assert [str(t) for t in result.dtypes] == ['string', 'float64', 'float64', 'float64']
    assert not result.attrs['CoverageComplete']
    assert result.attrs['Provenance'] == []


@pytest.mark.parametrize('start,end', [('1404-00', None), ('1404-13', None), ('1404-1', None),
                                      ('۱۴۰۴-۱۰', None), (140410, None), ('0000-01', None),
                                      ('1404-12', '1404-10'), (None, 'bad')])
def test_invalid_period_bounds_fail_before_source_access(start, end):
    with pytest.raises(ValueError):
        CBI.get_cbi_monetary_aggregates(start, end)


def test_missing_no_argument_source_is_actionable_without_http():
    with pytest.raises(RuntimeError, match='Supply source_dir'):
        CBI.get_cbi_monetary_aggregates()


def test_missing_empty_or_nondirectory_source(tmp_path):
    with pytest.raises(FileNotFoundError):
        CBI.get_cbi_monetary_aggregates(source_dir=tmp_path / 'missing')
    with pytest.raises(ValueError, match='No .xls'):
        CBI.get_cbi_monetary_aggregates(source_dir=tmp_path)
    (tmp_path / 'a.xls').write_text('not Excel')
    with pytest.raises(NotADirectoryError):
        CBI.get_cbi_monetary_aggregates(source_dir=tmp_path / 'a.xls')
    with pytest.raises(ValueError, match='a.xls'):
        CBI.get_cbi_monetary_aggregates(source_dir=tmp_path)
    with pytest.raises(ValueError, match='source_dir'):
        CBI.get_cbi_monetary_aggregates(source_dir=123)


def test_persian_arabic_letters_digits_and_whitespace(source):
    book = source.add()
    digits = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
    for sheet in book.sheets():
        sheet.name = sheet.name.replace('ك', 'ک').replace('ي', 'ی').strip() + chr(0x200c)
        for r, values in enumerate(sheet.values):
            for c, value in enumerate(values):
                if isinstance(value, str):
                    sheet.values[r][c] = value.replace('ك', 'ک').replace('ي', 'ی').translate(digits)
    a = next(s for s in book.sheets() if s.name.startswith('ارقام'))
    for c in range(4, 9):
        a.values[4][c] = str(a.values[4][c]).translate(digits)
    result = CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    assert result.JalaliMonth.iloc[-1] == '1404-12'


@pytest.mark.parametrize('sheet,address,value,message', [
    ('ارقام عمده', 'C3', '(ميليارد ريال)', 'unit'),
    ('سيستم بانكى', 'D3', '(هزار میلیارد تومان)', 'unit'),
    ('متغیرهای عمده', 'I4', '(ميليارد ريال- درصد)', 'label'),
    ('ارقام عمده', 'C43', 'پایه پولی', 'label'),
    ('ارقام عمده', 'C55', 'پول', 'ambiguous'),
    ('ارقام عمده', 'E5', 1401, 'duplicate'),
    ('ارقام عمده', 'I5', 1405, 'disagree'),
    ('متغیرهای عمده', 'H4', 'بهمن1404', 'month'),
    ('متغیرهای عمده', 'H4', 'اسفند1405', 'disagree'),
    ('متغیرهای عمده', 'H4', 'invalid', 'report period'),
    ('متغیرهای عمده', 'E7', 1400, 'disagrees'),
    ('ارقام عمده', 'E46', '', 'Missing'),
    ('ارقام عمده', 'E46', '102.0', 'nonnumeric'),
    ('ارقام عمده', 'E46', True, 'nonnumeric'),
    ('ارقام عمده', 'E46', float('nan'), 'Nonfinite'),
    ('ارقام عمده', 'E46', 102.01, 'precision'),
    ('ارقام عمده', 'E46', -102, 'negative'),
    ('ارقام عمده', 'E46', 103, 'identity'),
    ('ارقام عمده', 'E42', 3, 'identity'),
    ('ارقام عمده', 'E34', 9, 'identity'),
    ('ارقام عمده', 'E38', 21, 'identity'),
    ('سيستم بانكى', 'F22', 103, 'banking-system'),
    ('متغیرهای عمده', 'E39', 41, 'summary'),
    ('متغیرهای عمده', 'E45', 11, 'identity'),
])
def test_reject_invalid_reports(source, sheet, address, value, message):
    book = source.add()
    put(book, sheet, address, value)
    with pytest.raises(ValueError, match=message) as error:
        CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    assert 'report.xls' in str(error.value)


def test_ambiguous_sheets_and_unmerged_stock_heading(source):
    book = source.add()
    original = copy.deepcopy(book.sheet('ارقام عمده'))
    book.items.append(original)
    with pytest.raises(ValueError, match='ambiguous worksheet'):
        CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    book.items.pop()
    book.sheet('ارقام عمده').merged_cells = []
    with pytest.raises(ValueError, match='merged stock heading'):
        CBI.get_cbi_monetary_aggregates(source_dir=source.directory)


def test_rates_contributions_shares_and_stray_cells_are_not_observations(source):
    book = source.add()
    put(book, 'ارقام عمده', 'J46', 123456)
    put(book, 'ارقام عمده', 'K46', 987654)
    put(book, 'متغیرهای عمده', 'J39', 0.999)
    result = CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    assert len(result) == 5 and result.Liquidity.tolist() == [102.0] * 5
    assert not result.JalaliMonth.str.startswith('1392').any()


def test_published_rounding_tolerance_does_not_change_values(source):
    book = source.add()
    # Three-year summary values must still agree with the primary table.
    for c in range(4, 9):
        book.sheet('ارقام عمده').values[45][c] = 102.1
        book.sheet('سيستم بانكى').values[21][c + 1] = 102.1
    for c in range(4, 7):
        book.sheet('متغیرهای عمده').values[36][c] = 102.1
    result = CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    assert result.Liquidity.tolist() == [102.1] * 5


@pytest.mark.parametrize('components_only', [False, True])
def test_reject_coherent_cross_vintage_revisions_even_outside_filter(source, components_only):
    source.add('old.xls', year=1403)
    book = source.add('new.xls')
    a, b, s = [book.sheet(name) for name in ['ارقام عمده', 'سيستم بانكى', 'متغیرهای عمده']]
    if components_only:
        for c in range(4, 9):
            a.values[29][c] += 1  # Current accounts and net checks offset.
            a.values[30][c] -= 1
    else:
        for c in range(4, 9):
            for r in [42, 43, 46]:
                a.values[r - 1][c] += 1
            for r in [22, 23]:
                b.values[r - 1][c + 1] += 1
        for c in range(4, 7):
            for r in [37, 39, 40]:
                s.values[r - 1][c] += 1
    with pytest.raises(ValueError, match='Unresolved CBI revision') as error:
        CBI.get_cbi_monetary_aggregates('1404-12', '1404-12', source_dir=source.directory)
    assert all(t in str(error.value) for t in ['old.xls', 'new.xls', 'report 1403-12', 'report 1404-12'])


def test_label_driven_rows_can_move_and_notes_remain_scoped(source):
    book = source.add()
    sheet = book.sheet('ارقام عمده')
    sheet.values.insert(7, [''] * sheet.ncols)
    sheet.nrows += 1
    put(book, 'متغیرهای عمده', 'C51', '1- بازنگری پایه پولی؛ ارقام کاملا مقدماتی.')
    result = CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    src = result.attrs['Provenance'][-1]['Sources'][0]
    assert src['SourceCells']['Liquidity'] == 'I47'
    assert src['Status'] == 'Unspecified'
    assert any('پایه پولی' in n['Text'] for n in src['Notes'])


def test_invalid_file_is_not_skipped_even_for_a_narrow_filter(source):
    source.add()
    (source.directory / 'bad.xls').write_text('Request Rejected')
    with pytest.raises(ValueError, match='bad.xls'):
        CBI.get_cbi_monetary_aggregates('1404-12', '1404-12', source_dir=source.directory)


def test_missing_sheets_and_unsupported_biff_fail_clearly(source):
    book = source.add()
    book.biff_version = 50
    with pytest.raises(ValueError, match='BIFF8'):
        CBI.get_cbi_monetary_aggregates(source_dir=source.directory)
    book.biff_version = 80
    book.items = [s for s in book.items if s.name != 'سيستم بانكى']
    with pytest.raises(ValueError, match='worksheet'):
        CBI.get_cbi_monetary_aggregates(source_dir=source.directory)


def test_documented_example_uses_the_public_api(source, monkeypatch):
    for month in [10, 11, 12]:
        source.add(f'{month}.xls', month)
    original = fima.get_cbi_monetary_aggregates

    def local_example(start_period=None, end_period=None, *, source_dir=None):
        assert source_dir == r'E:\Dev\cbi-monetary-samples'
        return original(start_period, end_period, source_dir=source.directory)

    monkeypatch.setattr(fima, 'get_cbi_monetary_aggregates', local_example)
    guide = (Path(__file__).parents[1] / 'docs/cbi.md').read_text(encoding='utf-8')
    example = next(b for b in re.findall(r'```python\n(.*?)```', guide, re.S)
                   if 'from fima import get_cbi_monetary_aggregates' in b)
    namespace = {}
    exec(compile(example, 'docs/cbi.md', 'exec'), namespace)
    assert namespace['df'].JalaliMonth.tolist() == ['1404-10', '1404-11', '1404-12']


def test_online_headline_check_keeps_balanced_supplementary_difference(source):
    book = source.add(month=10)
    summary = monetary._sheet(book, 'متغیرهای عمده')
    r, c = monetary._find(summary, 'مانده')
    cash, _ = monetary._find(summary, monetary._LABELS['CurrencyOutsideBanks'], start=r + 3)
    sight, _ = monetary._find(summary, 'سپرده هاي ديداري', start=r + 3)
    col = c + 2
    summary.values[cash][col] += 1
    summary.values[sight][col] -= 1
    path = source.directory / 'report.xls'
    with pytest.raises(ValueError, match='disagrees with summary table'):
        monetary._parse_workbook(path, path.read_bytes(), '')
    period, values, evidence = monetary._parse_workbook(path, path.read_bytes(), '', headline_only=True)[-1]
    assert period == '1404-10' and values['Money'] == 40
    assert set(evidence['SupplementaryDisagreements']) == {'CurrencyOutsideBanks', 'DemandDeposits'}

    summary.values[sight][col] += 5
    with pytest.raises(ValueError, match='accounting identity failed for Money'):
        monetary._parse_workbook(path, path.read_bytes(), '', headline_only=True)


def test_online_headline_conflict_is_never_guessed(source):
    book = source.add(month=10)
    summary = monetary._sheet(book, 'متغیرهای عمده')
    r, c = monetary._find(summary, 'مانده')
    stock, _ = monetary._find(summary, 'نقدينگي برحسب اجزاي تشکيل‌دهنده', start=r + 3)
    summary.values[stock][c + 2] += 1
    path = source.directory / 'report.xls'
    with pytest.raises(ValueError, match='Liquidity disagrees with summary table'):
        monetary._parse_workbook(path, path.read_bytes(), '', headline_only=True)
