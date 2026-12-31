from typing import Literal as _Literal
from datetime import date as _date
import requests, json, time, threading
import pandas as pd
import jdatetime as jd
from concurrent.futures import ThreadPoolExecutor, as_completed
from re import fullmatch as _fullmatch
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from warnings import warn as _warn
from ._data import boolean_series, identifier_series, jalali_date, gregorian_series, number_series, text_or_na


_IME_THREAD_LOCAL = threading.local()


def get_ime_cdc_instruments() -> pd.DataFrame:
    """Return exact continuous certificate symbols and current IME specifications.

    The catalog has Symbol, InstrumentName, CertificateSize and CertificateSizeUnit
    columns. An unrecognized physical size is missing. Raises RuntimeError when
    the official catalog cannot be retrieved or validated.
    """
    from ._ime_cdc import catalog_frame, fetch_catalog

    return catalog_frame(fetch_catalog())


def get_ime_cdc_history(symbol: str, start_date: str, end_date: str) -> pd.DataFrame:
    """Return one continuous certificate's daily IME statistics, in date order.

    Supply the exact catalog symbol and inclusive Jalali start_date and end_date
    in YYYY-MM-DD or YYYY/MM/DD format. Prices are rials per certificate, volume
    is a certificate count, and value is rials. A verified no-result interval returns an empty
    frame. Invalid dates or symbols raise ValueError. Browser, provider and
    completeness failures raise RuntimeError.
    """
    from ._ime_cdc import fetch_catalog, history_frame, parse_date
    from ._ime_cdc_browser import retrieve

    if not isinstance(symbol, str) or not symbol:
        raise ValueError("Provide the exact IME CDC symbol from get_ime_cdc_instruments()")
    start, end = parse_date(start_date), parse_date(end_date)
    if end < start:
        raise ValueError("end_date must be on or after start_date")
    instrument = fetch_catalog().get(symbol)
    if instrument is None:
        raise ValueError(f"Unknown IME CDC symbol: {symbol!r}")
    return history_frame(instrument, retrieve(instrument, start, end))


def get_ime_cdc_market_watch(*, symbol: str | None = None) -> pd.DataFrame:
    """Return one official continuous deposit certificate watch snapshot.

    Set symbol to an exact catalog symbol to select one row. Prices are rials
    per certificate, TradeValue is rials, and TradeVolume counts certificates.
    TotalTradableAssets is the exchange's separately displayed quantity.
    Invalid symbols raise ValueError. Browser, provider and completeness
    failures raise RuntimeError.
    """
    from ._ime_cdc_watch import cdc_watch

    return cdc_watch(symbol)


def get_ime_futures_market_watch(*, contract_code: str | None = None) -> pd.DataFrame:
    """Return one official futures watch snapshot.

    Use contract_code to select one exact code from the current official board.
    Prices are rials per PriceUnit, TradeValue is rials, and both trade and
    order-book volumes are contract counts. Source update times use Tehran
    time. Missing values remain missing. ValueError indicates an invalid or
    absent code. An unusable provider response raises RuntimeError.
    """
    from ._ime_market_watch import futures_watch

    return futures_watch(contract_code)


def get_ime_options_market_watch(*, contract_code: str | None = None) -> pd.DataFrame:
    """Return the official IME commodity options snapshot, one row per leg.

    Use contract_code to select one exact code. Prices are rials per PriceUnit,
    trade value is in rials, and trade volume counts contracts. The board
    publishes three bid and ask levels and Tehran-local source timestamps.
    Missing values remain missing. An invalid or absent code raises ValueError.
    An unavailable browser or unusable provider response raises RuntimeError.
    """
    from ._ime_options_watch import options_watch

    return options_watch(contract_code)


def _public_frame(frame):
    names = {'Date': 'JalaliDate', 'GDate': 'GregorianDate', 'JDate': 'JalaliDate',
             'DeliveryDate': 'DeliveryJalaliDate', 'SettlementDate': 'SettlementJalaliDate',
             'DeliveryGDate': 'DeliveryGregorianDate', 'DeliveryJDate': 'DeliveryJalaliDate',
             'ClosePrice': 'ClosingPrice', 'FirstPrice': 'OpeningPrice', 'MinPrice': 'LowPrice',
             'MaxPrice': 'HighPrice', 'Volume': 'TradeVolume', 'TradesVolume': 'TradeVolume',
             'Value': 'TradeValue', 'TradesValue': 'TradeValue', 'TotalPrice': 'TradeValue',
             'TransactionValue': 'TradeValue', 'TotalTransitions': 'TransactionCount',
             'ClosePriceChangePrice': 'ClosingPriceChange', 'ClosePricePercentageChange': 'ClosingPricePercentageChange',
             'ChangeOpenInterest': 'OpenInterestChange', 'Producer': 'ProducerName', 'Broker': 'BrokerName'}
    result = frame.rename(columns={c: names.get(c, c[0].upper() + c[1:]) for c in frame}).copy()
    quantities = {'TradeVolume', 'TradeValue', 'TransactionCount', 'ClosingPrice', 'OpeningPrice', 'LowPrice',
                  'HighPrice', 'LastPrice', 'YesterdayPrice', 'LastPriceChange', 'LastPricePercentageChange',
                  'ClosingPriceChange', 'ClosingPricePercentageChange', 'Supply', 'SupplyVolume', 'SupplyBasePrice',
                  'SupplyMinPrice', 'Demand', 'DemandMaxPrice', 'BasePrice', 'FXRate', 'OpenInterest',
                  'OpenInterestChange', 'ActiveCustomers', 'ActiveBrokers', 'CBuy', 'CSell',
                  'LastSettlementPrice', 'TodaySettlementPrice', 'SettlementPricePercent', 'WeeklyOpenInterests',
                  'WeeklyOpenInterestsPercent', 'MonthlyOpenInterests', 'MonthlyOpenInterestsPercent',
                  'WeeklySettlementPrice', 'WeeklySettlementPricePercent', 'MonthlySettlementPrice',
                  'MonthlySettlementPricePercent'}
    for column in result:
        if column == 'IsActive':
            result[column] = boolean_series(result[column])
        elif column.endswith('JalaliDate'):
            result[column] = result[column].map(jalali_date)
        elif column.endswith('GregorianDate'):
            result[column] = gregorian_series(result[column])
        elif column == 'CreateDateTime':
            timestamps = pd.to_datetime(result[column], format='mixed', errors='coerce')
            instants = (timestamps.dt.tz_convert('UTC').dt.tz_localize(None)
                        if timestamps.dt.tz is not None else timestamps)
            # Keep errors='coerce' at the public nanosecond boundary as well.
            result[column] = timestamps.where(
                instants.between(pd.Timestamp.min, pd.Timestamp.max)).dt.as_unit('ns')
        elif column in ('ID', 'ContractID', 'ContractCode', 'Code', 'Symbol'):
            result[column] = identifier_series(result[column])
        elif column in quantities or column.startswith(('Retail', 'Institutional')):
            result[column] = number_series(result[column])
    return result


def _chunk_jalali_dates(start_s: str, end_s: str, chunk_size_days: int):
    start = jd.date(int(start_s[:4]), int(start_s[5:7]), int(start_s[8:]))
    end   = jd.date(int(end_s[:4]),   int(end_s[5:7]),   int(end_s[8:]))

    chunks = []
    cur = start
    delta = jd.timedelta(days=chunk_size_days)
    while cur <= end:
        nxt = cur + delta
        chunk_end = end if nxt > end else nxt
        chunks.append((cur.strftime('%Y/%m/%d'), chunk_end.strftime('%Y/%m/%d')))
        cur = chunk_end + jd.timedelta(days=1)
    return chunks


def _date_key(date_value) -> int:
    return int(str(date_value).replace('-', '').replace('/', ''))


def _download_ime_history(url, params, from_date, to_date, fields, identity, gregorian_field, timeout,
                          *, date_field='DT', paginate=True):
    """Read a complete Bootstrap server-side history window, or fail closed."""
    rows, seen, expected = [], set(), None
    for _ in range(10000):
        offset = len(rows)
        context = f'IME history {from_date} to {to_date}, offset {offset}'
        try:
            response = requests.get(url, headers={
                'User-Agent': 'Mozilla/5.0', 'Accept': 'application/json',
                'Referer': params['referer']}, params={
                    **{k: v for k, v in params.items() if k != 'referer'},
                    'f': from_date, 't': to_date,
                    **({'limit': 1000, 'offset': offset} if paginate else {})}, timeout=timeout)
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict) or type(data.get('total')) is not int or data['total'] < 0:
                raise ValueError('missing or invalid total')
            total, page = data['total'], data.get('rows')
            if not isinstance(page, list) or any(not isinstance(row, dict) for row in page):
                raise ValueError('missing or invalid rows')
            if expected is not None and total != expected:
                raise ValueError('reported total changed during pagination; retry the request')
            expected = total
            if offset + len(page) > total or (not page and offset < total):
                raise ValueError('incomplete or inconsistent page')
            for row in page:
                if set(fields) - row.keys():
                    raise ValueError(f'missing history fields: {sorted(set(fields) - row.keys())}')
                for field in set(identity) | ({'id', 'ContractCode', 'Namad'} & set(fields)):
                    value = row[field]
                    if (not isinstance(value, (str, int, float)) or isinstance(value, bool)
                            or text_or_na(value) is pd.NA):
                        raise ValueError(f'missing or invalid {field}')
                date = jalali_date(row[date_field])
                if date is pd.NA or not from_date.replace('/', '-') <= date <= to_date.replace('/', '-'):
                    raise ValueError('trading date outside requested window')
                if gregorian_field is not None:
                    gregorian = pd.Timestamp(row[gregorian_field])
                    expected_date = pd.Timestamp(jd.date(*map(int, date.split('-'))).togregorian())
                    if pd.isna(gregorian) or gregorian.normalize() != expected_date:
                        raise ValueError('Gregorian and Jalali trading dates disagree')
                key = tuple(date if field == date_field else str(row[field]) for field in identity)
                if key in seen:
                    raise ValueError('duplicate observation or repeated page')
                seen.add(key)
            rows.extend(page)
            if len(rows) == total:
                return rows
            if not paginate:
                raise ValueError('incomplete whole-window report; use a smaller date interval')
        except (requests.RequestException, ValueError, TypeError, KeyError, OverflowError) as exc:
            raise RuntimeError(f'{context}: {exc}') from exc
    raise RuntimeError(f'IME history {from_date} to {to_date}: pagination safety limit exceeded')


_IME_OPTION_FIELDS = (
    'id', 'ContractID', 'ContractCode', 'ContractDescription', 'IsActive', 'TradesVolume', 'TradesValue',
    'MaxPrice', 'MinPrice', 'LastPrice', 'FirstPrice', 'OpenInterest', 'ChangeOpenInterest',
    'ActiveCustomers', 'ActiveBrokers', 'C_Buy', 'C_Sell', 'Vol_Hoghooghi_Buy', 'Val_Hoghooghi_Buy',
    'Vol_Hoghooghi_Sell', 'Val_Hoghooghi_Sell', 'Vol_Haghighi_Buy', 'Val_Haghighi_Buy',
    'Vol_Haghighi_Sell', 'Val_Haghighi_Sell', 'LastSettlementPrice', 'TodaySettlementPrice',
    'SettlementPricePercent', 'DT', 'DT_en', 'DeliveryDate', 'CreateDateTime')


_IME_FINANCIAL_FIELDS = {
    'id': 'ID', 'Namad': 'Code', 'LVal18AFC': 'Symbol', 'DT': 'JalaliDate',
    'NamadDescription': 'Description', 'PClosing': 'ClosingPrice', 'PDrCotVal': 'LastPrice',
    'ZTotTran': 'TransactionCount', 'QTotTran5J': 'TradeVolume', 'QTotCap': 'TradeValue',
    'PriceMin': 'LowPrice', 'PriceMax': 'HighPrice', 'PriceYesterday': 'YesterdayPrice',
    'LastTradeChangePrice': 'LastPriceChange', 'LastTradeChangePricePercent': 'LastPricePercentageChange',
    'LastPriceChangePrice': 'ClosingPriceChange',
    'LastPriceChangePricePercent': 'ClosingPricePercentageChange', 'DT_En': 'GregorianDate'}


def _ime_financial_history(market, floor, start_date, end_date, chunk_size, timeout, ticker, instrument_code):
    """Shared contract for the two existing standard-transactions markets."""
    for name, value in [('ticker', ticker), ('instrument_code', instrument_code)]:
        if value is not None and (not isinstance(value, str) or not value.strip()):
            raise ValueError(f'{name} must be a nonempty exact identifier')
    if ticker is not None and instrument_code is not None:
        raise ValueError('select either ticker or instrument_code, not both')
    if type(chunk_size) is not int or chunk_size < 0:
        raise ValueError('_chunk_size must be a nonnegative integer')
    start = jalali_date(start_date) if start_date is not None else floor
    end = jalali_date(end_date) if end_date is not None else str(jd.date.today())
    if start is pd.NA or end is pd.NA:
        raise ValueError('dates must be valid Jalali dates')
    start = max(floor, start)
    if start > end:
        return None  # Preserve the existing reversed-range contract.
    url = 'https://www.ime.co.ir/subsystems/ime/bazaremali/bazaremalidata.ashx'
    params = dict(c=market, ot=0, lang=8, order='asc', sort='LVal18AFC',
                  referer='https://www.ime.co.ir/standard-transactions.html')
    rows = []
    for f, t in _chunk_jalali_dates(start, end, chunk_size):
        rows.extend(_download_ime_history(url, params, f, t, _IME_FINANCIAL_FIELDS,
                                         ('Namad', 'DT'), 'DT_En', timeout))
    try:
        result = _public_frame(pd.DataFrame(rows, columns=list(_IME_FINANCIAL_FIELDS))
                               .rename(columns=_IME_FINANCIAL_FIELDS))
        if result.duplicated(['Code', 'JalaliDate']).any():
            raise ValueError('duplicate instrument/trading-date observation')
        result.sort_values('JalaliDate', inplace=True, ignore_index=True)
    except (ValueError, TypeError, OverflowError) as exc:
        raise RuntimeError(f'IME financial history {start} to {end}: {exc}') from exc
    if ticker is not None:
        result = result[result['Symbol'] == ticker]
    elif instrument_code is not None:
        result = result[result['Code'] == instrument_code]
    return result.reset_index(drop=True)


def _parse_ime_jdate(value):
    if pd.isna(value):
        return None
    value = str(value).strip().replace('/', '-')
    if not value:
        return None
    parts = value[:10].split('-')
    if len(parts) != 3:
        return None
    try:
        return jd.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except Exception:
        return None


def _make_ime_retry_session(pool_size: int = 10, max_retries: int = 1, backoff_factor: float = 0.4) -> requests.Session:
    session = requests.Session()
    retry_kwargs = dict(total=max_retries, connect=max_retries, read=max_retries, status=max_retries,
                        backoff_factor=backoff_factor, status_forcelist=(408, 429, 500, 502, 503, 504),
                        raise_on_status=False,)
    try:
        retry = Retry(allowed_methods=frozenset(['POST']), **retry_kwargs)
    except TypeError:  # older urllib3 compatibility
        retry = Retry(method_whitelist=frozenset(['POST']), **retry_kwargs)

    adapter = HTTPAdapter(max_retries=retry, pool_connections=pool_size, pool_maxsize=pool_size)
    session.mount('https://', adapter)
    session.mount('http://', adapter)
    return session


def _get_thread_ime_session(pool_size: int, max_retries: int) -> requests.Session:
    # requests.Session is not shared across threads. Each worker thread gets one session.
    session_key = f'ime_session_{pool_size}_{max_retries}'
    session = getattr(_IME_THREAD_LOCAL, session_key, None)
    if session is None:
        session = _make_ime_retry_session(pool_size=pool_size, max_retries=max_retries)
        setattr(_IME_THREAD_LOCAL, session_key, session)
    return session


_IME_PHYSICAL_COLUMNS = {
    'GoodsName': 'GoodsName', 'Symbol': 'Symbol', 'ProducerName': 'ProducerName',
    'ContractType': 'ContractType', 'MinPrice': 'LowPrice', 'Price': 'ClosingPrice', 'MaxPrice': 'HighPrice',
    'arze': 'SupplyVolume', 'ArzeBasePrice': 'SupplyBasePrice', 'arzeMinPrice': 'SupplyMinPrice',
    'taghaza': 'Demand', 'taghazaMaxPrice': 'DemandMaxPrice', 'Quantity': 'TradeVolume',
    'TotalPrice': 'TradeValue', 'date': 'JalaliDate', 'DeliveryDate': 'DeliveryJalaliDate',
    'Warehouse': 'Warehouse', 'ArzehKonandeh': 'Supplier', 'SettlementDate': 'SettlementJalaliDate',
    'cBrokerSpcName': 'Broker', 'ModeDescription': 'SupplyType', 'MethodDescription': 'BuyType',
    'Currency': 'Currency', 'Unit': 'Unit', 'Talar': 'ExchangeHall', 'PacketName': 'PacketType',
    'Tasvieh': 'Settlement',
}


def _clean_ime_physical_records(records) -> pd.DataFrame:
    if not records:
        return pd.DataFrame()

    all_data = pd.DataFrame.from_records(records, columns=list(_IME_PHYSICAL_COLUMNS))
    return _public_frame(all_data.rename(columns=_IME_PHYSICAL_COLUMNS))


def _normalize_ime_physical_settlement(value, contract_type, trading_date):
    try:
        text = text_or_na(value)
        if text is pd.NA:
            return text

        if contract_type in ('نسیه', 'نسیه (مچینگ)'):
            # IME offer notices joined by offer ID corroborate Gregorian credit
            # payment due dates in the physical report (offers 1374235 and 1371516).
            if not _fullmatch(r'[0-9]{4}/[0-9]{2}/[0-9]{2}', text):
                raise ValueError('expected Gregorian YYYY/MM/DD for a credit contract')
            due_date = jd.date.fromgregorian(date=_date.fromisoformat(text.replace('/', '-')))
            if due_date < _parse_ime_jdate(trading_date):
                raise ValueError(f'credit payment due date precedes trading date {trading_date}')
            return due_date.isoformat()

        if not _fullmatch(r'[0-9]{8}|[0-9]{4}([/-])[0-9]{1,2}\1[0-9]{1,2}', text):
            raise ValueError('expected a Jalali date')
        return jalali_date(text)
    except ValueError as exc:
        raise ValueError(f'invalid physical settlement date {value!r} for {contract_type!r}: {exc}') from exc


def get_all_ime_physical_trades(start_date: str | None = None, end_date: str | None = None, _chunk_size: int = 30, _max_workers: int = 2,
                                _timeout=(20, 120), _max_retries: int = 3, _strict: bool = True, _verbose: bool = False,
                                _rescue_chunk_size: int = 7) -> pd.DataFrame:
    """Return IME physical trades for an inclusive Jalali interval.

    Parameters
    ----------
    start_date, end_date : str or None, default None
        YYYY-MM-DD or YYYY/MM/DD. Start defaults/clamps to 1385-01-01; end
        defaults to today and future end dates clamp to today. Reversed ranges
        return an empty frame. The start floor is not verified inception.
    _chunk_size : int, default 30
        Internal window increment in days, including its first day.
    _max_workers : int, default 2
        Internal parallel window requests.
    _timeout : tuple, default (20, 120)
        Connect/read timeout seconds.
    _max_retries : int, default 3
        Internal HTTP retry configuration.
    _strict : bool, default True
        Raise RuntimeError for windows still failing after rescue. False returns
        partial results with a RuntimeWarning if at least one window succeeds.
        A missing, invalid or out-of-window source trading date rejects the
        entire response. Each rescue request checks its own inclusive bounds.
        An invalid settlement date also rejects the response for bounded rescue.
    _verbose : bool, default False
        Print progress and failed/rescued windows.
    _rescue_chunk_size : int, default 7
        Smaller internal retry-window increment.

    Returns
    -------
    pandas.DataFrame
        GoodsName, Symbol, ProducerName, raw prices, supply/demand, TradeVolume,
        TradeValue, Currency, Unit and Jalali trading/delivery/settlement dates.
        For IME credit and matched-credit contracts, Gregorian payment due dates
        become YYYY-MM-DD Jalali strings in SettlementJalaliDate. A credit due
        date must be on or after the row's trading date. Other settlement dates
        use the Jalali convention and missing source dates remain missing.
        Valid empty results may be columnless. ClosingPrice is the source's weighted
        price. Quantity, quotation and value bases can differ (including
        thousand-rial display values); never assume price*volume equals value.
        No unit conversion or source-total completeness guarantee is added.

    Raises
    ------
    RuntimeError
        A required window still fails after rescue in strict mode, or every
        window fails in either mode.
    ValueError
        Invalid input dates.
    """

    if start_date is None or (_date_key(start_date) < 13850101):
        start_date = '1385-01-01'
    else:
        start_date = str(start_date).replace('/', '-')

    if end_date is None:
        end_date = str(jd.date.today())
    else:
        end_date = str(end_date).replace('/', '-')

    today = str(jd.date.today())
    if _date_key(end_date) > _date_key(today):
        end_date = today

    if _date_key(start_date) > _date_key(end_date):
        return pd.DataFrame()

    url = 'https://www.ime.co.ir/subsystems/ime/services/home/imedata.asmx/GetAmareMoamelatList'

    headers = {'User-Agent': 'Mozilla/5.0', 'Accept': 'text/plain, */*; q=0.01',
               'Content-Type': 'application/json; charset=utf-8', 'X-Requested-With': 'XMLHttpRequest',
               'Origin': 'https://www.ime.co.ir', 'Referer': 'https://www.ime.co.ir/offer-stat.html',
               'Connection': 'keep-alive'}

    chunks = _chunk_jalali_dates(start_date, end_date, _chunk_size)
    if not chunks:
        return pd.DataFrame()

    def fetch_one_chunk(index: int, from_date: str, to_date: str):
        payload = {'Language': 8, 'fari': False, 'GregorianFromDate': from_date, 'GregorianToDate': to_date,
                   'MainCat': 0, 'Cat': 0, 'SubCat': 0, 'Producer': 0}

        session = _get_thread_ime_session(pool_size=max(2, _max_workers), max_retries=_max_retries)

        try:
            response = session.post(url, headers=headers, json=payload, timeout=_timeout)
            response.raise_for_status()

            envelope = response.json()
            if not isinstance(envelope, dict):
                raise ValueError('expected a JSON object')
            if 'd' not in envelope:
                raise ValueError("missing physical result member 'd'")
            raw = envelope['d']
            records = json.loads(raw) if isinstance(raw, str) else raw
            if not isinstance(records, list):
                raise ValueError("physical result member 'd' must contain a list")
            start, end = from_date.replace('/', '-'), to_date.replace('/', '-')
            for record in records:
                if not isinstance(record, dict):
                    raise ValueError('invalid physical record: expected an object')
                missing = _IME_PHYSICAL_COLUMNS.keys() - record.keys()
                if missing:
                    raise ValueError(f'physical record missing fields: {sorted(missing)}')
                # The shared normalizer also accepts date prefixes. Require a whole source date.
                source_date = str(record['date']).strip()
                if not _fullmatch(r'\d{8}|\d{4}([/-])\d{1,2}\1\d{1,2}', source_date):
                    raise ValueError(f'invalid physical trading date: {source_date!r}')
                try:
                    date = jalali_date(source_date)
                except ValueError as exc:
                    raise ValueError(f'invalid physical trading date: {source_date!r}') from exc
                if not start <= date <= end:
                    raise ValueError(f'physical trading date {date} outside requested window')
                record['SettlementDate'] = _normalize_ime_physical_settlement(
                    record['SettlementDate'], record['ContractType'], date)

            return index, records, None, from_date, to_date

        except Exception as exc:
            return index, [], f'{from_date} to {to_date}: {type(exc).__name__}: {exc}', from_date, to_date

    max_workers = max(1, min(int(_max_workers), len(chunks)))

    results_by_index = {}
    failed_chunks = []

    if max_workers == 1:
        for index, (from_date, to_date) in enumerate(chunks):
            chunk_index, records, error, f, t = fetch_one_chunk(index, from_date, to_date)

            if error:
                failed_chunks.append((chunk_index, f, t, error))
                if _verbose:
                    print(f'❌ {error}')
            else:
                results_by_index[chunk_index] = records
                if _verbose:
                    print(f'✅ {f} to {t}: {len(records)} rows')

            time.sleep(0.3)

    else:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(fetch_one_chunk, index, from_date, to_date): (index, from_date, to_date)
                       for index, (from_date, to_date) in enumerate(chunks)}

            for future in as_completed(futures):
                chunk_index, records, error, f, t = future.result()

                if error:
                    failed_chunks.append((chunk_index, f, t, error))
                    if _verbose:
                        print(f'❌ {error}')
                else:
                    results_by_index[chunk_index] = records
                    if _verbose:
                        print(f'✅ {f} to {t}: {len(records)} rows')

    final_failures = []

    if failed_chunks:
        if _verbose:
            print(f'⚠️ Retrying {len(failed_chunks)} failed chunks with smaller {_rescue_chunk_size}-day chunks...')

        for original_index, failed_from, failed_to, _ in failed_chunks:
            rescue_subchunks = _chunk_jalali_dates(failed_from, failed_to, _rescue_chunk_size)

            for sub_from, sub_to in rescue_subchunks:
                _, records, error, _, _ = fetch_one_chunk(original_index, sub_from, sub_to)

                if error:
                    final_failures.append(error)
                    if _verbose:
                        print(f'❌ Rescue failed: {error}')
                else:
                    results_by_index.setdefault(original_index, []).extend(records)
                    if _verbose:
                        print(f'✅ Rescue succeeded: {sub_from} to {sub_to}: {len(records)} rows')

                time.sleep(0.7)

    if final_failures:
        message = (f'{len(final_failures)} IME physical-trade windows failed after rescue:\n'
                   + '\n'.join(final_failures[:30]))
        if _strict or not results_by_index:
            raise RuntimeError(message)
        _warn(f'Partial history: {message}', RuntimeWarning, stacklevel=2)

    all_records = []
    for index in range(len(chunks)):
        all_records.extend(results_by_index.get(index, []))

    return _clean_ime_physical_records(all_records)


# The provider omits null metrics; only identity and the existing date contract
# are mandatory. Present financial fields are still parsed and validated.
_IME_FUTURES_REQUIRED = ('ContractCode', 'DT', 'DeliveryDate')


def _ime_report_range(start_date, end_date, floor, chunk_size):
    if type(chunk_size) is not int or chunk_size < 0:
        raise ValueError('_chunk_size must be a nonnegative integer')
    start = jalali_date(start_date) if start_date is not None else floor
    end = jalali_date(end_date) if end_date is not None else str(jd.date.today())
    if start is pd.NA or end is pd.NA:
        raise ValueError('dates must be valid Jalali dates')
    return max(floor, start), end


def get_all_ime_futures_trades(only_active: bool = False, start_date: str | None = None, end_date: str | None = None,
                               _chunk_size: int = 100, _offset: int = 0, _timeout=(10, 45)) -> pd.DataFrame | None:
    """Return complete official futures reports, or raise RuntimeError on failure.

    Preserve source prices/values in rials and volumes/open interest in contracts.
    Validate totals, pages, contract/date identities and dates. Source-omitted
    metrics remain missing. Existing arguments/defaults and empty/reversed-range
    behavior are retained. See docs/ime.md for units, coverage and exceptions.

    Usage
    -----
    start_date/end_date default None: inclusive Jalali YYYY-MM-DD or YYYY/MM/DD;
    start defaults/clamps to 1387-01-01, end defaults to system today. Reversed
    ranges return None. _chunk_size defaults 100 (nonnegative day increment,
    zero means single-day windows); _offset is unused; _timeout defaults (10,45)
    connect/read seconds. These request floors do not prove inception.
    only_active defaults False; True requests currently active contracts, even
    for historical intervals, and a start string equal to today becomes
    yesterday. Empty reports can be columnless; results sort by trading date.
    """
    if only_active and start_date == str(jd.date.today()):
        start_date = str(jd.date.today() - jd.timedelta(days=1))
    start, end = _ime_report_range(start_date, end_date, '1387-01-01', _chunk_size)
    if start > end:
        return None
    url = 'https://www.ime.co.ir/subsystems/ime/futurereports/FutureAmareMoamelatHnadler.ashx'
    params = dict(c=-1 if only_active else 0, lang=8, order='asc',
                  referer='https://www.ime.co.ir/fut-report.html')
    rows = []
    for f, t in _chunk_jalali_dates(start, end, _chunk_size):
        rows.extend(_download_ime_history(url, params, f, t, _IME_FUTURES_REQUIRED,
                                         ('ContractCode', 'DT'), None, _timeout))
    if not rows:
        return pd.DataFrame()
    try:
        result = _public_frame(pd.DataFrame(rows).rename(columns={
            'DT': 'Date', 'Vol_Haghighi_Buy': 'RetailBuyVolume', 'Val_Haghighi_Buy': 'RetailBuyValue',
            'Vol_Haghighi_Sell': 'RetailSellVolume', 'Val_Haghighi_Sell': 'RetailSellValue',
            'Vol_Hoghooghi_Buy': 'InstitutionalBuyVolume', 'Val_Hoghooghi_Buy': 'InstitutionalBuyValue',
            'Vol_Hoghooghi_Sell': 'InstitutionalSellVolume', 'Val_Hoghooghi_Sell': 'InstitutionalSellValue',
            'C_Buy': 'CBuy', 'C_Sell': 'CSell'}))
        if result.duplicated(['ContractCode', 'JalaliDate']).any():
            raise ValueError('duplicate futures contract/trading-date observation')
        return result.sort_values('JalaliDate', ignore_index=True)
    except (ValueError, TypeError, OverflowError) as exc:
        raise RuntimeError(f'IME futures history {start} to {end}: {exc}') from exc


def get_all_ime_option_trades(option_type: _Literal["All", "Call", "Put"] = 'All', only_active: bool = False, start_date: str | None = None,
                               end_date: str | None = None, _chunk_size: int = 100, _offset: int = 0,
                              _timeout=(10, 45), *, contract_code: str | None = None) -> pd.DataFrame | None:
    """Return complete official daily option statistics for inclusive Jalali dates.

    ``option_type`` is All, Call or Put; ``only_active`` selects the provider's
    currently active contracts, including when requesting historical dates.
    ``contract_code`` selects an exact returned ContractCode locally, after all
    pages/windows have been validated. Prices and values retain source rials;
    volume/open interest count contracts. This is history, without bid/ask quotes
    or inferred contract multipliers. See docs/ime.md for the complete schema.

    Raises ValueError for invalid inputs and RuntimeError for failed, malformed,
    inconsistent or incomplete provider responses. No partial history is returned.
    Legacy date defaults and the unused _offset argument are preserved.

    Usage
    -----
    option_type defaults All; only_active defaults False. start_date/end_date
    default None: start defaults/clamps to 1395-01-01 and end to system
    yesterday. With only_active=True, start equal to today becomes yesterday.
    Reversed ranges return None; explicit end is not clamped. _chunk_size=100 is
    a nonnegative day increment (zero gives single-day windows); _offset=0 is
    unused; _timeout=(10,45) is connect/read seconds. contract_code defaults
    None; discover ContractCode/ContractDescription in a short unfiltered
    report. Rows sort by trading date; within-date order is unspecified.
    """
    if option_type not in ('All', 'Call', 'Put') or type(only_active) is not bool:
        raise ValueError('option_type must be All, Call or Put and only_active must be bool')
    if contract_code is not None and (not isinstance(contract_code, str) or not contract_code.strip()):
        raise ValueError('contract_code must be a nonempty exact contract code')
    if type(_chunk_size) is not int or _chunk_size < 0:
        raise ValueError('_chunk_size must be a nonnegative integer')
    start_date = jalali_date(start_date) if start_date is not None else None
    end_date = jalali_date(end_date) if end_date is not None else None
    if start_date is pd.NA or end_date is pd.NA:
        raise ValueError('dates must be valid Jalali dates')

    if only_active and start_date == str(jd.date.today()):
        start_date = str(jd.date.today() - jd.timedelta(days=1))

    if start_date is None or (int(start_date.replace('-', '')) < 13950101):
        start_date = '1395-01-01'
    if end_date is None:
        end_date = str(jd.date.today() - jd.timedelta(days=1))

    if int(start_date.replace('-', '')) > int(end_date.replace('-', '')):
        return None

    chunked_dates = _chunk_jalali_dates(start_date, end_date, _chunk_size)

    url = "https://www.ime.co.ir/subsystems/ime/option/optionboarddata.ashx"
    contract_filter = -1 if only_active else 0

    if option_type == 'Call':
        option_type_filter = 1
    elif option_type == 'Put':
        option_type_filter = 2
    else:
        option_type_filter = 0

    all_rows = []
    for f, t in chunked_dates:
        params = {"c": contract_filter, "ot": option_type_filter, "lang": 8, "order": "asc",
                  "referer": "https://www.ime.co.ir/optionboard.html"}
        all_rows.extend(_download_ime_history(url, params, f, t, _IME_OPTION_FIELDS,
                                             ('ContractID', 'DT'), 'DT_en', _timeout))
    all_data = pd.DataFrame(all_rows, columns=_IME_OPTION_FIELDS)
    if identifier_series(all_data['id']).duplicated().any():
        raise RuntimeError('IME option history: duplicate observation ID')
    all_data.rename({'DT': 'Date', 'Vol_Haghighi_Buy': 'RetailBuyVolume', 'Val_Haghighi_Buy': 'RetailBuyValue',
                     'Vol_Haghighi_Sell': 'RetailSellVolume', 'Val_Haghighi_Sell': 'RetailSellValue',
                     'Vol_Hoghooghi_Buy': 'InstitutionalBuyVolume', 'Val_Hoghooghi_Buy': 'InstitutionalBuyValue',
                     'Vol_Hoghooghi_Sell': 'InstitutionalSellVolume', 'Val_Hoghooghi_Sell': 'InstitutionalSellValue',
                     'C_Buy': 'CBuy', 'C_Sell': 'CSell', 'id': 'ID', 'DT_en': 'GDate'},
                    inplace=True, axis=1)

    try:
        all_data['Date'] = all_data['Date'].map(jalali_date)
        all_data['DeliveryDate'] = all_data['DeliveryDate'].map(jalali_date)
        all_data['GDate'] = pd.to_datetime(all_data['GDate'], format='mixed')
        all_data['CreateDateTime'] = pd.to_datetime(all_data['CreateDateTime'], format='mixed')
        all_data.sort_values(by='Date', inplace=True, ignore_index=True)
        result = _public_frame(all_data)
        if only_active and (result['IsActive'].isna().any() or not result['IsActive'].all()):
            raise ValueError('provider active-contract filter returned inactive or missing flags')
    except (ValueError, TypeError, OverflowError) as exc:
        raise RuntimeError(f'IME option history {start_date} to {end_date}: {exc}') from exc
    if contract_code is not None:
        result = result[result['ContractCode'] == contract_code].reset_index(drop=True)
    return result


def get_all_physical_producer_products(start_date: str | None = None, end_date: str | None = None,
                                       all_ime_physical_trades: pd.DataFrame | None = None) -> pd.DataFrame:
    """Group physical trade goods by their exact published producer names.

    Parameters
    ----------
    start_date, end_date : str or None, default None
        Inclusive Jalali bounds passed to get_all_ime_physical_trades when data
        is not supplied; that downloader's broad defaults apply.
    all_ime_physical_trades : pandas.DataFrame or None, default None
        Reuse downloaded ProducerName/GoodsName rows without HTTP. When supplied,
        aggregation uses those rows; the date arguments do not filter this frame.

    Returns
    -------
    pandas.DataFrame
        ProducerName and Products (sorted distinct goods-name lists). Empty input
        returns these columns. Pass a returned ProducerName to
        get_producer_physical_trades. Download/schema errors propagate.
        See docs/ime.md#physical-trades-and-producers.
    """
    if all_ime_physical_trades is None:
        all_ime_physical_trades = get_all_ime_physical_trades(start_date=start_date, end_date=end_date)
    if all_ime_physical_trades is None or all_ime_physical_trades.empty:
        return pd.DataFrame(columns=['ProducerName', 'Products'])
    producer_products = (all_ime_physical_trades.groupby('ProducerName')['GoodsName']
                         .agg(lambda x: list(sorted(set(x.dropna())))).reset_index()
                         .rename(columns={'GoodsName': 'Products', 'ProducerName': 'Producer'}))
    return _public_frame(producer_products)


def get_producer_physical_trades(producer: str, start_date: str | None = None, end_date: str | None = None,
                                 all_ime_physical_trades: pd.DataFrame | None = None,) -> pd.DataFrame:
    """Select physical trades for an exact producer and optional Jalali bounds.

    Parameters
    ----------
    producer : str
        Required ProducerName from get_all_physical_producer_products or a
        physical-trades DataFrame; matching is exact, without fuzzy aliases.
    start_date, end_date : str or None, default None
        Inclusive YYYY-MM-DD or YYYY/MM/DD Jalali bounds. Applied locally even
        when a frame is supplied; otherwise downloader defaults also apply.
    all_ime_physical_trades : pandas.DataFrame or None, default None
        Reuse current-format physical trades to avoid another download.

    Returns
    -------
    pandas.DataFrame
        Selected rows with the physical report's native units and reset index.
        Empty input or an unknown producer returns empty (unknown prints a
        diagnostic). No new unit conversion; request/date/schema errors propagate.
        See docs/ime.md#physical-trades-and-producers.
    """
    if all_ime_physical_trades is None:
        all_ime_physical_trades = get_all_ime_physical_trades(start_date=start_date, end_date=end_date)
    if all_ime_physical_trades is None or all_ime_physical_trades.empty:
        return pd.DataFrame()
    if producer not in all_ime_physical_trades['ProducerName'].unique():
        print(f'Producer name you entered ({producer}) is not in the list of producers.')
        return pd.DataFrame()
    producer_physical_trades = all_ime_physical_trades[all_ime_physical_trades['ProducerName'] == producer].copy()
    if start_date is not None:
        start_jd = jalali_date(start_date)
        producer_physical_trades = producer_physical_trades[producer_physical_trades['JalaliDate'] >= start_jd]
    if end_date is not None:
        end_jd = jalali_date(end_date)
        producer_physical_trades = producer_physical_trades[producer_physical_trades['JalaliDate'] <= end_jd]
    producer_physical_trades.reset_index(inplace=True, drop=True)
    return _public_frame(producer_physical_trades)


_IME_EXPORT_REQUIRED = (
    'cBrokerSpcName', 'ID', 'GoodsName', 'Symbol', 'ProducerName', 'ContractType', 'DeliveryDate',
    'MinPrice', 'Price', 'MaxPrice', 'arze', 'BasePrice', 'arzeMinPrice', 'taghaza', 'taghazaMaxPrice',
    'Quantity', 'TotalPrice', 'BasketDetail', 'GroupName', 'SubGroupName', 'Warehouse', 'date',
    'typeName', 'ArzeBasePrice', 'ArzehKonandeh', 'xRingName', 'ModeDescription', 'MethodDescription',
    'NerkhArz', 'Currency', 'Unit', 'Talar')


def get_all_ime_export_trades(start_date: str | None = None, end_date: str | None = None, _chunk_size: int = 100, _offset: int = 40,
                               _timeout=(10, 45)) -> pd.DataFrame | None:
    """Return complete official export reports, preserving source Currency/Unit.

    Validate each whole-window response against its reported total. Failed,
    malformed, truncated or duplicate reports raise RuntimeError; no partial
    history is returned. Existing signatures/defaults and financial mappings
    remain intact. Invalid dates/window sizes raise ValueError. See docs/ime.md.

    Usage
    -----
    start_date/end_date default None: inclusive Jalali YYYY-MM-DD or YYYY/MM/DD;
    start defaults/clamps to 1387-12-01, end defaults to system today. Reversed
    ranges return None. _chunk_size defaults 100 (nonnegative day increment,
    zero means single-day windows); _offset is unused; _timeout defaults (10,45)
    connect/read seconds. These request floors do not prove inception. Valid
    empty reports can be columnless; nonempty results sort by trading date.
    """
    start, end = _ime_report_range(start_date, end_date, '1387-12-01', _chunk_size)
    if start > end:
        return None
    url = 'https://www.ime.co.ir/subsystems/ime/fiziki/export.ashx'
    params = dict(m=0, c=0, s=0, p=0, lang=8, order='asc',
                  referer='https://www.ime.co.ir/export-stat.html')
    rows = []
    for f, t in _chunk_jalali_dates(start, end, _chunk_size):
        # Current export offset>0 requests fail with HTTP 500. Preserve its
        # working full-report request, checking completeness rather than guessing.
        rows.extend(_download_ime_history(url, params, f, t, _IME_EXPORT_REQUIRED,
                                         ('ID',), None, _timeout, date_field='date', paginate=False))
    if not rows:
        return pd.DataFrame()
    try:
        all_data = pd.DataFrame(rows).drop(columns=[
            'TaghazaVoroudi', 'bArzehRadifTarSarresid', 'xKala_xGrouhAsliKalaPK', 'xKala_xGrouhKalaPK',
            'xKala_xZirGrouhKalaPK', 'xNamad_xTolidKonandehPK', 'xRingPK', 'arzehPk'], errors='ignore')
        all_data.rename(columns={
            'cBrokerSpcName': 'BrokerName', 'arze': 'SupplyVolume',
            'Price': 'ClosingPrice', 'Quantity': 'TradeVolume', 'arzeMinPrice': 'SupplyMinPrice',
            'taghaza': 'Demand', 'taghazaMaxPrice': 'DemandMaxPrice', 'date': 'Date',
            'typeName': 'MainGroupName', 'Talar': 'ExchangeHall', 'ArzeBasePrice': 'SupplyBasePrice',
            'ArzehKonandeh': 'Supplier', 'xRingName': 'RingName', 'ModeDescription': 'SupplyType',
            'MethodDescription': 'BuyType', 'NerkhArz': 'FXRate'}, inplace=True)
        all_data['GoodsName'] = all_data['GoodsName'].apply(lambda name: name.replace(' - صادراتی', ''))
        result = _public_frame(all_data)
        if result.duplicated('ID').any():
            raise ValueError('duplicate export observation ID')
        return result.sort_values('JalaliDate', ignore_index=True)
    except (ValueError, TypeError, AttributeError, OverflowError) as exc:
        raise RuntimeError(f'IME export history {start} to {end}: {exc}') from exc


def get_all_ime_cd_trades(start_date: str | None = None, end_date: str | None = None, _chunk_size: int = 100, _offset: int = 30,
                               _timeout=(10, 45), *, ticker: str | None = None, instrument_code: str | None = None) -> pd.DataFrame | None:
    """Return complete daily certificate statistics for inclusive Jalali dates.

    Optional exact ticker (Symbol) or instrument_code (Code) selection is local,
    after every source page/window is validated; use one selector at a time.
    Source prices/values remain rials; traded quantities retain instrument units.
    Existing positional arguments, date defaults and unused _offset are retained.
    Reversed ranges return None. Valid empty reports retain the public schema.
    Raises ValueError for invalid inputs, RuntimeError for failed, malformed or
    incomplete reports. See docs/ime.md for schema and provider limitations.

    Usage
    -----
    start_date/end_date default None: inclusive Jalali YYYY-MM-DD or YYYY/MM/DD;
    start defaults/clamps to 1394-03-01, end defaults to system today. Reversed
    ranges return None. _chunk_size defaults 100 (nonnegative day increment,
    zero means single-day windows); _offset is unused; _timeout defaults (10,45)
    connect/read seconds. These request floors do not prove inception.
    ticker/instrument_code default None. Discover Symbol/Code in a short
    unfiltered report and select at most one exact string; ticker can match
    several codes. Prices are per reported security/certificate, without
    inferred physical size.
    """
    return _ime_financial_history(1, '1394-03-01', start_date, end_date, _chunk_size,
                                  _timeout, ticker, instrument_code)


def get_all_export_producer_products(*, all_ime_export_trades: pd.DataFrame | None = None) -> pd.DataFrame:
    """Group export goods by their exact published producer names.

    Parameters
    ----------
    all_ime_export_trades : pandas.DataFrame or None, default None
        Keyword-only existing ProducerName/GoodsName rows. Uses only supplied
        observations without HTTP or mutation, not all historical producers.
        None downloads the broad default history from 1387-12-01 to today.

    Returns
    -------
    pandas.DataFrame
        ProducerName and Products (sorted distinct goods-name lists), ordered
        by producer. Null producers are omitted. Supplied null goods are omitted
        (all-null goods yield []); a valid empty frame retains these columns.

    Raises
    ------
    TypeError
        Supplied input is not a DataFrame, or goods cannot be sorted/hashed.
    ValueError
        Supplied frame lacks ProducerName or GoodsName columns.
    Download errors and legacy no-argument aggregation failures propagate,
    including KeyError for a columnless empty download. No additional history
    completeness is claimed. See docs/ime.md#physical-trades-and-producers.
    """
    supplied = all_ime_export_trades is not None
    if not supplied:
        all_ime_export_trades = get_all_ime_export_trades()
    else:
        if not isinstance(all_ime_export_trades, pd.DataFrame):
            raise TypeError('all_ime_export_trades must be a pandas.DataFrame or None')
        missing = [name for name in ('ProducerName', 'GoodsName') if name not in all_ime_export_trades]
        if missing:
            raise ValueError(f'all_ime_export_trades missing required columns: {", ".join(missing)}')
        if all_ime_export_trades.empty:
            return _public_frame(pd.DataFrame(columns=['ProducerName', 'Products']))
    producer_products = (all_ime_export_trades.groupby('ProducerName')
                         ['GoodsName'].agg(lambda x: list(sorted(set(x.dropna() if supplied else x)))).reset_index()
                         .rename(columns={'GoodsName': 'Products', 'ProducerName': 'Producer'}))
    return _public_frame(producer_products)


def get_producer_export_trades(producer: str, start_date: str | None = None, end_date: str | None = None) -> pd.DataFrame:
    """Return export trades matching an exact producer name.

    Parameters
    ----------
    producer : str
        Required ProducerName discovered in a short get_all_ime_export_trades
        result, or get_all_export_producer_products(); no fuzzy matching.
    start_date, end_date : str or None, default None
        Inclusive Jalali YYYY-MM-DD or YYYY/MM/DD; export downloader defaults
        start at 1387-12-01 and end today. Local bounds also filter matching rows.

    Returns
    -------
    pandas.DataFrame
        Selected export rows with source Currency/Unit/FXRate and reset index.
        Unknown producer prints and returns empty. Download failures propagate;
        columnless empty/reversed downloads can raise KeyError/TypeError rather
        than a typed empty result. See docs/ime.md#physical-trades-and-producers.
    """
    all_ime_export_trades = get_all_ime_export_trades(start_date=start_date, end_date=end_date)
    if producer in all_ime_export_trades['ProducerName'].unique():
        producer_export_trades = all_ime_export_trades[all_ime_export_trades['ProducerName'] == producer].copy()
        if start_date is not None:
            start_date = jalali_date(start_date)
            producer_export_trades = producer_export_trades[producer_export_trades['JalaliDate'] >= start_date]
        if end_date is not None:
            end_date = jalali_date(end_date)
            producer_export_trades = producer_export_trades[producer_export_trades['JalaliDate'] <= end_date]
        producer_export_trades.reset_index(inplace=True, drop=True)
        return _public_frame(producer_export_trades)
    else:
        print(f'Producer name you entered ({producer}) is not in the list of producers.')
        return pd.DataFrame()


def get_all_ime_salaf_trades(start_date: str | None = None, end_date: str | None = None, _chunk_size: int = 100, _offset: int = 30,
                               _timeout=(10, 45), *, ticker: str | None = None, instrument_code: str | None = None) -> pd.DataFrame | None:
    """Return complete daily standard parallel salaf statistics for inclusive Jalali dates.

    Optional exact ticker (Symbol) or instrument_code (Code) selection is local,
    after every source page/window is validated; use one selector at a time.
    Source prices/values remain rials; traded quantities retain instrument units.
    Existing positional arguments, date defaults and unused _offset are retained.
    Reversed ranges return None. Valid empty reports retain the public schema.
    Raises ValueError for invalid inputs, RuntimeError for failed, malformed or
    incomplete reports. See docs/ime.md for schema and provider limitations.

    Usage
    -----
    start_date/end_date default None: inclusive Jalali YYYY-MM-DD or YYYY/MM/DD;
    start defaults/clamps to 1393-05-01, end defaults to system today. Reversed
    ranges return None. _chunk_size defaults 100 (nonnegative day increment,
    zero means single-day windows); _offset is unused; _timeout defaults (10,45)
    connect/read seconds. These request floors do not prove inception.
    ticker/instrument_code default None. Discover Symbol/Code in a short
    unfiltered report and select at most one exact string; ticker can match
    several codes. Prices are per reported security/certificate, without
    inferred physical size.
    """
    return _ime_financial_history(0, '1393-05-01', start_date, end_date, _chunk_size,
                                  _timeout, ticker, instrument_code)


_IME_CDC_MAX_PAGES = 10000


def _validate_ime_cdc_observation(row, contract_code, from_day, to_day):
    if row.get('ContractCode') != contract_code:
        raise ValueError(f'ContractCode must match the requested code {contract_code}')

    persian_date = row.get('PersianDate')
    if not isinstance(persian_date, str) or not _fullmatch(r'\d{4}([/-])\d{2}\1\d{1,2}', persian_date):
        raise ValueError('missing or invalid PersianDate')
    jalali_day = _parse_ime_jdate(persian_date)
    if jalali_day is None:
        raise ValueError('invalid PersianDate')
    try:
        day_from_jalali = jalali_day.togregorian()
    except ValueError as exc:
        raise ValueError('invalid PersianDate') from exc

    dt = row.get('DT')
    if not isinstance(dt, str) or not _fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ][0-9]{2}:[0-9]{2}'
        r'(?::[0-9]{2}(?:\.[0-9]+)?)?(?:Z|[+-][0-9]{2}:?[0-5][0-9])?)?', dt
    ):
        raise ValueError('missing or invalid DT')
    try:
        # Use the source calendar day even if a timestamp includes an offset.
        gregorian_day = pd.Timestamp(dt).date()
    except (ValueError, NotImplementedError) as exc:
        raise ValueError('invalid DT') from exc

    if day_from_jalali != gregorian_day:
        raise ValueError('PersianDate and DT disagree on the trading day')
    if not from_day <= gregorian_day <= to_day:
        raise ValueError('trading date is outside the requested interval')
    return row | {'PersianDate': jalali_day, 'DT': gregorian_day}


def get_gold_and_silver_cd_trades(contract_type: _Literal["gold_coin_cd", "gold_bar_cd", "silver_bar_cd"], start_date: str | None = None, end_date: str | None = None,
                                  _timeout=(10, 45)) -> pd.DataFrame | None:

    """Request legacy gold/silver CDC history using existing configured filters.

    Parameters
    ----------
    contract_type : {'gold_coin_cd', 'gold_bar_cd', 'silver_bar_cd'}
        Required configured selection. These strings are accepted by this code;
        current consumer/filter validity remains unresolved in issues #62/#139.
    start_date, end_date : str or None, default None
        Jalali YYYY-MM-DD; start defaults/clamps to 1401-12-01, end to today.
        Reversed ranges return None. Slash-form inputs are not supported here.
    _timeout : tuple, default (10, 45)
        Internal connect/read timeout seconds.

    Returns
    -------
    pandas.DataFrame or None
        Source contract, activity and price fields with Gregorian/Jalali
        trading and delivery dates. A successful empty response returns a
        smaller typed date/volume/value schema. Current market coverage
        remains unverified. Financial values retain their source units.

    Raises
    ------
    KeyError
        Unknown contract_type.
    RuntimeError
        A request fails or the provider reports failure, malformed data,
        inconsistent totals, or incomplete pagination. A returned
        ContractCode must match the configured filter, PersianDate and DT
        must agree within the inclusive trading interval, and observations
        must be distinct within and across pages regardless of ROW.

    See docs/ime.md#legacy-gold-and-silver-cdc before relying on this source.
    """
    if start_date is None or (int(start_date.replace('-', '')) < 14011201):
        start_date = '1401-12-01'
    if end_date is None:
        end_date = str(jd.date.today())

    if int(start_date.replace('-', '')) > int(end_date.replace('-', '')):
        return None

    market_id = 22
    page_size = 100
    contract_codes = {'gold_coin_cd': 'CD1GOC0001',  # گواهی سپرده پیوسته تمام سکه بهار آزادی طرح جدید
                      'gold_bar_cd': 'CD1GOB0001',   # گواهی سپرده پیوسته شمش طلای +995
                      'silver_bar_cd': 'CD1SIB0001'  # گواهی سپرده پیوسته شمش نقره 999.9
                      }
    contract_code = contract_codes[contract_type]

    from_day = jd.date(int(start_date[:4]), int(start_date[5:7]), int(start_date[8:])).togregorian()
    to_day = jd.date(int(end_date[:4]), int(end_date[5:7]), int(end_date[8:])).togregorian()

    if 'gold' in contract_type:
        url = "https://dataapi.ime.co.ir/api/CDC/CDCTrades"
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json; charset=utf-8",
                   "Origin": "https://gold.ime.co.ir", "Referer": "https://gold.ime.co.ir/"}
    elif 'silver' in contract_type:
        url = "https://dataapi.ime.co.ir/api/CDC/CDCTrades"
        headers = {"User-Agent": "Mozilla/5.0", "Content-Type": "application/json; charset=utf-8",
                   "Origin": "https://silver.ime.co.ir", "Referer": "https://silver.ime.co.ir/"}
    else:
        return None

    all_data = []
    seen = set()
    expected_total = None
    for page in range(1, _IME_CDC_MAX_PAGES + 1):
        payload = {"fromDate": from_day.isoformat(), "toDate": to_day.isoformat(), "pageNumber": page,
                   "pageSize": page_size, "marketId": market_id, "customFilter": contract_code}
        context = f'IME CDC history for {contract_type}, {start_date} to {end_date}, page {page}'

        try:
            response = requests.post(url, json=payload, headers=headers, timeout=_timeout)
            if response.status_code != 200:
                raise ValueError(f'HTTP {response.status_code}')
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError('expected a JSON object')
            success = data.get('Success')
            if type(success) is not bool:
                raise ValueError('missing or invalid Success flag')
            if not success:
                raise ValueError('provider reported failure (Success=false)')

            total, rows, has_next = data.get('TotalCount'), data.get('Data'), data.get('HasNextPage')
            if type(total) is not int or total < 0:
                raise ValueError('missing or invalid TotalCount')
            if type(has_next) is not bool:
                raise ValueError('missing or invalid HasNextPage flag')
            if not isinstance(rows, list) or any(
                not isinstance(row, dict) or not {'ROW', 'DeliveryDate'} <= row.keys()
                for row in rows
            ):
                raise ValueError('missing or invalid Data records')

            if expected_total is not None and total != expected_total:
                raise ValueError(f'TotalCount changed from {expected_total} to {total}')
            expected_total = total
            received = len(all_data) + len(rows)
            if received > total:
                raise ValueError(f'received {received} records, exceeding TotalCount {total}')
            if has_next and received == total:
                raise ValueError('HasNextPage is true after reaching TotalCount')
            if not has_next and received != total:
                raise ValueError(f'incomplete history: received {received} of {total} records')
            if has_next and not rows:
                raise ValueError('pagination made no progress')

            validated_rows = [_validate_ime_cdc_observation(row, contract_code, from_day, to_day) for row in rows]
            # Compare the source observations without the source row numbering.
            page_records = {json.dumps({k: v for k, v in row.items() if k != 'ROW'}, sort_keys=True)
                            for row in rows}
            if len(page_records) != len(rows):
                raise ValueError('repeated observations within page')
            if seen & page_records:
                raise ValueError('repeated observations across pages')
            seen.update(page_records)
        except (requests.RequestException, ValueError) as exc:
            raise RuntimeError(f'{context}: {type(exc).__name__}: {exc}') from exc

        all_data.extend(validated_rows)
        if not has_next:
            break
        time.sleep(0.3)
    else:
        raise RuntimeError(f'{context}: pagination safety limit exceeded')

    if not all_data:
        return _public_frame(pd.DataFrame(columns=['GregorianDate', 'JalaliDate', 'TradeVolume', 'TradeValue',
                                                    'DeliveryGregorianDate', 'DeliveryJalaliDate']))
    all_data = pd.DataFrame(all_data)

    all_data.sort_values('PersianDate', inplace=True, ascending=False, ignore_index=True)
    all_data['DeliveryDate'] = pd.to_datetime(all_data['DeliveryDate']).dt.date
    all_data.drop('ROW', inplace=True, axis=1)
    all_data.rename({'ChangeOpenInterest': 'OpenInterestChange', 'C_Buy': 'CBuy', 'C_Sell': 'CSell',
               'Vol_Hoghooghi_Buy': 'InstitutionalBuyVolume', 'Vol_Hoghooghi_Sell': 'InstitutionalSellVolume',
               'Vol_Haghighi_Buy': 'RetailBuyVolume', 'Vol_Haghighi_Sell': 'RetailSellVolume',
               'Val_Hoghooghi_Buy': 'InstitutionalBuyValue', 'Val_Hoghooghi_Sell': 'InstitutionalSellValue',
               'Val_Haghighi_Buy': 'RetailBuyValue', 'Val_Haghighi_Sell': 'RetailSellValue', 'DT': 'GDate',
               'PersianDate': 'JDate', 'DeliveryDate': 'DeliveryGDate'}, inplace=True, axis=1)
    all_data['DeliveryJDate'] = all_data['DeliveryGDate'].apply(lambda delivery_g_date: jd.date.fromgregorian(date=delivery_g_date))
    all_data.sort_values(by='JDate', inplace=True, ignore_index=True)
    return _public_frame(all_data)
