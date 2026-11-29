"""Seven reviewed monthly OECD profiles (USA/CAN), via the official SDMX API.

Discovery is offline. Source values, flags and classifications are preserved.
Data rights are separate from fima's software licence. See docs/oecd.md.
"""
from collections import deque
from copy import deepcopy
import csv
from datetime import datetime, timezone
from hashlib import sha256
from html import unescape
from io import StringIO
import json
import math
import re
import subprocess
import sys
from threading import Lock
from time import monotonic
from urllib.parse import urlencode, urlsplit
import xml.etree.ElementTree as ET

import pandas as pd

__all__ = ['get_oecd_datasets', 'get_oecd_indicators', 'get_oecd_countries', 'get_oecd_series']
_BASE = 'https://sdmx.oecd.org/public/rest/'
_TERMS = 'https://www.oecd.org/en/about/terms-conditions.html'
_FAQ = 'https://www.oecd.org/en/data/insights/data-explainers/2024/07/consumer-price-indices-frequently-asked-questions-faqs.html'
_SOURCES = 'https://www.oecd.org/content/dam/oecd/en/data/methods/CPI-G20-methodology.pdf'
_DEADLINE = 90
_MAX_BYTES = 2 * 1024 * 1024
_MAX_ROWS = 12000
_REQUESTS = deque()
_LOCK = Lock()
_NS = {'s': 'http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure',
       'c': 'http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common',
       'm': 'http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message',
       'g': 'http://www.sdmx.org/resources/sdmxml/schemas/v2_1/data/generic'}
_LANG = '{http://www.w3.org/XML/1998/namespace}lang'
_D = 'Dataset DatasetName Frequency SourceURL'.split()
_I = ('Indicator IndicatorName Dataset Frequency Unit UnitName UnitMultiplier '
      'Transformation Adjustment Classification IndexReferencePeriod Description').split()
_C = 'Country CountryName GeographyType Availability VerifiedStartPeriod VerifiedEndPeriod'.split()
_S = ('Country CountryName Indicator Period Frequency Value Unit UnitName UnitMultiplier '
      'Transformation Adjustment Classification IndexReferencePeriod ObservationStatus').split()
_CPI_DIMS = 'REF_AREA FREQ METHODOLOGY MEASURE UNIT_MEASURE EXPENDITURE ADJUSTMENT TRANSFORMATION TIME_PERIOD'.split()
_RATE_DIMS = 'REF_AREA FREQ MEASURE UNIT_MEASURE ACTIVITY ADJUSTMENT TRANSFORMATION TIME_HORIZ METHODOLOGY TIME_PERIOD'.split()
_DATASETS = {
    'financial_market': {'Name': 'Financial market', 'Agency': 'OECD.SDD.STES',
                         'Flow': 'DSD_STES@DF_FINMARK', 'DSD': 'DSD_STES', 'Version': '4.0'},
    'consumer_prices_coicop1999': {'Name': 'Consumer price indices (CPIs, HICPs), COICOP 1999',
                                 'Agency': 'OECD.SDD.TPS', 'Flow': 'DSD_PRICES@DF_PRICES_ALL',
                                 'DSD': 'DSD_PRICES', 'Version': '1.0'},
    'consumer_prices_coicop2018': {'Name': 'Consumer price indices (CPIs,HICPs), COICOP 2018',
                                 'Agency': 'OECD.SDD.TPS', 'Flow': 'DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL',
                                 'DSD': 'DSD_PRICES_COICOP2018', 'Version': '1.0'},
}
_REGISTRY = {
    'long_term_interest_rate': {
        'Dataset': 'financial_market', 'Country': 'USA', 'CountryName': 'United States',
        'IndicatorName': 'USA ten-year Treasury yield (monthly average)',
        'Unit': 'PA', 'UnitName': 'Percent per annum', 'UnitMultiplier': 0,
        'Transformation': '_Z', 'Adjustment': '_Z', 'Classification': None,
        'IndexReferencePeriod': None, 'Key': 'M.IRLT.PA._Z._Z._Z._Z.N',
        'Description': 'USA ten-year constant-maturity Treasury yield; monthly average of daily annualized yields, not a monthly investment return.',
    },
}
for _classification, _country, _name in [('1999', 'USA', 'United States'), ('2018', 'CAN', 'Canada')]:
    for _prefix, _title, _unit, _transform, _meaning in [
        ('cpi_all_items', 'All-items CPI', 'IX', '_Z', 'index points, 2015=100'),
        ('inflation_yoy', 'All-items CPI inflation, year on year', 'PA', 'GY', 'twelve-month percentage change'),
        ('inflation_mom', 'All-items CPI inflation, month on month', 'PC', 'G1', 'previous-month percentage change, unannualized'),
    ]:
        _REGISTRY[f'{_prefix}_coicop{_classification}'] = {
            'Dataset': f'consumer_prices_coicop{_classification}', 'Country': _country, 'CountryName': _name,
            'IndicatorName': f'{_title} (COICOP {_classification})', 'Unit': _unit,
            'UnitName': {'IX': 'Index', 'PA': 'Percent per annum', 'PC': 'Percent'}[_unit],
            'UnitMultiplier': None, 'Transformation': _transform, 'Adjustment': 'N',
            'Classification': f'COICOP{_classification}', 'IndexReferencePeriod': '2015' if _unit == 'IX' else None,
            'Key': f'M.N.CPI.{_unit}._T.N.{_transform}',
            'Description': f'{_name} National all-items CPI, COICOP {_classification}; neither seasonally nor calendar adjusted; {_meaning}. Source UNIT_MULT is unknown; native values are independently verified.',
        }
del _classification, _country, _name, _prefix, _title, _unit, _transform, _meaning


def _require(condition, message):
    if not condition:
        raise RuntimeError('OECD: ' + message)


def _profile(indicator):
    if not isinstance(indicator, str) or indicator not in _REGISTRY:
        raise ValueError('indicator must be an exact ID from get_oecd_indicators(): ' + ', '.join(sorted(_REGISTRY)))
    return _REGISTRY[indicator]


def _search(value):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError('search must be None or a nonblank string (literal substring)')
    return value.strip().casefold()


def _period(value):
    if not isinstance(value, str) or not re.fullmatch(r'[1-9][0-9]{3}-(0[1-9]|1[0-2])', value):
        raise ValueError('periods must be ASCII YYYY-MM, year 1000..9999, month 01..12')
    return int(value[:4]) * 12 + int(value[5:]) - 1


def _arguments(profile, countries, start, end):
    if isinstance(countries, str):
        countries = [countries]
    if not isinstance(countries, (list, tuple)) or not 1 <= len(countries) <= 20:
        raise ValueError('countries must be a string or list/tuple of 1..20 distinct exact country codes')
    if any(not isinstance(c, str) for c in countries) or len(set(countries)) != len(countries):
        raise ValueError('countries must contain distinct string country codes')
    first, last = _period(start), _period(end)
    if not 1 <= last - first + 1 <= 600 or (last - first + 1) * len(countries) > 12000:
        raise ValueError('inclusive period range must be ordered, <=600 months and <=12000 country-month cells')
    if any(c != profile['Country'] for c in countries):
        raise ValueError(f"supported country for this indicator: {profile['Country']}; see get_oecd_countries(indicator)")
    grid = [f'{n // 12:04d}-{n % 12 + 1:02d}' for n in range(first, last + 1)]
    return list(countries), grid


def _frame(rows, columns):
    return pd.DataFrame(rows, columns=columns).astype({
        c: 'float64' if c == 'Value' else 'Int64' if c == 'UnitMultiplier' else 'string' for c in columns})


def _flow_id(dataset):
    d = _DATASETS[dataset]
    return f"{d['Agency']}:{d['Flow']}({d['Version']})"


def _source_url(dataset):
    d = _DATASETS[dataset]
    return 'https://data-explorer.oecd.org/vis?' + urlencode({'df[ag]': d['Agency'], 'df[id]': d['Flow'], 'df[vs]': d['Version']})


def _urls(profile, countries, start, end):
    d = _DATASETS[profile['Dataset']]
    key = '+'.join(countries) + '.' + profile['Key']
    structure = f"{_BASE}dataflow/{d['Agency']}/{d['Flow']}/{d['Version']}?references=all&detail=referencepartial"
    reference = f"{_BASE}v2/data/dataflow/{d['Agency']}/{d['Flow']}/{d['Version']}/{key}?" + urlencode({
        'c[TIME_PERIOD]': f'ge:{start} le:{end}', 'attributes': 'msd', 'measures': 'none', 'format': 'csvfilewithlabels'})
    data = f"{_BASE}data/{d['Agency']},{d['Flow']},{d['Version']}/{key}?" + urlencode({
        'startPeriod': start, 'endPeriod': end, 'format': 'genericdata'})
    return structure, reference, data


# Requests' socket timeout is inactivity-only. A killable interpreter enforces
# the whole-call deadline even during stalled DNS/headers/body. No shell, proxy
# override, retries or redirects. HTTP exceptions can contain proxy secrets.
_HTTP_WORKER = r'''
import base64, json, sys
import requests
url, limit = sys.argv[1], int(sys.argv[2])
try:
    class Session(requests.Session):
        def get_redirect_target(self, response):
            return None
    with Session() as session:
        with session.get(url, stream=True, allow_redirects=False, timeout=(5, 15),
                         headers={"Accept-Encoding": "identity", "User-Agent": "fima OECD curated client"}) as r:
            length = r.headers.get("Content-Length")
            if length is not None and (not length.isascii() or not length.isdigit() or int(length) > limit):
                raise ValueError("invalid or excessive Content-Length")
            body = bytearray()
            for chunk in r.iter_content(65536):
                body.extend(chunk)
                if len(body) > limit:
                    raise ValueError("payload exceeds 2 MiB limit")
            if length is not None and not r.headers.get("Content-Encoding") and len(body) != int(length):
                raise ValueError("truncated Content-Length")
            print(json.dumps({"Status": r.status_code, "URL": r.url,
                              "ContentType": r.headers.get("Content-Type", ""),
                              "RetryAfter": r.headers.get("Retry-After", "")[:200],
                              "Body": base64.b64encode(body).decode("ascii")}))
except Exception as exc:
    print(json.dumps({"Error": type(exc).__name__}))
'''


def _reserve_request():
    with _LOCK:
        now = monotonic()
        while _REQUESTS and _REQUESTS[0] <= now - 3600:
            _REQUESTS.popleft()
        _require(len(_REQUESTS) < 30, '30 requests per rolling hour/process reached; try later (coordinate shared-IP usage)')
        _REQUESTS.append(now)


def _fetch(url, deadline):
    import base64
    parts = urlsplit(url)
    _require(parts.scheme == 'https' and parts.netloc == 'sdmx.oecd.org'
             and parts.path.startswith('/public/rest/') and not parts.fragment, 'unsafe request URL')
    _require(monotonic() < deadline, 'overall request deadline exceeded')
    _reserve_request()
    try:
        process = subprocess.Popen([sys.executable, '-c', _HTTP_WORKER, url, str(_MAX_BYTES)],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        try:
            output, _ = process.communicate(timeout=max(0.001, deadline - monotonic()))
        except subprocess.TimeoutExpired as exc:
            process.kill()
            process.communicate()
            raise RuntimeError(f'OECD: overall request deadline exceeded at {url}') from exc
        except BaseException:
            process.kill()
            process.communicate()
            raise
        _require(process.returncode == 0, f'HTTP worker failed at {url}')
        result = json.loads(output)
        _require('Error' not in result, f"HTTP transport/payload failure ({result.get('Error')}) at {url}")
        body = base64.b64decode(result.pop('Body'), validate=True)
        _require(len(body) <= _MAX_BYTES, 'payload exceeds 2 MiB limit')
        _require(result['URL'] == url, 'unexpected response URL (redirects are not followed)')
        status, mime = result['Status'], result['ContentType'].split(';', 1)[0].strip().lower()
        _require(monotonic() < deadline, 'overall request deadline exceeded')
        if status == 404 and mime == 'text/plain' and body == b'NoRecordsFound':
            return body, result
        _require(status == 200, f"HTTP {status} at {url}; stopped, no retries/redirects. Retry-After={result['RetryAfter']!r}")
        _require(mime in {'application/vnd.sdmx.structure+xml', 'application/vnd.sdmx.genericdata+xml',
                          'application/vnd.sdmx.data+csv'}, f'unexpected MIME {mime!r}; possible security challenge at {url}')
        return body, result
    except (OSError, ValueError, KeyError) as exc:
        raise RuntimeError(f'OECD: HTTP worker/protocol failure at {url} ({type(exc).__name__})') from exc


def _xml(body, root_tag):
    _require(b'\x00' not in body, 'XML must use UTF-8, not UTF-16/32')
    try:
        body = body.decode('utf-8-sig')
    except UnicodeError as exc:
        raise RuntimeError('OECD: XML must use UTF-8') from exc
    _require('<!DOCTYPE' not in body.upper() and '<!ENTITY' not in body.upper(), 'XML declarations/entities are prohibited')
    try:
        root = ET.fromstring(body)
    except ET.ParseError as exc:
        raise RuntimeError('OECD: malformed/truncated XML response') from exc
    _require(root.tag == '{' + _NS['m'] + '}' + root_tag, f'expected SDMX {root_tag}, not an error/challenge envelope')
    _require(root.find('.//{*}Footer') is None and root.find('.//{*}Error') is None,
             'provider XML footer/error; no partial data returned')
    return root


def _one(node, path):
    nodes = node.findall(path, _NS)
    _require(len(nodes) == 1, f'expected exactly one {path}')
    return nodes[0]


def _canonical(node):
    # Labels, translations and annotations do not define SDMX coordinates.
    children = [_canonical(c) for c in node
                if c.tag not in {'{' + _NS['c'] + '}' + n for n in ['Name', 'Description', 'Annotations']}]
    return [node.tag, sorted(node.attrib.items()), (node.text or '').strip(),
            sorted(children, key=lambda c: json.dumps(c, sort_keys=True))]


def _digest(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _structure(body, dataset):
    """Validate the pinned schema and selected code meanings, not raw XML bytes."""
    root = _xml(body, 'Structure')
    d = _DATASETS[dataset]
    flow, dsd = _one(root, 'm:Structures/s:Dataflows/s:Dataflow'), _one(root, 'm:Structures/s:DataStructures/s:DataStructure')
    for node, identity in [(flow, d['Flow']), (dsd, d['DSD'])]:
        _require(all(node.get(k) == v for k, v in {'id': identity, 'agencyID': d['Agency'], 'version': d['Version']}.items()),
                 'unexpected pinned dataflow/DSD identity')
    ref = _one(flow, 's:Structure/Ref')
    _require(ref.get('id') == d['DSD'] and ref.get('agencyID') == d['Agency'] and ref.get('version') == d['Version'],
             'dataflow references a different structure')
    dims, attrs = list(_one(dsd, './/s:DimensionList')), list(_one(dsd, './/s:AttributeList'))
    dim_ids = [n.get('id') for n in dims]
    _require(dim_ids == (_RATE_DIMS if dataset == 'financial_market' else _CPI_DIMS), 'unexpected dimension order/identity')
    profiles = [p for p in _REGISTRY.values() if p['Dataset'] == dataset]
    selected = {dim: {p['Country'] if dim == 'REF_AREA' else p['Key'].split('.')[dim_ids.index(dim) - 1]
                      for p in profiles} for dim in dim_ids[:-1]}
    code_lists, labels, domains = [], {}, {}
    for node in dims + attrs:
        coded = node.find('s:LocalRepresentation/s:Enumeration/Ref', _NS)
        if coded is None:
            continue
        matches = [cl for cl in root.findall('.//s:Codelist', _NS)
                   if all(cl.get(k) == coded.get(k) for k in ['id', 'agencyID', 'version'])]
        _require(len(matches) == 1, 'missing/ambiguous referenced codelist')
        code_nodes = matches[0].findall('s:Code', _NS)
        codes = {c.get('id'): c for c in code_nodes}
        _require(len(codes) == len(code_nodes) and None not in codes, 'missing/duplicate codelist code identity')
        wanted = selected.get(node.get('id'), set(codes))
        _require(wanted <= codes.keys(), 'missing admitted codelist codes')
        if node.get('id') in selected:
            code_lists.append([dict(coded.attrib), sorted(wanted)])
        labels[node.get('id')] = {c: next((n.text for n in codes[c].findall('c:Name', _NS) if n.get(_LANG) == 'en'), None) for c in wanted}
        domains[node.get('id')] = set(codes)
    semantic = {'Dimensions': [_canonical(n) for n in dims], 'Attributes': [_canonical(n) for n in sorted(attrs, key=lambda a: a.get('id', ''))],
                'Measure': _canonical(_one(dsd, './/s:MeasureList')), 'Codes': code_lists}
    fingerprint = _digest(semantic)
    _require(fingerprint == _REVIEWED[dataset]['StructureFingerprint'], 'reviewed structural identifiers/relationships changed; review required')
    annotations = [a.findtext('c:AnnotationText', namespaces=_NS) for a in flow.findall('c:Annotations/c:Annotation', _NS)
                   if a.findtext('c:AnnotationType', namespaces=_NS) == 'NonProductionDataflow']
    _require(annotations == ['true'], 'NonProductionDataflow annotation changed; review required')
    stamps = [c.get('validFrom') for c in root.findall('.//s:ContentConstraint', _NS)
              if c.get('type') == 'Actual' and c.get('id') == 'CR_A_' + d['Flow'] and c.get('agencyID') == d['Agency']]
    _require(len(stamps) == 1 and stamps[0], 'missing/ambiguous source update timestamp')
    try:
        stamp = datetime.fromisoformat(stamps[0].replace('Z', '+00:00'))
        _require(stamp.tzinfo is not None, 'source update timestamp has no timezone')
    except ValueError as exc:
        raise RuntimeError('OECD: malformed source update timestamp') from exc
    relationships = {}
    for a in attrs:
        rel = _one(a, 's:AttributeRelationship')
        relationships[a.get('id')] = {'Required': a.get('assignmentStatus') == 'Mandatory',
                                      'Dimensions': [r.get('id') for r in rel.iter('Ref')],
                                      'Domain': domains.get(a.get('id'))}
    return _identity(dataset, fingerprint, stamps[0]), relationships, labels


def _identity(dataset, fingerprint, stamp):
    d = _DATASETS[dataset]
    return {'Dataset': dataset, 'Agency': d['Agency'], 'Dataflow': d['Flow'], 'DatasetVersion': d['Version'],
            'DataStructure': d['DSD'], 'StructureAgency': d['Agency'], 'StructureVersion': d['Version'],
            'StructureFingerprint': fingerprint, 'SourceUpdateTimestamp': stamp,
            'UpdateTimestampSource': 'Actual content constraint ValidFrom (not publication/vintage)', 'NonProductionDataflow': 'true'}


def _reference(body, profile, url, retrieved):
    try:
        reader = csv.DictReader(StringIO(body.decode('utf-8-sig')), strict=True)
        headers = reader.fieldnames
        dims = _RATE_DIMS if profile['Dataset'] == 'financial_market' else _CPI_DIMS
        _require(headers and len(headers) == len(set(headers)) and set(dims + ['STRUCTURE', 'STRUCTURE_ID', 'ACTION']) <= set(headers),
                 'invalid reference CSV columns')
        fixed = dict(zip(dims[:-1], [profile['Country'], *profile['Key'].split('.')]))
        records = []
        for count, row in enumerate(reader, 1):
            _require(count <= _MAX_ROWS and None not in row and all(v is not None for v in row.values()), 'malformed/excessive reference rows')
            _require(row['STRUCTURE'] == 'DATAFLOW' and row['STRUCTURE_ID'] == _flow_id(profile['Dataset']) and row['ACTION'] == 'I', 'reference dataflow/action mismatch')
            _require(all(row[k] in (v, '~') for k, v in fixed.items()) and row['TIME_PERIOD'] == '~', 'reference attachment outside requested profile')
            attachment = [{'Dimension': k, 'Code': row[k]} for k in dims]
            for field, text in row.items():
                if field not in dims and field.isupper() and field not in {'STRUCTURE', 'STRUCTURE_ID', 'STRUCTURE_NAME', 'ACTION'} and text:
                    records.append({'Field': field, 'Text': text, 'Language': None, 'Attachment': attachment,
                                    'SourceURL': url, 'RetrievedAt': retrieved})

        _require(records, 'empty reference metadata response')
        # Reference responses are selection-specific. Validate applicable source
        # evidence rather than hashing an index/YoY snapshot for every variant.
        country_records = [r for r in records if any(a['Dimension'] == 'REF_AREA' and
                           a['Code'] == profile['Country'] for a in r['Attachment'])]
        _require(country_records, 'missing country-specific source evidence')

        def words(text):
            english = re.search(r'(?:^|,)en:"(.*?)(?=",[a-z]{2}:|"$)', text, re.S)
            text = english.group(1) if english else text
            return re.sub(r'[^a-z0-9]+', ' ', re.sub(r'<[^>]*>', ' ', unescape(text)).casefold()).strip()

        # Preserve every raw record, including harmless prose/translation updates.
        # Unreviewed rights notices still require review before returning data.
        for record in records:
            _require(not re.search(r'\b(?:copyright|licen[cs]e|redistribut\w*|prohibit\w*|confidential\w*|permission|commercial use)\b',
                                   words(record['Text'])), 'unreviewed source rights/restriction notice; review required')
        source_pattern = (r'\bfederal reserve board\b|\bboard of governors\b.*\bfederal reserve\b'
                          if profile['Classification'] is None else
                          r'\bbureau of labor statistics\b|\bbls\b' if profile['Country'] == 'USA' else
                          r'\bstatistics canada\b|\bstatcan\b')
        sources = [r for r in country_records if r['Field'] == 'DISS_ORG']
        _require(profile['Country'] == 'CAN' or sources, 'missing reviewed source institution')
        for record in sources:
            _require(re.search(source_pattern, words(record['Text'])), 'source institution changed; review required')
        if profile['Classification'] is None:
            definitions = [r for r in country_records if r['Field'] in {'DATA_COMP', 'STAT_CONC_DEF'}]
            _require(any(r['Field'] == 'DATA_COMP' for r in definitions), 'missing USA yield compilation definition')
            for record in definitions:
                text = words(record['Text'])
                _require(re.search(r'\b(?:10|ten) years?\b', text), 'USA yield maturity changed; expected ten years')
                if record['Field'] == 'DATA_COMP':
                    _require(all(re.search(pattern, text) for pattern in
                                 [r'\bmonth(?:ly)?\b', r'\b(?:averag\w*|mean)\b', r'\bdaily\b']),
                             'USA yield period basis changed; expected monthly averages of daily yields')
        elif profile['Country'] == 'USA':
            for record in country_records:
                if record['Field'] == 'DATA_SOURCE':
                    text = words(record['Text'])
                    _require('all items' in text and ('urban' in text or 'cpi u' in text) and
                             (re.search(r'\b(?:not|non) seasonally adjusted\b', text) or 'unadjusted' in text),
                             'USA CPI source basket/adjustment changed; review required')
        return records
    except (UnicodeError, csv.Error) as exc:
        raise RuntimeError('OECD: malformed/truncated reference CSV') from exc


def _values(node, path, allowed):
    containers = node.findall(path, _NS)
    _require(len(containers) <= 1, 'duplicate SDMX key/attribute container')
    values = {}
    for container in containers:
        for v in container:
            _require(v.tag == '{' + _NS['g'] + '}Value' and v.get('id') in allowed and v.get('id') not in values,
                     'unknown/duplicate SDMX dimension or attribute')
            values[v.get('id')] = v.get('value')
    return values


def _children(node, prefix, allowed):
    _require(all(child.tag in {'{' + _NS[prefix] + '}' + n for n in allowed} for child in node), 'unexpected SDMX serialization')


def _observations(body, indicator, countries, grid, relationships):
    profile = _REGISTRY[indicator]
    dataset = profile['Dataset']
    d = _DATASETS[dataset]
    root = _xml(body, 'GenericData')
    header = _one(root, 'm:Header')
    structure = _one(header, 'm:Structure')
    _require(structure.get('dimensionAtObservation') == 'TIME_PERIOD', 'unexpected observation dimension')
    ref = _one(structure, 'c:StructureUsage/Ref')
    _require(ref.get('id') == d['Flow'] and ref.get('agencyID') == d['Agency'] and ref.get('version') == d['Version'], 'observation dataflow identity mismatch')
    _require(header.findtext('m:DataSetID', namespaces=_NS) == d['DSD'] and header.findtext('m:Test', namespaces=_NS) == 'false', 'wrong dataset/test payload')
    ds = _one(root, 'm:DataSet')
    _require(ds.get('structureRef') == structure.get('structureID') and ds.get('action') == 'Information', 'unexpected dataset structure/action')
    _children(ds, 'g', ['Attributes', 'Series', 'Group'])
    dims = _RATE_DIMS if dataset == 'financial_market' else _CPI_DIMS
    fixed = dict(zip(dims[1:-1], profile['Key'].split('.')))
    groups = []
    for group in ds.findall('g:Group', _NS):
        _children(group, 'g', ['GroupKey', 'Attributes'])
        key = _values(group, 'g:GroupKey', dims[:-1])
        _require(key and all(k == 'REF_AREA' and v in countries or k in fixed and fixed[k] == v for k, v in key.items()), 'unexpected group dimensions')
        groups.append((key, _values(group, 'g:Attributes', relationships)))
    dataset_attrs = _values(ds, 'g:Attributes', relationships)
    rows, seen, metadata, assignments = [], set(), {c: [] for c in countries}, {}
    for series in ds.findall('g:Series', _NS):
        _children(series, 'g', ['SeriesKey', 'Attributes', 'Obs'])
        key = _values(series, 'g:SeriesKey', dims[:-1])
        _require(set(key) == set(dims[:-1]) and key.get('REF_AREA') in countries
                 and all(key.get(k) == v for k, v in fixed.items()), 'unexpected economic/country/frequency dimensions')
        series_attrs = _values(series, 'g:Attributes', relationships)
        for obs in series.findall('g:Obs', _NS):
            _children(obs, 'g', ['ObsDimension', 'ObsValue', 'Attributes'])
            _require(len(rows) < _MAX_ROWS, 'observation row limit exceeded')
            dim = _one(obs, 'g:ObsDimension')
            period = dim.get('value')
            _require(dim.get('id') in (None, 'TIME_PERIOD') and period in grid, 'invalid/out-of-range observation period')
            identity = tuple(key[k] for k in dims[:-1]) + (period,)
            _require(identity not in seen, 'duplicate full observation/economic identity')
            seen.add(identity)
            raw = _one(obs, 'g:ObsValue').get('value')
            if raw is None or raw == '':
                value = float('nan')
            else:
                _require(bool(re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?', raw)), 'malformed observation number')
                value = float(raw)
                _require(math.isfinite(value), 'nonfinite observation value')
            layers = [('Dataset', dataset_attrs)] + [('Group', a) for k, a in groups if all(key[n] == v for n, v in k.items())]
            layers += [('Series', series_attrs), ('Observation', _values(obs, 'g:Attributes', relationships))]
            effective = {}
            country = key['REF_AREA']
            for level, attrs in layers:
                for attribute, code in attrs.items():
                    rel = relationships[attribute]
                    _require((code is None and not rel['Required']) or
                             (code is not None and (rel['Domain'] is None or code in rel['Domain'])),
                             f'invalid {attribute} code')
                    _require(attribute not in effective or effective[attribute] == code, f'contradictory {attribute} assignments')
                    effective[attribute] = code
                    coordinates = tuple((n, identity if n == 'OBS_VALUE' else key[n]) for n in rel['Dimensions'])
                    assignment = (attribute, coordinates)
                    _require(assignment not in assignments or assignments[assignment] == code, f'contradictory scoped {attribute} assignments')
                    assignments[assignment] = code
                    record = {'Attribute': attribute, 'Code': code, 'AttachmentLevel': level,
                              'AttachmentDimensions': rel['Dimensions'], 'Periods': [] if level == 'Dataset' else [period]}
                    records = metadata[country]
                    same = next((a for a in records if all(a[k] == record[k] for k in record if k != 'Periods')), None)
                    if same is None:
                        records.append(record)
                    elif period not in same['Periods'] and level != 'Dataset':
                        same['Periods'].append(period)
            _require(all(not r['Required'] or effective.get(k) is not None for k, r in relationships.items()), 'missing mandatory SDMX attribute')
            _require(effective.get('DURABILITY') is None, 'new CPI durability assignment changes reviewed basket meaning; review required')
            multiplier = effective.get('UNIT_MULT')
            _require(multiplier in (None, '0') if profile['Classification'] else multiplier == '0', 'contradictory/unknown source multiplier')
            base = effective.get('BASE_PER')
            _require(base == profile['IndexReferencePeriod'], 'missing/changed/unexpected index reference base')
            rows.append({'Country': country, 'CountryName': profile['CountryName'], 'Indicator': indicator,
                         'Period': period, 'Frequency': 'M', 'Value': value, 'Unit': profile['Unit'],
                         'UnitName': profile['UnitName'], 'UnitMultiplier': int(multiplier) if multiplier is not None else None,
                         'Transformation': profile['Transformation'], 'Adjustment': profile['Adjustment'],
                         'Classification': profile['Classification'], 'IndexReferencePeriod': base,
                         'ObservationStatus': effective.get('OBS_STATUS')})
    _require(rows, 'empty XML observations without verified NoRecordsFound evidence')
    rows.sort(key=lambda r: (countries.index(r['Country']), r['Period']))
    for records in metadata.values():
        for record in records:
            record['Periods'].sort()
    return _frame(rows, _S), metadata


def _rights(indicator, profile):
    country = profile['Country']
    yield_series = profile['Classification'] is None
    contributor = 'Federal Reserve Board; US Treasury' if yield_series else 'Bureau of Labor Statistics' if country == 'USA' else 'Statistics Canada; OECD calculations'
    terms = 'https://www.federalreserve.gov/disclaimer.htm' if yield_series else 'https://www.bls.gov/opub/copyright-information.htm' if country == 'USA' else 'https://www.statcan.gc.ca/en/terms-conditions/open-licence'
    notice = 'Credit OECD and ' + contributor + '.'
    if country == 'CAN':
        notice += ' Adapted from Statistics Canada, Consumer Price Index, reference periods shown in the observations. This does not constitute an endorsement by Statistics Canada of this product.'
    return {'Contributor': contributor, 'Country': country, 'Indicator': indicator, 'OECDTermsURL': _TERMS,
            'SourceTermsURL': terms, 'Citation': f"OECD, {_DATASETS[profile['Dataset']]['Name']}, {_source_url(profile['Dataset'])}",
            'RequiredNotice': notice,
            'Decision': 'Selected statistical outputs reusable with source attribution; source rights do not become MIT.',
            'Rationale': 'INFERENCE: OECD national compilation source table plus current Statistics Canada publications and numerical corroboration; exact DISS_ORG is absent. All-items only.' if country == 'CAN' else 'Reviewed contributor metadata and public-domain statistical-output policy; excludes logos/vendor inputs.'}


def _series_metadata(indicator):
    p = _REGISTRY[indicator]
    dataset = p['Dataset']
    dims = _RATE_DIMS if dataset == 'financial_market' else _CPI_DIMS
    start = '2026-01' if p['Country'] == 'CAN' else '2024-01'
    end = '2026-03' if p['Country'] == 'CAN' else '2024-03'
    return {'Country': p['Country'], 'Indicator': indicator, 'Definition': p['Description'],
            'Instrument': 'US Treasury constant-maturity yield curve' if dataset == 'financial_market' else None,
            'Maturity': '10 years' if dataset == 'financial_market' else None,
            'PeriodBasis': 'Monthly average of daily annualized yields' if dataset == 'financial_market' else 'Monthly national all-items price measurement',
            'SourceOrganizations': _rights(indicator, p)['Contributor'].split('; '),
            'FixedDimensions': [{'Dimension': n, 'Code': v} for n, v in zip(dims[1:-1], p['Key'].split('.'))],
            'ScaleVerification': 'SourceMultiplierAssigned' if dataset == 'financial_market' else 'AuthoritativeNativeScale',
            'ScaleEvidenceURLs': _REVIEWED[dataset]['ScaleEvidenceURLs'],
            'ReferenceMetadata': _REVIEWED[dataset]['ReferenceMetadata'], 'Attributes': [],
            'AvailabilityEvidence': {'Type': 'ObservedInVerifiedWindow', 'StartPeriod': start, 'EndPeriod': end,
                                     'SourceURL': _REVIEWED[dataset]['ObservationURL'], 'RetrievedAt': _REVIEWED[dataset]['RetrievedAt']}}


def _attrs(frame, indicators, request, *, live=False):
    datasets = sorted({_REGISTRY[i]['Dataset'] for i in indicators})
    warnings = ['Bundled availability evidence covers sample windows only (USA 2024-01..03; CAN 2026-01..03), not historical endpoints.',
                'NonProductionDataflow=true has unresolved OECD lifecycle meaning; experimental compatibility, no SLA.',
                'Retrieval times and structure versions are not publication dates or information vintages.']
    if any(_REGISTRY[i]['Classification'] for i in indicators):
        warnings.append('Reviewed CPI source responses omit UNIT_MULT: UnitMultiplier remains unknown (pd.NA); native scale is independently corroborated, not an inferred exponent of zero.')
    if any(_REGISTRY[i]['Country'] == 'CAN' for i in indicators):
        warnings.append('Canada contributor linkage is an INFERENCE, limited to all-items: exact DISS_ORG absent; OECD warns of aggregation/rounding differences from official Canadian CPI.')
    if any(_REGISTRY[i]['Dataset'] == 'consumer_prices_coicop1999' for i in indicators):
        warnings.append('OECD notes USA COICOP calculations can differ in scope/aggregation from official BLS indexes.')
    if live:
        warnings.append('Delivery is NotIndependentlyCounted; clean EOF cannot prove all requested rows/history were delivered. Histories may revise.')
    frame.attrs = deepcopy({'Provider': 'OECD', 'Request': request,
        'Provenance': {'RetrievedAt': None, 'RequestURLs': [], 'PayloadSHA256': [],
                       'Datasets': [_identity(d, _REVIEWED[d]['StructureFingerprint'], _REVIEWED[d]['SourceUpdateTimestamp']) for d in datasets],
                       'SourceURLs': list(dict.fromkeys([_TERMS, *[_source_url(d) for d in datasets],
                                                       *[u for d in datasets for u in _REVIEWED[d]['ScaleEvidenceURLs']]])),
                       'Citations': [_rights(i, _REGISTRY[i])['Citation'] for i in indicators],
                       'Rights': [_rights(i, _REGISTRY[i]) for i in indicators]},
        'SeriesMetadata': [_series_metadata(i) for i in indicators], 'Coverage': [],
        'Completeness': {'Transport': 'Validated' if live else 'NotApplicable', 'Scope': 'Validated' if live else 'NotApplicable',
                         'Delivery': 'NotIndependentlyCounted' if live else 'NotApplicable', 'ReturnedObservations': len(frame),
                         'ProviderObservations': None, 'History': 'ObservedCoverageOnly' if live else 'NotApplicable'},
        'MetadataWarnings': warnings})
    return frame


def get_oecd_datasets() -> pd.DataFrame:
    """List the three curated OECD datasets without making HTTP requests.

    Returns a DataFrame: Dataset, DatasetName, Frequency, SourceURL (strings).
    Only the seven reviewed USA/CAN profiles are represented; this is not the
    full OECD catalogue. See get_oecd_indicators() to discover accepted IDs.
    Source rights and dated evidence are preserved in DataFrame.attrs.
    """
    rows = [{'Dataset': d, 'DatasetName': _DATASETS[d]['Name'], 'Frequency': 'M', 'SourceURL': _source_url(d)} for d in sorted(_DATASETS)]
    return _attrs(_frame(rows, _D), sorted(_REGISTRY), {'Requested': {}, 'Resolved': {'Datasets': sorted(_DATASETS), 'Frequency': 'M'}})


def get_oecd_indicators(dataset: str | None = None, search: str | None = None) -> pd.DataFrame:
    """List seven reviewed monthly indicators, optionally filtered offline.

    dataset: None (all), financial_market, consumer_prices_coicop1999 or
        consumer_prices_coicop2018; exact case-sensitive ID, without trimming.
    search: None or trimmed nonblank literal case-insensitive substring of
        ID, name, description, dataset or unit. Both filters combine with AND.
    Returns the documented 12-column typed table, including unknown CPI
    UnitMultiplier and classification. No matches gives a typed empty table.
    Raises ValueError for invalid arguments. See docs/oecd.md for data rights.
    """
    if dataset is not None and (not isinstance(dataset, str) or dataset not in _DATASETS):
        raise ValueError('dataset must be None or one of: ' + ', '.join(sorted(_DATASETS)))
    term = _search(search)
    indicators = [i for i, p in sorted(_REGISTRY.items()) if (dataset is None or p['Dataset'] == dataset)
                  and (term is None or any(term in str(v).casefold() for v in [i, p['IndicatorName'], p['Description'], p['Dataset'], p['Unit'], p['UnitName']]))]
    rows = [{'Indicator': i, 'Frequency': 'M', **{c: _REGISTRY[i][c] for c in _I if c not in {'Indicator', 'Frequency'}}} for i in indicators]
    return _attrs(_frame(rows, _I), indicators, {'Requested': {'Dataset': dataset, 'Search': search}, 'Resolved': {'Dataset': dataset, 'Datasets': sorted({_REGISTRY[i]['Dataset'] for i in indicators}), 'Indicators': indicators, 'Frequency': 'M'}})


def get_oecd_countries(indicator: str, *, include_aggregates: bool = False, search: str | None = None) -> pd.DataFrame:
    """Discover the admitted country for an exact indicator, without HTTP.

    indicator: exact ID from get_oecd_indicators(); USA for yields/CPI1999,
        CAN for CPI2018. No other countries are currently admitted.
    include_aggregates: exact bool, default False; True adds none at present.
    search: None or trimmed literal case-insensitive substring of code/name.
    Returns six string columns; VerifiedStartPeriod/VerifiedEndPeriod describe
    a sample window, never full historical endpoints. Empty search results
    retain the schema. Raises ValueError for invalid argument values.
    """
    p = _profile(indicator)
    if type(include_aggregates) is not bool:
        raise ValueError('include_aggregates must be exactly bool (False or True)')
    term = _search(search)
    evidence = _series_metadata(indicator)['AvailabilityEvidence']
    rows = [] if term is not None and not any(term in p[k].casefold() for k in ['Country', 'CountryName']) else [
        {'Country': p['Country'], 'CountryName': p['CountryName'], 'GeographyType': 'Country', 'Availability': evidence['Type'],
         'VerifiedStartPeriod': evidence['StartPeriod'], 'VerifiedEndPeriod': evidence['EndPeriod']}]
    return _attrs(_frame(rows, _C), [indicator] if rows else [], {'Requested': {'Indicator': indicator, 'IncludeAggregates': include_aggregates, 'Search': search},
                  'Resolved': {'Indicator': indicator, 'Dataset': p['Dataset'], 'Frequency': 'M'}})


def get_oecd_series(indicator: str, countries: str | list[str] | tuple[str, ...], start_period: str, end_period: str) -> pd.DataFrame:
    """Retrieve a bounded monthly OECD series with source values unchanged.

    indicator: exact ID from get_oecd_indicators(), fixing dataset and meaning.
    countries: exact USA or CAN as admitted by get_oecd_countries(indicator),
        or list/tuple of 1..20 distinct codes; no names, aliases or aggregates.
    start_period, end_period: inclusive ASCII YYYY-MM (1000..9999), ordered,
        at most 600 months and 12000 country-month cells. No frequency option.
    Returns the documented 14-column table and seven JSON-compatible attrs.
    CPI multipliers remain unknown when absent; no inflation, scale or base
    calculations are performed. 4.06 in USA yields means 4.06% per annum.
    Raises ValueError for local input errors; RuntimeError for access, budget,
    deadline, malformed data, duplicate keys or changed financial metadata.
    Requires a permitted non-VPN connection. No retries/redirects or fallback.
    Delivery is NotIndependentlyCounted; history is ObservedCoverageOnly.
    """
    p = _profile(indicator)
    requested_countries = list(countries) if isinstance(countries, (list, tuple)) else countries
    countries, grid = _arguments(p, countries, start_period, end_period)
    deadline = monotonic() + _DEADLINE
    urls = _urls(p, countries, start_period, end_period)
    payloads = []

    def fetch(url, mime):
        body, response = _fetch(url, deadline)
        payloads.append({'URL': url, 'SHA256': sha256(body).hexdigest()})
        _require(response['Status'] == 404 or response['ContentType'].split(';', 1)[0].strip().lower() == mime, 'wrong SDMX representation MIME')
        return body, response

    body, response = fetch(urls[0], 'application/vnd.sdmx.structure+xml')
    _require(response['Status'] == 200, 'required structure unavailable; no stale metadata fallback')
    identity, relationships, labels = _structure(body, p['Dataset'])
    body, response = fetch(urls[1], 'application/vnd.sdmx.data+csv')
    _require(response['Status'] == 200, 'required source reference metadata unavailable')
    retrieved = datetime.now(timezone.utc).isoformat()
    references = _reference(body, p, urls[1], retrieved)
    body, response = fetch(urls[2], 'application/vnd.sdmx.genericdata+xml')
    no_data = response['Status'] == 404 and body == b'NoRecordsFound'
    if no_data:
        frame, attributes = _frame([], _S), {c: [] for c in countries}
    else:
        frame, attributes = _observations(body, indicator, countries, grid, relationships)
    _require(monotonic() < deadline, 'overall request deadline exceeded; no partial result returned')
    _attrs(frame, [indicator], {'Requested': {'Indicator': indicator, 'Countries': requested_countries, 'StartPeriod': start_period, 'EndPeriod': end_period},
                              'Resolved': {'Indicator': indicator, 'Dataset': p['Dataset'], 'Countries': countries, 'Frequency': 'M'}}, live=True)
    provenance = frame.attrs['Provenance']
    provenance.update({'RetrievedAt': datetime.now(timezone.utc).isoformat(), 'RequestURLs': list(urls), 'PayloadSHA256': payloads, 'Datasets': [identity]})
    provenance['Citations'] = [c + f", accessed {provenance['RetrievedAt']}" for c in provenance['Citations']]
    if p['Country'] == 'CAN':
        rights = provenance['Rights'][0]
        rights['RequiredNotice'] = rights['RequiredNotice'].replace('reference periods shown in the observations', f'{start_period} through {end_period}')
    metadata = frame.attrs['SeriesMetadata'][0]
    metadata.update({'ReferenceMetadata': references, 'Attributes': attributes[p['Country']], 'StructureLabels': labels})
    if no_data:
        provenance['NoDataEvidence'] = {'URL': urls[2], 'Status': 404, 'Body': 'NoRecordsFound'}
        frame.attrs['MetadataWarnings'].append('Exact scoped query returned verified HTTP 404 text/plain NoRecordsFound; no observations fabricated.')
    for country in countries:
        subset = frame.loc[frame.Country.eq(country)]
        returned = subset.Period.tolist()
        frame.attrs['Coverage'].append({'Country': country, 'ReturnedPeriods': returned,
            'NullPeriods': subset.loc[subset.Value.isna(), 'Period'].tolist(), 'OmittedPeriods': [m for m in grid if m not in returned],
            'FirstReturnedPeriod': returned[0] if returned else None, 'LastReturnedPeriod': returned[-1] if returned else None})
    _require(monotonic() < deadline, 'overall request deadline exceeded; no partial result returned')
    return frame


# Reviewed semantic fingerprints and source evidence from Stage 1C (2026-11-29).
# Bundled evidence dates are never presented as fresh catalogue retrievals.
_REVIEWED = {'consumer_prices_coicop1999': {'StructureFingerprint': 'd34bcede054d7b3e4435e659bfbe27ae23d1b3881ed116424b764627aa569348',
                                'SourceUpdateTimestamp': '2026-11-26T04:52:23Z',
                                'ScaleEvidenceURLs': ['https://www.oecd.org/en/data/insights/data-explainers/2024/07/consumer-price-indices-frequently-asked-questions-faqs.html',
                                                      'https://www.bls.gov/regions/northeast/data/consumerpriceindex_us_table.htm',
                                                      'https://www.bls.gov/help/column.htm'],
                                'ReferenceMetadata': [{'Field': 'COVERAGE',
                                                       'Text': 'en:"U.S. city average (75 urban areas)\n'
                                                               '\n'
                                                               'All items",fr:"U.S. city average (75 urban '
                                                               'areas)\n'
                                                               '\n'
                                                               'All items"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'DATA_COMP',
                                                       'Text': 'en:"Percentage change: calculated by the '
                                                               'OECD. Contributions to annual inflation: '
                                                               'OECD estimates",fr:"Percentage change: '
                                                               'calculated by the OECD. Contributions to '
                                                               'annual inflation: OECD estimates"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'DATA_SOURCE',
                                                       'Text': 'en:"CPI-All Urban Consumers - U.S. city '
                                                               'average All items Not Seasonally Adjusted\n'
                                                               '\n'
                                                               'Monthly",fr:"CPI-All Urban Consumers - U.S. '
                                                               'city average All items Not Seasonally '
                                                               'Adjusted\n'
                                                               '\n'
                                                               'Monthly"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'DISS_ORG',
                                                       'Text': 'en:"Bureau of Labor Statistics (BLS) '
                                                               'BLS-CPI",fr:"Bureau of Labor Statistics '
                                                               '(BLS) BLS-CPI"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'SEASONAL_ADJUST',
                                                       'Text': 'en:"No",fr:"No"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'STAT_CONC_DEF',
                                                       'Text': 'en:"Index series starts in January 1955\n'
                                                               '\n'
                                                               'Classification of expenditures on '
                                                               'consumption products as defined by the US '
                                                               'BLS",fr:"Index series starts in January '
                                                               '1955\n'
                                                               '\n'
                                                               'Classification of expenditures on '
                                                               'consumption products as defined by the US '
                                                               'BLS"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': 'N'},
                                                                      {'Dimension': 'MEASURE', 'Code': 'CPI'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '_T'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'COVERAGE',
                                                       'Text': 'en:"U.S. city average (75 urban '
                                                               'areas)",fr:"U.S. city average (75 urban '
                                                               'areas)"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'DATA_COMP',
                                                       'Text': 'en:"Percentage change: calculated by the '
                                                               'OECD. Contributions to annual inflation: '
                                                               'OECD estimates",fr:"Percentage change: '
                                                               'calculated by the OECD. Contributions to '
                                                               'annual inflation: OECD estimates"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'DISS_ORG',
                                                       'Text': 'en:"Bureau of Labor Statistics (BLS) '
                                                               'BLS-CPI",fr:"Bureau of Labor Statistics '
                                                               '(BLS) BLS-CPI"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'REC_USE_LIM',
                                                       'Text': 'For the United States, CPI inflation data '
                                                               'according to COICOP are calculated by the US '
                                                               'BLS outside of the official production '
                                                               'system. Additionally, they differ from the '
                                                               'official indexes published by the BLS in '
                                                               'both scope and aggregation. Therefore, some '
                                                               'statistical discrepancy between headline '
                                                               'year-on-year inflation and its expenditure '
                                                               'components may be observed for this '
                                                               'country, ',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'SEASONAL_ADJUST',
                                                       'Text': 'en:"No",fr:"No"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'},
                                                      {'Field': 'STAT_CONC_DEF',
                                                       'Text': 'en:"The contributions to annual inflation '
                                                               'are calculated in order to ensure their '
                                                               'additivity: the all-items annual inflation '
                                                               'rate can be decomposed into the sum of the '
                                                               'contributions of the 12 COICOP divisions. '
                                                               'Residual is equal to the difference between '
                                                               'all-items annual inflation rate and the sum '
                                                               'of the contributions of the 12 COICOP '
                                                               'divisions and may be due to rounding '
                                                               'issue.",fr:"The contributions to annual '
                                                               'inflation are calculated in order to ensure '
                                                               'their additivity: the all-items annual '
                                                               'inflation rate can be decomposed into the '
                                                               'sum of the contributions of the 12 COICOP '
                                                               'divisions. Residual is equal to the '
                                                               'difference between all-items annual '
                                                               'inflation rate and the sum of the '
                                                               'contributions of the 12 COICOP divisions and '
                                                               'may be due to rounding issue."',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'USA'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES@DF_PRICES_ALL/1.0/USA.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:25:48.423026+00:00'}],
                                'ObservationURL': 'https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES@DF_PRICES_ALL,1.0/USA.M.N.CPI.IX+PA+PC._T.N._Z+GY+G1?startPeriod=2024-01&endPeriod=2024-03&format=genericdata',
                                'RetrievedAt': '2026-11-29T08:00:43.382684+00:00'},
 'consumer_prices_coicop2018': {'StructureFingerprint': '0767346de47bbf69adbd650a27dd1b5c4a92263865975ed933a2b01d27b4af5e',
                                'SourceUpdateTimestamp': '2026-11-27T04:53:23Z',
                                'ScaleEvidenceURLs': ['https://www.oecd.org/en/data/insights/data-explainers/2024/07/consumer-price-indices-frequently-asked-questions-faqs.html',
                                                      'https://www.oecd.org/content/dam/oecd/en/data/methods/CPI-G20-methodology.pdf',
                                                      'https://www150.statcan.gc.ca/n1/pub/62-001-x/2016003/t040-eng.htm',
                                                      'https://www150.statcan.gc.ca/n1/daily-quotidien/260217/t001a-eng.htm',
                                                      'https://www150.statcan.gc.ca/n1/daily-quotidien/260316/t001a-eng.htm',
                                                      'https://www150.statcan.gc.ca/n1/daily-quotidien/260420/t001a-eng.htm'],
                                'ReferenceMetadata': [{'Field': 'DATA_COMP',
                                                       'Text': 'en:"Percentage change: calculated by the '
                                                               'OECD. Contributions to annual inflation: '
                                                               'OECD estimates",fr:"Variation en '
                                                               "pourcentage: calculée par l'OCDE "
                                                               "Contributions à l'inflation annuelle: "
                                                               'estimation de l\'OCDE"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'CAN'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL/1.0/CAN.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2026-01+le:2026-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:26:58.136276+00:00'},
                                                      {'Field': 'REC_USE_LIM',
                                                       'Text': 'en:"Data are not directly comparable to the '
                                                               'official Canadian CPI due to differences in '
                                                               'aggregation structure and rounding.",fr:"Les '
                                                               'données ne sont pas directement comparables '
                                                               "avec l'IPC officiel canadien en raison de "
                                                               "différence dans la structure d'agrégation et "
                                                               'd\'arrondis"',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'CAN'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL/1.0/CAN.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2026-01+le:2026-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:26:58.136276+00:00'},
                                                      {'Field': 'STAT_CONC_DEF',
                                                       'Text': 'en:"The contributions to annual inflation '
                                                               'are calculated in order to ensure their '
                                                               'additivity: the all-items annual inflation '
                                                               'rate can be decomposed into the sum of the '
                                                               'contributions of the 13 COICOP divisions. '
                                                               'Residual is equal to the difference between '
                                                               'all-items annual inflation rate and the sum '
                                                               'of the contributions of the 13 COICOP '
                                                               'divisions and may be due to rounding '
                                                               'issue.",fr:"The contributions to annual '
                                                               'inflation are calculated in order to ensure '
                                                               'their additivity: the all-items annual '
                                                               'inflation rate can be decomposed into the '
                                                               'sum of the contributions of the 13 COICOP '
                                                               'divisions. Residual is equal to the '
                                                               'difference between all-items annual '
                                                               'inflation rate and the sum of the '
                                                               'contributions of the 13 COICOP divisions and '
                                                               'may be due to rounding issue."',
                                                       'Language': None,
                                                       'Attachment': [{'Dimension': 'REF_AREA',
                                                                       'Code': 'CAN'},
                                                                      {'Dimension': 'FREQ', 'Code': '~'},
                                                                      {'Dimension': 'METHODOLOGY',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'MEASURE', 'Code': '~'},
                                                                      {'Dimension': 'UNIT_MEASURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'EXPENDITURE',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'ADJUSTMENT',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TRANSFORMATION',
                                                                       'Code': '~'},
                                                                      {'Dimension': 'TIME_PERIOD',
                                                                       'Code': '~'}],
                                                       'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.TPS/DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL/1.0/CAN.M.N.CPI.PA._T.N.GY?c%5BTIME_PERIOD%5D=ge:2026-01+le:2026-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                                       'RetrievedAt': '2026-11-29T07:26:58.136276+00:00'}],
                                'ObservationURL': 'https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_PRICES_COICOP2018@DF_PRICES_C2018_ALL,1.0/CAN.M.N.CPI.IX+PA+PC._T.N._Z+GY+G1?startPeriod=2026-01&endPeriod=2026-03&format=genericdata',
                                'RetrievedAt': '2026-11-29T08:01:08.487739+00:00'},
 'financial_market': {'StructureFingerprint': 'a2d4654c2e3e2c5d265e7e32dc643811937a0c362946a65b89b64e4b5639cfa7',
                      'SourceUpdateTimestamp': '2026-11-26T23:47:38Z',
                      'ScaleEvidenceURLs': ['https://www.federalreserve.gov/publications/April-2024-financial-stability-report-accessibility-tables.htm'],
                      'ReferenceMetadata': [{'Field': 'DATA_COMP',
                                             'Text': 'en:"US Government securities dealers report composite '
                                                     'quotes on the most actively traded, marketable '
                                                     'treasury securities to the Federal Reserve Bank of New '
                                                     'York. The US Treasury Department uses these data to '
                                                     'construct a yield curve each business day. Yield '
                                                     'values are then read from the curve at fixed '
                                                     'maturities including 10 years. Monthly data are '
                                                     'averages of daily rates. ",fr:"Les vendeurs des titres '
                                                     "d'État fournissent au Banque de réserve fédérale de "
                                                     'New York des cotations composites sur les titres les '
                                                     'plus échangés sur le marché secondaire. De ces données '
                                                     'le Département du trésor des É-U construit une courbe '
                                                     'de rendement pour chaque jour ouvrable, de laquelle il '
                                                     'est ensuite possible de lire le rendement pour chaque '
                                                     'maturité, y compris celle de 10 ans. Les données '
                                                     'mesnuelles sont les moyennes des taux journaliers. "',
                                             'Language': None,
                                             'Attachment': [{'Dimension': 'REF_AREA', 'Code': 'USA'},
                                                            {'Dimension': 'FREQ', 'Code': '~'},
                                                            {'Dimension': 'MEASURE', 'Code': 'IRLT'},
                                                            {'Dimension': 'UNIT_MEASURE', 'Code': 'PA'},
                                                            {'Dimension': 'ACTIVITY', 'Code': '~'},
                                                            {'Dimension': 'ADJUSTMENT', 'Code': '~'},
                                                            {'Dimension': 'TRANSFORMATION', 'Code': '~'},
                                                            {'Dimension': 'TIME_HORIZ', 'Code': '~'},
                                                            {'Dimension': 'METHODOLOGY', 'Code': '~'},
                                                            {'Dimension': 'TIME_PERIOD', 'Code': '~'}],
                                             'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.STES/DSD_STES@DF_FINMARK/4.0/USA.M.IRLT.PA._Z._Z._Z._Z.N?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                             'RetrievedAt': '2026-11-29T07:25:51.003180+00:00'},
                                            {'Field': 'DISS_ORG',
                                             'Text': 'en:"Federal Reserve Board, US",fr:"Réserve fédérale '
                                                     'des États-Unis"',
                                             'Language': None,
                                             'Attachment': [{'Dimension': 'REF_AREA', 'Code': 'USA'},
                                                            {'Dimension': 'FREQ', 'Code': '~'},
                                                            {'Dimension': 'MEASURE', 'Code': 'IRLT'},
                                                            {'Dimension': 'UNIT_MEASURE', 'Code': 'PA'},
                                                            {'Dimension': 'ACTIVITY', 'Code': '~'},
                                                            {'Dimension': 'ADJUSTMENT', 'Code': '~'},
                                                            {'Dimension': 'TRANSFORMATION', 'Code': '~'},
                                                            {'Dimension': 'TIME_HORIZ', 'Code': '~'},
                                                            {'Dimension': 'METHODOLOGY', 'Code': '~'},
                                                            {'Dimension': 'TIME_PERIOD', 'Code': '~'}],
                                             'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.STES/DSD_STES@DF_FINMARK/4.0/USA.M.IRLT.PA._Z._Z._Z._Z.N?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                             'RetrievedAt': '2026-11-29T07:25:51.003180+00:00'},
                                            {'Field': 'STAT_CONC_DEF',
                                             'Text': 'en:"Data refer to yields on government securities with '
                                                     'outstanding maturities of 10 years.",fr:"Les données '
                                                     "se réfèrent aux rendements sur les titres d'État ayant "
                                                     'une durée de vie résiduelle de 10 ans."',
                                             'Language': None,
                                             'Attachment': [{'Dimension': 'REF_AREA', 'Code': 'USA'},
                                                            {'Dimension': 'FREQ', 'Code': '~'},
                                                            {'Dimension': 'MEASURE', 'Code': 'IRLT'},
                                                            {'Dimension': 'UNIT_MEASURE', 'Code': 'PA'},
                                                            {'Dimension': 'ACTIVITY', 'Code': '~'},
                                                            {'Dimension': 'ADJUSTMENT', 'Code': '~'},
                                                            {'Dimension': 'TRANSFORMATION', 'Code': '~'},
                                                            {'Dimension': 'TIME_HORIZ', 'Code': '~'},
                                                            {'Dimension': 'METHODOLOGY', 'Code': '~'},
                                                            {'Dimension': 'TIME_PERIOD', 'Code': '~'}],
                                             'SourceURL': 'https://sdmx.oecd.org/public/rest/v2/data/dataflow/OECD.SDD.STES/DSD_STES@DF_FINMARK/4.0/USA.M.IRLT.PA._Z._Z._Z._Z.N?c%5BTIME_PERIOD%5D=ge:2024-01+le:2024-03&attributes=msd&measures=none&format=csvfilewithlabels',
                                             'RetrievedAt': '2026-11-29T07:25:51.003180+00:00'}],
                      'ObservationURL': 'https://sdmx.oecd.org/public/rest/data/OECD.SDD.STES,DSD_STES@DF_FINMARK,4.0/USA+DEU+JPN+EA20.M.IRLT+IR3TIB.PA._Z._Z._Z._Z.N?startPeriod=2024-01&endPeriod=2024-03&dimensionAtObservation=AllDimensions&format=csvfilewithlabels',
                      'RetrievedAt': '2026-11-29T07:25:27.863338+00:00'}}
