"""Offline OECD contracts; cleared, attributed examples in fixtures/oecd/README.md."""
from copy import deepcopy
import base64
import inspect
import json
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as E

import pandas as pd
import pytest
import requests

import fima
import fima.OECD as o

FIXTURES = Path(__file__).parent / 'fixtures/oecd'
SERIES = ('Country CountryName Indicator Period Frequency Value Unit UnitName UnitMultiplier '
          'Transformation Adjustment Classification IndexReferencePeriod ObservationStatus').split()
EXPECTED = {
    'long_term_interest_rate': [4.06, 4.21, 4.21],
    'cpi_all_items_coicop1999': [130.1244, 130.9299, 131.7762],
    'inflation_yoy_coicop1999': [3.090885, 3.153171, 3.477385],
    'inflation_mom_coicop1999': [0.5447504, 0.6189672, 0.646417],
    'cpi_all_items_coicop2018': [130.3661, 131.0772, 132.2623],
    'inflation_yoy_coicop2018': [2.293862, 1.779141, 2.385321],
    'inflation_mom_coicop2018': [0, 0.5454546, 0.9041591],
}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(requests.Session, 'send', lambda *a, **k: pytest.fail('unmocked HTTP'))
    # A child does not inherit monkeypatches; forbid worker creation by default.
    monkeypatch.setattr(o.subprocess, 'Popen', lambda *a, **k: pytest.fail('unmocked HTTP worker'))
    o._REQUESTS.clear()
    yield
    o._REQUESTS.clear()


def sample(indicator='long_term_interest_rate'):
    p = o._REGISTRY[indicator]
    start = '2026-01' if p['Country'] == 'CAN' else '2024-01'
    return indicator, p['Country'], start, start[:5] + '03'


def data(indicator):
    p = o._REGISTRY[indicator]
    root = E.fromstring((FIXTURES / (p['Dataset'] + '-data.xml')).read_bytes())
    ds = root.find('m:DataSet', o._NS)
    # The saved CPI evidence contains three profiles; exact requests return one.
    for series in list(ds):
        if series.tag.endswith('Series'):
            key = {v.get('id'): v.get('value') for v in series.find('g:SeriesKey', o._NS)}
            if key['UNIT_MEASURE'] != p['Unit'] or key['TRANSFORMATION'] != p['Transformation']:
                ds.remove(series)
    return root


def install(monkeypatch, indicator='long_term_interest_rate', root=None, no_data=False, modify=None):
    p = o._REGISTRY[indicator]
    ds = p['Dataset']
    payloads = [(FIXTURES / (ds + '-structure.xml')).read_bytes(),
                (FIXTURES / (ds + '-reference.csv')).read_bytes(),
                b'NoRecordsFound' if no_data else E.tostring(data(indicator) if root is None else root)]
    if modify:
        payloads = modify(payloads)
    calls = []
    def fetch(url, deadline):
        idx = len(calls)
        calls.append(url)
        return payloads[idx], {'Status': 404 if no_data and idx == 2 else 200,
            'ContentType': ['application/vnd.sdmx.structure+xml', 'application/vnd.sdmx.data+csv',
                            'text/plain' if no_data else 'application/vnd.sdmx.genericdata+xml'][idx]}
    monkeypatch.setattr(o, '_fetch', fetch)
    return calls


def assert_schema(frame, columns):
    assert list(frame) == columns
    assert isinstance(frame.index, pd.RangeIndex) and frame.index.start == 0
    for name in columns:
        assert str(frame[name].dtype) == ('float64' if name == 'Value' else 'Int64' if name == 'UnitMultiplier' else 'string')


def test_exports_signatures_and_no_import_http():
    expected = {
        'get_oecd_datasets': [],
        'get_oecd_indicators': [('dataset', None), ('search', None)],
        'get_oecd_countries': [('indicator', inspect.Parameter.empty), ('include_aggregates', False), ('search', None)],
        'get_oecd_series': [(k, inspect.Parameter.empty) for k in ['indicator', 'countries', 'start_period', 'end_period']],
    }
    assert o.__all__ == list(expected)
    for name, parameters in expected.items():
        fn = getattr(o, name)
        assert getattr(fima, name) is fn
        assert [(p.name, p.default) for p in inspect.signature(fn).parameters.values()] == parameters
        assert inspect.signature(fn).return_annotation is pd.DataFrame
    params = inspect.signature(o.get_oecd_countries).parameters
    assert params['include_aggregates'].kind == inspect.Parameter.KEYWORD_ONLY
    # Execute the module's import code with worker creation and HTTP forbidden.
    namespace = {'__name__': 'offline_oecd_import'}
    exec(compile(Path(o.__file__).read_text(encoding='utf-8'), o.__file__, 'exec'), namespace)
    assert len(namespace['get_oecd_indicators']()) == 7
    with pytest.raises(TypeError):
        o.get_oecd_series(*sample(), frequency='M')
    with pytest.raises(TypeError):
        o.get_oecd_datasets('all')
    with pytest.raises(TypeError):
        o.get_oecd_countries('long_term_interest_rate', True)


def test_discovery_filters_schemas_and_isolation():
    ds = o.get_oecd_datasets()
    assert_schema(ds, 'Dataset DatasetName Frequency SourceURL'.split())
    assert ds.Dataset.tolist() == sorted(o._DATASETS)
    indicators = o.get_oecd_indicators()
    assert_schema(indicators, ('Indicator IndicatorName Dataset Frequency Unit UnitName UnitMultiplier '
                              'Transformation Adjustment Classification IndexReferencePeriod Description').split())
    assert set(indicators.Indicator) == set(EXPECTED)
    assert indicators.Indicator.tolist() == sorted(EXPECTED)
    assert indicators.UnitMultiplier.isna().sum() == 6
    assert len(o.get_oecd_indicators('consumer_prices_coicop1999', ' INFLATION ')) == 2
    assert len(o.get_oecd_indicators(search='percent')) == 5
    for term in ['.*', '[', 'absent']:
        empty = o.get_oecd_indicators(search=term)
        assert empty.empty
        assert_schema(empty, list(indicators))
    ds.attrs['SeriesMetadata'][0]['ScaleEvidenceURLs'].append('mutated')
    assert 'mutated' not in json.dumps(o.get_oecd_datasets().attrs)
    assert ds.attrs['Provenance']['RetrievedAt'] is None
    assert ds.attrs['Provenance']['RequestURLs'] == []
    assert ds.attrs['Coverage'] == []
    json.dumps(ds.attrs, allow_nan=False)


@pytest.mark.parametrize('indicator', EXPECTED)
def test_country_discovery_exact_admission(indicator):
    p = o._REGISTRY[indicator]
    countries = o.get_oecd_countries(indicator)
    assert_schema(countries, 'Country CountryName GeographyType Availability VerifiedStartPeriod VerifiedEndPeriod'.split())
    assert countries.Country.tolist() == [p['Country']]
    assert countries.Availability.tolist() == ['ObservedInVerifiedWindow']
    assert countries.VerifiedStartPeriod.tolist() == [sample(indicator)[2]]
    pd.testing.assert_frame_equal(countries, o.get_oecd_countries(indicator, include_aggregates=True))
    assert len(o.get_oecd_countries(indicator, search=p['CountryName'].swapcase())) == 1
    assert o.get_oecd_countries(indicator, search='.*').empty
    assert countries.attrs['SeriesMetadata'][0]['AvailabilityEvidence']['Type'] == 'ObservedInVerifiedWindow'


@pytest.mark.parametrize('bad', [None, '', 'CPI', 'inflation_yoy', 'IRLT', 'LONG_TERM_INTEREST_RATE', ' long_term_interest_rate', 1, [], {}])
def test_bad_indicator(bad):
    with pytest.raises(ValueError, match='get_oecd_indicators'):
        o.get_oecd_series(bad, 'USA', '2024-01', '2024-03')
    with pytest.raises(ValueError):
        o.get_oecd_countries(bad)


@pytest.mark.parametrize('kwargs', [{'dataset': ''}, {'dataset': []}, {'dataset': 'Financial_Market'}, {'dataset': ' financial_market'},
                                   {'search': ''}, {'search': '  '}, {'search': 1}, {'search': False}])
def test_bad_indicator_filters(kwargs):
    with pytest.raises(ValueError):
        o.get_oecd_indicators(**kwargs)


@pytest.mark.parametrize('bad', [None, 0, 1, 'True', [], {}])
def test_exact_bool(bad):
    with pytest.raises(ValueError, match='bool'):
        o.get_oecd_countries('long_term_interest_rate', include_aggregates=bad)


@pytest.mark.parametrize('bad', [None, '', 'usa', 'United States', 'USA,CAN', 'USA+CAN', '*', [], (), {}, {'USA'}, iter(['USA']),
                               ['USA', 'USA'], [['USA']], [1], ['USA'] * 21, ['CAN'], ['USA ']])
def test_bad_countries_no_network(bad):
    with pytest.raises(ValueError):
        o.get_oecd_series('long_term_interest_rate', bad, '2024-01', '2024-03')


@pytest.mark.parametrize('start,end', [(None, '2024-01'), (2024, '2024-01'), ('2024-1', '2024-03'), ('２０２４-01', '2024-03'),
    ('2024-00', '2024-03'), ('2024-13', '2024-03'), ('0999-12', '2024-03'), ('2024-01-01', '2024-03'),
    ('2024', '2024-03'), (' 2024-01', '2024-03'), ('2024-04', '2024-03'), ('1974-01', '2024-01'), ('2024-01', '10000-01')])
def test_bad_periods(start, end):
    with pytest.raises(ValueError):
        o.get_oecd_series('long_term_interest_rate', 'USA', start, end)


def test_period_boundaries():
    p = o._REGISTRY['long_term_interest_rate']
    assert len(o._arguments(p, ('USA',), '1950-01', '1999-12')[1]) == 600
    assert o._arguments(p, 'USA', '9999-12', '9999-12')[1] == ['9999-12']
    assert o._arguments(p, 'USA', '1000-01', '1000-01')[1] == ['1000-01']


@pytest.mark.parametrize('indicator', EXPECTED)
def test_stage1c_native_values_complete_identity_and_metadata(monkeypatch, indicator):
    calls = install(monkeypatch, indicator)
    frame = o.get_oecd_series(*sample(indicator))
    p = o._REGISTRY[indicator]
    assert_schema(frame, SERIES)
    assert frame.Value.tolist() == EXPECTED[indicator]  # No DECIMALS=2 rounding.
    assert frame.Period.tolist() == [sample(indicator)[2][:5] + m for m in ['01', '02', '03']]
    assert frame.Country.tolist() == [p['Country']] * 3
    assert frame.CountryName.tolist() == [p['CountryName']] * 3
    for col in ['Unit', 'Transformation', 'Adjustment']:
        assert frame[col].tolist() == [p[col]] * 3
    assert frame.Frequency.tolist() == ['M'] * 3
    assert frame.ObservationStatus.tolist() == ['A'] * 3  # SDMX Normal value.
    meta = frame.attrs['SeriesMetadata'][0]
    if p['Classification']:
        assert frame.Classification.tolist() == [p['Classification']] * 3
        assert frame.UnitMultiplier.isna().all()
        assert meta['ScaleVerification'] == 'AuthoritativeNativeScale'
        assert any('UNIT_MULT' in w for w in frame.attrs['MetadataWarnings'])
    else:
        assert frame.Classification.isna().all()
        assert frame.UnitMultiplier.tolist() == [0] * 3
        assert meta['ScaleVerification'] == 'SourceMultiplierAssigned'
        assert meta['Maturity'] == '10 years'
        assert frame.Value.iloc[0] == 4.06
    if p['Unit'] == 'IX':
        assert frame.IndexReferencePeriod.tolist() == ['2015'] * 3
    else:
        assert frame.IndexReferencePeriod.isna().all()
    assert frame.attrs['Completeness'] == {'Transport': 'Validated', 'Scope': 'Validated', 'Delivery': 'NotIndependentlyCounted',
        'ReturnedObservations': 3, 'ProviderObservations': None, 'History': 'ObservedCoverageOnly'}
    assert frame.attrs['Coverage'][0]['OmittedPeriods'] == []
    assert set(frame.attrs) == {'Provider', 'Request', 'Provenance', 'SeriesMetadata', 'Coverage', 'Completeness', 'MetadataWarnings'}
    provenance = frame.attrs['Provenance']
    assert provenance['RequestURLs'] == calls and len(calls) == 3
    assert len(provenance['PayloadSHA256']) == 3
    assert all(len(h['SHA256']) == 64 for h in provenance['PayloadSHA256'])
    assert provenance['Datasets'][0]['Dataflow'] == o._DATASETS[p['Dataset']]['Flow']
    assert provenance['Datasets'][0]['NonProductionDataflow'] == 'true'
    assert len(meta['FixedDimensions']) == (8 if p['Classification'] is None else 7)
    assert meta['ReferenceMetadata'] and meta['ScaleEvidenceURLs']
    assert any(a['Attribute'] == 'OBS_STATUS' and a['AttachmentLevel'] == 'Observation' for a in meta['Attributes'])
    assert any(a['Attribute'] == 'DECIMALS' and a['AttachmentLevel'] == 'Series' for a in meta['Attributes'])
    assert provenance['Rights'][0]['OECDTermsURL'] == o._TERMS
    if p['Country'] == 'CAN':
        assert 'INFERENCE' in provenance['Rights'][0]['Rationale']
        assert 'does not constitute an endorsement' in provenance['Rights'][0]['RequiredNotice']
    json.dumps(frame.attrs, allow_nan=False)
    assert p['Key'] in calls[2] and 'format=genericdata' in calls[2]
    assert 'attributes=msd&measures=none&format=csvfilewithlabels' in calls[1]
    assert '%7E' not in calls[2] and '*' not in calls[2]


@pytest.mark.parametrize('countries', ['USA', ['USA'], ('USA',)])
def test_country_container_contract(monkeypatch, countries):
    install(monkeypatch)
    frame = o.get_oecd_series('long_term_interest_rate', countries, '2024-01', '2024-03')
    assert frame.attrs['Request']['Requested']['Countries'] == (countries if isinstance(countries, str) else list(countries))
    assert_schema(frame, SERIES)


def test_null_omission_negative_and_status(monkeypatch):
    root = data('long_term_interest_rate')
    series = root.find('.//g:Series', o._NS)
    observations = series.findall('g:Obs', o._NS)
    observations[0].find('g:ObsValue', o._NS).attrib.clear()
    series.remove(observations[1])
    observations[2].find('g:ObsValue', o._NS).set('value', '-0.12567')
    observations[2].find('g:Attributes/g:Value', o._NS).set('value', 'E')
    install(monkeypatch, root=root)
    frame = o.get_oecd_series(*sample())
    assert pd.isna(frame.Value.iloc[0]) and frame.Value.iloc[1] == -0.12567
    assert frame.ObservationStatus.tolist() == ['A', 'E']
    coverage = frame.attrs['Coverage'][0]
    assert coverage['NullPeriods'] == ['2024-01'] and coverage['OmittedPeriods'] == ['2024-02']
    assert coverage['ReturnedPeriods'] == ['2024-01', '2024-03']


@pytest.mark.parametrize('mutation', ['duplicate', 'country', 'freq', 'measure', 'unit', 'transform', 'adjustment', 'method',
    'extra_dimension', 'malformed', 'infinite', 'out_of_range', 'base', 'multiplier', 'missing_multiplier',
    'unknown_attribute', 'wrong_flow', 'wrong_dsd', 'wrong_version', 'empty', 'footer', 'test_data'])
def test_invalid_observations_fail_closed(monkeypatch, mutation):
    root = data('long_term_interest_rate')
    series = root.find('.//g:Series', o._NS)
    obs = series.find('g:Obs', o._NS)
    key = series.find('g:SeriesKey', o._NS)
    dims = {'country': ('REF_AREA', 'CAN'), 'freq': ('FREQ', 'Q'), 'measure': ('MEASURE', 'IR3TIB'),
            'unit': ('UNIT_MEASURE', 'PC'), 'transform': ('TRANSFORMATION', 'GY'), 'adjustment': ('ADJUSTMENT', 'N'), 'method': ('METHODOLOGY', 'H')}
    if mutation in dims:
        name, value = dims[mutation]
        next(v for v in key if v.get('id') == name).set('value', value)
    elif mutation == 'duplicate': series.append(deepcopy(obs))
    elif mutation == 'extra_dimension': E.SubElement(key, '{' + o._NS['g'] + '}Value', {'id': 'SEX', 'value': '_T'})
    elif mutation in ['malformed', 'infinite']: obs.find('g:ObsValue', o._NS).set('value', '1e999' if mutation == 'infinite' else '1,234')
    elif mutation == 'out_of_range': obs.find('g:ObsDimension', o._NS).set('value', '2024-04')
    elif mutation == 'base': E.SubElement(series.find('g:Attributes', o._NS), '{' + o._NS['g'] + '}Value', {'id': 'BASE_PER', 'value': '2020'})
    elif mutation in ['multiplier', 'missing_multiplier']:
        attrs = series.find('g:Attributes', o._NS)
        item = next(v for v in attrs if v.get('id') == 'UNIT_MULT')
        if mutation == 'multiplier': item.set('value', '3')
        else: attrs.remove(item)
    elif mutation == 'unknown_attribute': E.SubElement(obs.find('g:Attributes', o._NS), '{' + o._NS['g'] + '}Value', {'id': 'NEW_SCALE', 'value': '3'})
    elif mutation in ['wrong_flow', 'wrong_version']:
        root.find('.//c:StructureUsage/Ref', o._NS).set('id' if mutation == 'wrong_flow' else 'version', 'wrong')
    elif mutation == 'wrong_dsd': root.find('m:Header/m:DataSetID', o._NS).text = 'DSD_PRICES'
    elif mutation == 'empty':
        for item in list(series):
            if item.tag.endswith('Obs'):series.remove(item)
    elif mutation == 'footer': E.SubElement(root, '{footer}Footer')
    elif mutation == 'test_data': root.find('m:Header/m:Test', o._NS).text = 'true'
    install(monkeypatch, root=root)
    with pytest.raises(RuntimeError, match='OECD'):
        o.get_oecd_series(*sample())


@pytest.mark.parametrize('mutation', ['missing_base', 'changed_base', 'missing_status', 'changed_multiplier', 'classification'])
def test_cpi_financial_failures(monkeypatch, mutation):
    indicator = 'cpi_all_items_coicop1999'
    root = data(indicator)
    series = root.find('.//g:Series', o._NS)
    attrs = series.find('g:Attributes', o._NS)
    if mutation in ['missing_base', 'changed_base']:
        item = next(v for v in attrs if v.get('id') == 'BASE_PER')
        if mutation == 'missing_base': attrs.remove(item)
        else: item.set('value', '2020')
    elif mutation == 'missing_status': series.find('g:Obs/g:Attributes', o._NS).clear()
    elif mutation == 'changed_multiplier': E.SubElement(attrs, '{' + o._NS['g'] + '}Value', {'id': 'UNIT_MULT', 'value': '3'})
    else: root.find('.//c:StructureUsage/Ref', o._NS).set('id', 'DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL')
    install(monkeypatch, indicator, root)
    with pytest.raises(RuntimeError): o.get_oecd_series(*sample(indicator))


def test_attribute_scopes_and_contradictions(monkeypatch):
    indicator = 'cpi_all_items_coicop1999'
    root = data(indicator)
    ds = root.find('m:DataSet', o._NS)
    ns = '{' + o._NS['g'] + '}'
    attrs = E.SubElement(ds, ns + 'Attributes')
    E.SubElement(attrs, ns + 'Value', {'id': 'UNIT_MULT', 'value': '0'})
    install(monkeypatch, indicator, root)
    frame = o.get_oecd_series(*sample(indicator))
    assert frame.UnitMultiplier.tolist() == [0, 0, 0]  # Actually supplied, never assumed.
    record = next(a for a in frame.attrs['SeriesMetadata'][0]['Attributes'] if a['Attribute'] == 'UNIT_MULT')
    assert record == {'Attribute': 'UNIT_MULT', 'Code': '0', 'AttachmentLevel': 'Dataset', 'AttachmentDimensions': [], 'Periods': []}
    obs_attrs = root.find('.//g:Obs/g:Attributes', o._NS)
    E.SubElement(obs_attrs, ns + 'Value', {'id': 'UNIT_MULT', 'value': '3'})
    install(monkeypatch, indicator, root)
    with pytest.raises(RuntimeError, match='contradictory'):
        o.get_oecd_series(*sample(indicator))


def test_split_series_duplicate_and_scoped_conflicts(monkeypatch):
    indicator = 'inflation_yoy_coicop1999'  # Source actually splits this key.
    root = data(indicator)
    ds = root.find('m:DataSet', o._NS)
    assert len(ds.findall('g:Series', o._NS)) == 2
    install(monkeypatch, indicator, root)
    assert o.get_oecd_series(*sample(indicator)).Value.tolist() == EXPECTED[indicator]
    series = ds.findall('g:Series', o._NS)
    next(v for v in series[1].find('g:Attributes', o._NS) if v.get('id') == 'DECIMALS').set('value', '3')
    install(monkeypatch, indicator, root)
    with pytest.raises(RuntimeError, match='contradictory scoped'):
        o.get_oecd_series(*sample(indicator))


@pytest.mark.parametrize('mutation', ['truncated', 'entities', 'wrong_dsd', 'codelist_reference', 'attachment', 'reference', 'reference_scope'])
def test_structure_reference_failures(monkeypatch, mutation):
    def modify(payloads):
        if mutation == 'truncated': payloads[0] = payloads[0][:-15]
        elif mutation == 'entities': payloads[0] = b'<!DOCTYPE x [<!ENTITY foo "x">]>' + payloads[0]
        elif mutation == 'reference': payloads[1] = payloads[1].replace(b'10 years', b'5 years')
        elif mutation == 'reference_scope': payloads[1] = payloads[1].replace(b',USA,', b',CAN,')
        else:
            root = E.fromstring(payloads[0])
            if mutation == 'wrong_dsd': root.find('.//s:DataStructures/s:DataStructure', o._NS).set('version', '4.1')
            elif mutation == 'codelist_reference':
                root.find('.//s:Dimension/s:LocalRepresentation/s:Enumeration/Ref', o._NS).set('version', '99.0')
            else: root.find('.//s:Attribute/s:AttributeRelationship', o._NS).clear()
            payloads[0] = E.tostring(root)
        return payloads
    install(monkeypatch, modify=modify)
    with pytest.raises(RuntimeError): o.get_oecd_series(*sample())


def test_no_records_and_row_limit(monkeypatch):
    install(monkeypatch, no_data=True)
    frame = o.get_oecd_series(*sample())
    assert frame.empty
    assert_schema(frame, SERIES)
    assert frame.attrs['Coverage'][0]['OmittedPeriods'] == ['2024-01', '2024-02', '2024-03']
    assert frame.attrs['Provenance']['NoDataEvidence']['Body'] == 'NoRecordsFound'
    assert frame.attrs['Completeness']['Delivery'] == 'NotIndependentlyCounted'
    install(monkeypatch)
    monkeypatch.setattr(o, '_MAX_ROWS', 2)
    identity, relationships, labels = o._structure((FIXTURES / 'financial_market-structure.xml').read_bytes(), 'financial_market')
    with pytest.raises(RuntimeError, match='row limit'):
        o._observations(E.tostring(data('long_term_interest_rate')), 'long_term_interest_rate', ['USA'], ['2024-01', '2024-02', '2024-03'], relationships)


def worker_result(url, status=200, body=b'ok', mime='application/vnd.sdmx.structure+xml', **extra):
    return json.dumps({'URL': url, 'Status': status, 'ContentType': mime, 'RetryAfter': '120',
                       'Body': base64.b64encode(body).decode(), **extra}).encode()


def fake_process(monkeypatch, result):
    class Process:
        returncode = 0
        def communicate(self, timeout=None): return result, b''
    monkeypatch.setattr(o.subprocess, 'Popen', lambda *a, **k: Process())


@pytest.mark.parametrize('status', [301, 302, 307, 400, 401, 403, 404, 406, 413, 429, 500, 503])
def test_http_errors_stop_without_retry(monkeypatch, status):
    url = o._BASE + 'data/test'
    calls = []
    class Process:
        returncode = 0
        def communicate(self, timeout=None): return worker_result(url, status), b''
    def popen(*a, **k): calls.append(a); return Process()
    monkeypatch.setattr(o.subprocess, 'Popen', popen)
    with pytest.raises(RuntimeError, match=f'HTTP {status}.*Retry-After'):
        o._fetch(url, time.monotonic() + 10)
    assert len(calls) == len(o._REQUESTS) == 1


@pytest.mark.parametrize('body,mime,success', [(b'NoRecordsFound', 'text/plain', True),
    (b'NoRecordsFound\n', 'text/plain', False), (b'NoRecordsFound', 'text/html', False), (b'Not found', 'text/plain', False)])
def test_exact_no_data_http(monkeypatch, body, mime, success):
    url = o._BASE + 'data/test'
    fake_process(monkeypatch, worker_result(url, 404, body, mime))
    if success: assert o._fetch(url, time.monotonic() + 10)[0] == body
    else:
        with pytest.raises(RuntimeError): o._fetch(url, time.monotonic() + 10)


def test_mime_body_url_deadline_and_budget(monkeypatch):
    url = o._BASE + 'data/test'
    for result in [worker_result(url, mime='text/html'), worker_result('https://other.test/'),
                   worker_result(url, body=b'x' * (o._MAX_BYTES + 1)), b'{', b'{"Error":"ReadTimeout"}']:
        fake_process(monkeypatch, result)
        with pytest.raises(RuntimeError): o._fetch(url, time.monotonic() + 10)
    before = len(o._REQUESTS)
    with pytest.raises(RuntimeError, match='deadline'): o._fetch(url, time.monotonic() - 1)
    assert len(o._REQUESTS) == before
    fake_process(monkeypatch, worker_result(url))
    for _ in range(30 - before): o._fetch(url, time.monotonic() + 10)
    with pytest.raises(RuntimeError, match='30 requests'): o._fetch(url, time.monotonic() + 10)
    monkeypatch.setattr(o, 'monotonic', lambda: time.monotonic() + 3601)
    o._reserve_request()
    assert len(o._REQUESTS) == 1


def test_real_blocking_worker_is_killed_at_deadline(monkeypatch):
    # A real blocked subprocess proves this is more than a stream-loop check.
    # autouse patched the shared module; recover the original saved below.
    monkeypatch.setattr(o.subprocess, 'Popen', REAL_POPEN)
    monkeypatch.setattr(o, '_HTTP_WORKER', 'import time; time.sleep(20)')
    start = time.monotonic()
    with pytest.raises(RuntimeError, match='overall request deadline'):
        o._fetch(o._BASE + 'data/test', start + 0.2)
    assert time.monotonic() - start < 3
    assert len(o._REQUESTS) == 1


REAL_POPEN = subprocess.Popen


@pytest.mark.parametrize('case', ['valid', 'overflow', 'length', 'truncated', 'read_error'])
def test_worker_stream_bounds_and_connection_policy(monkeypatch, capsys, case):
    class Response:
        status_code = 200
        url = o._BASE + 'data/test'
        headers = {'Content-Type': 'application/vnd.sdmx.structure+xml'}
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def iter_content(self, size):
            if case == 'read_error': raise requests.ReadTimeout('secret proxy password')
            yield b'12345' if case == 'overflow' else b'123'
    response = Response()
    if case == 'length': response.headers = {'Content-Length': '5'}
    if case == 'truncated': response.headers = {'Content-Length': '4'}
    calls = []
    class Session:
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def get(self, url, **kwargs): calls.append(kwargs);return response
    monkeypatch.setattr(requests, 'Session', Session)
    monkeypatch.setattr(sys, 'argv', ['worker', response.url, '4'])
    exec(o._HTTP_WORKER, {'__name__': '__main__'})
    result = json.loads(capsys.readouterr().out)
    assert ('Body' in result) == (case == 'valid')
    assert 'secret' not in str(result)
    assert calls[0]['allow_redirects'] is False and calls[0]['stream'] is True
    assert calls[0]['timeout'] == (5, 15)
    assert 'verify' not in calls[0] and 'proxies' not in calls[0]


def test_independent_native_scale_comparisons():
    # Validation only: originals and evidence URLs are documented in fixture README.
    bls = [308.417, 310.326, 312.332]
    bls_previous = [306.746, 308.417, 310.326]
    bls_year = [299.170, 300.840, 301.836]
    statcan = [165.0, 165.9, 167.4]
    statcan_previous = [165.0, 165.0, 165.9]
    statcan_year = [161.3, 163.0, 163.5]
    mean2015 = sum([124.3, 125.4, 126.3, 126.2, 126.9, 127.2, 127.3, 127.3, 127.1, 127.2, 127.1, 126.5]) / 12
    for year, current, previous, previous_year, base in [
        ('1999', bls, bls_previous, bls_year, 237.017),
        ('2018', statcan, statcan_previous, statcan_year, mean2015),
    ]:
        assert EXPECTED[f'cpi_all_items_coicop{year}'] == pytest.approx([100 * n / base for n in current], abs=0.0001, rel=0)
        assert EXPECTED[f'inflation_yoy_coicop{year}'] == pytest.approx([100 * (n / y - 1) for n, y in zip(current, previous_year)], abs=0.000001, rel=0)
        assert EXPECTED[f'inflation_mom_coicop{year}'] == pytest.approx([100 * (n / m - 1) for n, m in zip(current, previous)], abs=0.000001, rel=0)


def test_documentation_examples_execute_offline(monkeypatch, tmp_path):
    import re
    original = o.get_oecd_series
    def series(indicator, countries, start_period, end_period):
        inspect.signature(original).bind(indicator, countries, start_period, end_period)
        install(monkeypatch, indicator)
        return original(indicator, countries, start_period, end_period)
    monkeypatch.setattr(fima, 'get_oecd_series', series)
    blocks = re.findall(r'```python\n(.*?)```', (Path(__file__).parents[1] / 'docs/oecd.md').read_text(encoding='utf-8-sig'), re.S)
    namespace = {}
    monkeypatch.chdir(tmp_path)
    for block in blocks:
        if 'def get_oecd_datasets' not in block:
            exec(compile(block, 'docs/oecd.md', 'exec'), namespace)
    saved = json.loads((tmp_path / 'oecd-example/can-inflation.metadata.json').read_text(encoding='utf-8'))
    assert saved['Provenance']['Rights'][0]['Country'] == 'CAN'
    assert '2026-01 through 2026-03' in saved['Provenance']['Rights'][0]['RequiredNotice']
    assert namespace['rates'].Value.tolist() == EXPECTED['long_term_interest_rate']


@pytest.mark.parametrize('mutation', ['header_only', 'truncated_row', 'duplicate_header', 'html', 'new_restriction'])
def test_reference_transport_contract(monkeypatch, mutation):
    def modify(payloads):
        body = payloads[1]
        if mutation == 'header_only': body = body.split(b'\n')[0] + b'\n'
        elif mutation == 'truncated_row': body = body[:-31]
        elif mutation == 'duplicate_header': body = body.replace(b'STRUCTURE_ID,', b'STRUCTURE,', 1)
        elif mutation == 'html': body = b'<html>Access denied</html>'
        else: body = body.replace(b'Monthly average of daily data unless specified.', b'No redistribution permitted.')
        payloads[1] = body
        return payloads
    install(monkeypatch, modify=modify)
    with pytest.raises(RuntimeError): o.get_oecd_series(*sample())


@pytest.mark.parametrize('scope', ['Dataset', 'Group', 'Series', 'Observation'])
def test_supplied_attributes_preserve_serialization_and_relationship(monkeypatch, scope):
    indicator = 'cpi_all_items_coicop1999'
    root = data(indicator)
    ns = '{' + o._NS['g'] + '}'
    ds = root.find('m:DataSet', o._NS)
    if scope == 'Dataset': nodes = [ds]
    elif scope == 'Group':
        group = E.SubElement(ds, ns + 'Group')
        key = E.SubElement(group, ns + 'GroupKey')
        E.SubElement(key, ns + 'Value', {'id': 'REF_AREA', 'value': 'USA'})
        nodes = [group]
    elif scope == 'Series': nodes = ds.findall('g:Series', o._NS)
    else: nodes = ds.findall('.//g:Obs', o._NS)
    for node in nodes:
        attrs = node.find('g:Attributes', o._NS)
        if attrs is None:attrs = E.SubElement(node, ns + 'Attributes')
        E.SubElement(attrs, ns + 'Value', {'id': 'UNIT_MULT', 'value': '0'})
    install(monkeypatch, indicator, root)
    frame = o.get_oecd_series(*sample(indicator))
    assert frame.UnitMultiplier.tolist() == [0, 0, 0]
    records = [a for a in frame.attrs['SeriesMetadata'][0]['Attributes'] if a['Attribute'] == 'UNIT_MULT']
    assert len(records) == 1 and records[0]['AttachmentLevel'] == scope
    assert records[0]['AttachmentDimensions'] == []
    assert records[0]['Periods'] == ([] if scope == 'Dataset' else frame.Period.tolist())


def test_new_durability_requires_review(monkeypatch):
    indicator = 'cpi_all_items_coicop1999'
    root = data(indicator)
    E.SubElement(root.find('.//g:Series/g:Attributes', o._NS), '{' + o._NS['g'] + '}Value', {'id': 'DURABILITY', 'value': 'D'})
    install(monkeypatch, indicator, root)
    with pytest.raises(RuntimeError): o.get_oecd_series(*sample(indicator))


def test_optional_yield_status_absence_is_not_fabricated(monkeypatch):
    root = data('long_term_interest_rate')
    root.find('.//g:Obs/g:Attributes', o._NS).clear()
    install(monkeypatch, root=root)
    frame = o.get_oecd_series(*sample())
    assert pd.isna(frame.ObservationStatus.iloc[0])


def test_utf16_xml_entities_are_rejected():
    with pytest.raises(RuntimeError, match='UTF-8'):
        o._xml('<!DOCTYPE x [<!ENTITY x "value">]><x>&x;</x>'.encode('utf-16'), 'GenericData')


def test_duplicate_codelist_identity_is_rejected():
    root = E.fromstring((FIXTURES / 'financial_market-structure.xml').read_bytes())
    cl = next(c for c in root.findall('.//s:Codelist', o._NS) if any(n.get('id') == 'IRLT' for n in c))
    cl.append(deepcopy(next(c for c in cl if c.get('id') == 'IRLT')))
    with pytest.raises(RuntimeError, match='duplicate codelist'):
        o._structure(E.tostring(root), 'financial_market')


def test_nullable_cpi_multiplier_attribute_is_preserved(monkeypatch):
    indicator = 'cpi_all_items_coicop1999'
    root = data(indicator)
    attrs = E.SubElement(root.find('m:DataSet', o._NS), '{' + o._NS['g'] + '}Attributes')
    E.SubElement(attrs, '{' + o._NS['g'] + '}Value', {'id': 'UNIT_MULT'})
    install(monkeypatch, indicator, root)
    frame = o.get_oecd_series(*sample(indicator))
    assert frame.UnitMultiplier.isna().all()
    raw = next(r for r in frame.attrs['SeriesMetadata'][0]['Attributes'] if r['Attribute'] == 'UNIT_MULT')
    assert raw['Code'] is None and raw['AttachmentLevel'] == 'Dataset'


def test_discovery_request_records_resolved_dataset():
    frame = o.get_oecd_indicators('consumer_prices_coicop2018')
    assert frame.attrs['Request']['Resolved']['Dataset'] == 'consumer_prices_coicop2018'
    assert frame.attrs['Request']['Resolved']['Datasets'] == ['consumer_prices_coicop2018']


@pytest.mark.parametrize('indicator', list(EXPECTED))
def test_reference_accepts_profile_specific_attachments(monkeypatch, indicator):
    import csv
    from io import StringIO
    profile = o._REGISTRY[indicator]
    dims = o._RATE_DIMS if profile['Classification'] is None else o._CPI_DIMS
    fixed = dict(zip(dims[:-1], [profile['Country'], *profile['Key'].split('.')]))
    def modify(payloads):
        reader = csv.DictReader(StringIO(payloads[1].decode('utf-8-sig')))
        rows = list(reader)
        for row in rows:
            # Keep general dataset notes broad; narrow the country's source notes.
            if row['REF_AREA'] == profile['Country']:
                for key, value in fixed.items():
                    row[key] = value
        output = StringIO()
        writer = csv.DictWriter(output, fieldnames=reader.fieldnames)
        writer.writeheader()
        writer.writerows(reversed(rows))
        payloads[1] = output.getvalue().encode()
        return payloads
    install(monkeypatch, indicator, modify=modify)
    frame = o.get_oecd_series(*sample(indicator))
    assert frame.Value.tolist() == EXPECTED[indicator]
    assert all(next(a['Code'] for a in r['Attachment'] if a['Dimension'] == 'UNIT_MEASURE') == profile['Unit']
               for r in frame.attrs['SeriesMetadata'][0]['ReferenceMetadata']
               if any(a['Dimension'] == 'REF_AREA' and a['Code'] == profile['Country'] for a in r['Attachment']))


def test_structure_accepts_display_only_changes():
    root = E.fromstring((FIXTURES / 'financial_market-structure.xml').read_bytes())
    for name in root.findall('.//c:Name', o._NS):
        name.text = 'Updated display label'
    attrs = root.find('.//s:AttributeList', o._NS)
    attrs[:] = list(reversed(attrs))
    identity, relationships, labels = o._structure(E.tostring(root), 'financial_market')
    assert labels['MEASURE']['IRLT'] == 'Updated display label'
    assert identity['DataStructure'] == 'DSD_STES'


@pytest.mark.parametrize('indicator', list(EXPECTED))
def test_reference_keeps_editorial_updates_without_snapshot_matching(monkeypatch, indicator):
    import csv
    from io import StringIO
    def modify(payloads):
        reader = csv.DictReader(StringIO(payloads[1].decode('utf-8-sig')))
        rows = list(reader)
        for row in rows:
            if row['REF_AREA'] == '~':
                row['STAT_CONC_DEF'] = 'Updated explanatory text and translations; statistical selection unchanged.'
            if row['REF_AREA'] == o._REGISTRY[indicator]['Country']:
                if 'coicop' in indicator:
                    row['DATA_COMP'] = 'OECD publishes the selected index or percentage change; editorial update.'
                else:
                    row['DATA_COMP'] = 'en:"Ten-year Treasury yield; mean of daily rates for each month.",fr:"Traduction actualisee."'
                    row['STAT_CONC_DEF'] = 'Ten-year government yield, updated wording.'
        output = StringIO()
        writer = csv.DictWriter(output, fieldnames=list(reversed(reader.fieldnames)))
        writer.writeheader()
        writer.writerows(rows)
        payloads[1] = output.getvalue().encode()
        return payloads
    install(monkeypatch, indicator, modify=modify)
    frame = o.get_oecd_series(*sample(indicator))
    assert frame.Value.tolist() == EXPECTED[indicator]
    assert any('editorial update' in r['Text'] or 'mean of daily' in r['Text']
               for r in frame.attrs['SeriesMetadata'][0]['ReferenceMetadata'])


@pytest.mark.parametrize('case', ['source', 'maturity', 'period_basis', 'unit_scope', 'classification', 'rights'])
def test_reference_still_rejects_material_changes(monkeypatch, case):
    def modify(payloads):
        if case == 'source': payloads[1] = payloads[1].replace(b'Federal Reserve Board', b'Unreviewed vendor')
        elif case == 'maturity': payloads[1] = payloads[1].replace(b'10 years', b'5 years')
        elif case == 'period_basis': payloads[1] = payloads[1].replace(b'Monthly data are averages of daily rates', b'Monthly data are end of month rates')
        elif case == 'unit_scope': payloads[1] = payloads[1].replace(b',PA,', b',PC,')
        elif case == 'classification': payloads[1] = payloads[1].replace(b'DSD_STES@DF_FINMARK', b'DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL')
        else: payloads[1] = payloads[1].replace(b'Monthly average of daily data unless specified.', b'Redistribution prohibited.')
        return payloads
    install(monkeypatch, modify=modify)
    with pytest.raises(RuntimeError): o.get_oecd_series(*sample())
