import jdatetime as jd
import pandas as pd
import numpy as np
import requests
from persian import convert_ar_characters
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Tuple, Literal
import re
import time
import warnings
from ._data import boolean_series, identifier_series, jalali_date, number_series, time_string


def _public_frame(frame):
    for column in frame:
        if column == "Canceled":
            frame[column] = boolean_series(frame[column])
        elif column == "InstrumentCode":
            frame[column] = identifier_series(frame[column])
        elif column == "JalaliDate":
            frame[column] = frame[column].map(jalali_date)
        elif column == "Time":
            frame[column] = frame[column].map(time_string)
        elif (column in {"PriceChange", "YesterdayPrice", "OpeningPrice", "LowPrice", "HighPrice",
                         "ClosingPrice", "LastPrice", "TransactionCount", "TradeVolume", "TradeValue",
                         "TradeNumber", "Price", "NumberOfShares", "OldNumberOfShares", "NewNumberOfShares",
                         "MarketCap", "SharePercentage", "IndexValue", "LowIndexValue", "HighIndexValue",
                         "PercentageChange", "Change", "UnadjustedClosingPrice", "Capital"}
              or column.startswith(("Retail", "Institutional"))):
            frame[column] = number_series(frame[column])
    if frame.index.name == "JalaliDate":
        frame.index = pd.Index([jalali_date(x) for x in frame.index], name="JalaliDate")
    return frame


def get_share_changes() -> pd.DataFrame:
    """Return recent TSE/IFB share-count changes published by TSETMC.

    No arguments. Returns a DataFrame in provider order with Ticker,
    InstrumentName, JalaliDate (YYYY-MM-DD strings), OldNumberOfShares and
    NewNumberOfShares. Counts are shares, not trade volume or market value.
    The source-selected recent window is not a complete corporate-action archive.
    Request/JSON/schema errors propagate. See docs/tsetmc.md.
    """
    tse_url = "https://cdn.tsetmc.com/api/Instrument/GetInstrumentShareChangeByFlow/1/7"
    tse_share_changes = pd.DataFrame(requests.get(tse_url, timeout=15).json()['instrumentShareChange'])
    tse_share_changes.rename(columns={'lVal30': 'InstrumentName', 'lVal18AFC': 'Ticker', 'insCode': 'InstrumentCode'}, inplace=True)
    tse_share_changes.drop(['idn', 'InstrumentCode'], axis=1, inplace=True)
    tse_share_changes.rename(columns={'dEven': 'GregorianDate', 'numberOfShareOld': 'OldNumberOfShares',
                                          'numberOfShareNew': 'NewNumberOfShares'}, inplace=True)

    ifb_url = "https://cdn.tsetmc.com/api/Instrument/GetInstrumentShareChangeByFlow/2/7"
    ifb_share_changes = pd.DataFrame(requests.get(ifb_url, timeout=15).json()['instrumentShareChange'])
    ifb_share_changes.rename(columns={'lVal30': 'InstrumentName', 'lVal18AFC': 'Ticker', 'insCode': 'InstrumentCode'}, inplace=True)
    ifb_share_changes.drop(['idn', 'InstrumentCode'], axis=1, inplace=True)
    ifb_share_changes.rename(columns={'dEven': 'GregorianDate', 'numberOfShareOld': 'OldNumberOfShares',
                                          'numberOfShareNew': 'NewNumberOfShares'}, inplace=True)

    share_changes = pd.concat([tse_share_changes, ifb_share_changes], axis=0, ignore_index=True)
    share_changes['GregorianDate'] = pd.to_datetime(share_changes['GregorianDate'].astype(str)).dt.date
    share_changes['JalaliDate'] = share_changes['GregorianDate'].apply(lambda g: jd.date.fromgregorian(year=g.year, month=g.month, day=g.day))
    share_changes.drop('GregorianDate', axis=1, inplace=True)
    share_changes['InstrumentName'] = share_changes['InstrumentName'].apply(lambda name: convert_ar_characters(name))
    share_changes['Ticker'] = share_changes['Ticker'].apply(lambda name: convert_ar_characters(name))
    return _public_frame(share_changes)


def get_price_adjustments() -> pd.DataFrame:
    """Return TSETMC's published TSE/IFB price-adjustment event records.

    No arguments. Returns instrument identity, JalaliDate strings, ClosingPrice
    and UnadjustedClosingPrice in source rials, in provider order. These are
    event/reference records, not a continuous adjusted-price or total-return
    series; use get_ticker_historical_data(adjust_prices=True) for added price
    columns. Source coverage is not certified complete. Request/JSON/schema
    errors propagate. See docs/tsetmc-adjustment.md.
    """
    tse_url = "https://cdn.tsetmc.com/api/ClosingPrice/GetPriceAdjustByFlow/1/100000"
    tse_price_adjustments = pd.DataFrame(requests.get(tse_url, timeout=15).json()['priceAdjust'])
    tse_price_adjustments['Ticker'] = None
    tse_price_adjustments['InstrumentName'] = None
    tse_price_adjustments['InstrumentCode'] = None
    for index, tse_price_adjustments_record in tse_price_adjustments.iterrows():
        tse_price_adjustments.at[index, 'Ticker'] = tse_price_adjustments_record['instrument']['lVal18AFC']
        tse_price_adjustments.at[index, 'InstrumentName'] = tse_price_adjustments_record['instrument']['lVal30']
        tse_price_adjustments.at[index, 'InstrumentCode'] = tse_price_adjustments_record['instrument']['insCode']
    tse_price_adjustments.drop(['instrument', 'insCode', 'corporateTypeCode'], axis=1, inplace=True)
    tse_price_adjustments.rename(columns={'dEven': 'GregorianDate', 'pClosing': 'ClosingPrice',
                                          'pClosingNotAdjusted': 'UnadjustedClosingPrice'}, inplace=True)

    ifb_url = "https://cdn.tsetmc.com/api/ClosingPrice/GetPriceAdjustByFlow/2/100000"
    ifb_price_adjustments = pd.DataFrame(requests.get(ifb_url, timeout=15).json()['priceAdjust'])
    ifb_price_adjustments['Ticker'] = None
    ifb_price_adjustments['InstrumentName'] = None
    ifb_price_adjustments['InstrumentCode'] = None
    for index, ifb_price_adjustments_record in ifb_price_adjustments.iterrows():
        ifb_price_adjustments.at[index, 'Ticker'] = ifb_price_adjustments_record['instrument']['lVal18AFC']
        ifb_price_adjustments.at[index, 'InstrumentName'] = ifb_price_adjustments_record['instrument']['lVal30']
        ifb_price_adjustments.at[index, 'InstrumentCode'] = ifb_price_adjustments_record['instrument']['insCode']
    ifb_price_adjustments.drop(['instrument', 'insCode', 'corporateTypeCode'], axis=1, inplace=True)
    ifb_price_adjustments.rename(columns={'dEven': 'GregorianDate', 'pClosing': 'ClosingPrice',
                                          'pClosingNotAdjusted': 'UnadjustedClosingPrice'}, inplace=True)

    price_adjustments = pd.concat([tse_price_adjustments, ifb_price_adjustments], axis=0, ignore_index=True)
    price_adjustments['GregorianDate'] = pd.to_datetime(price_adjustments['GregorianDate'].astype(str)).dt.date
    price_adjustments['JalaliDate'] = price_adjustments['GregorianDate'].apply(lambda g: jd.date.fromgregorian(year=g.year, month=g.month, day=g.day))
    price_adjustments.drop('GregorianDate', axis=1, inplace=True)
    price_adjustments['InstrumentName'] = price_adjustments['InstrumentName'].apply(lambda name: convert_ar_characters(name))
    price_adjustments['Ticker'] = price_adjustments['Ticker'].apply(lambda name: convert_ar_characters(name))
    return _public_frame(price_adjustments)


def get_supervision_lists() -> pd.DataFrame:
    """Return reasons from TSETMC's selected supervision lists.

    No arguments. Returns InstrumentCode (string), Ticker, InstrumentName and
    Reasons, with one row per nonempty published reason. An instrument can have
    several rows. The selected source lists are not a complete exchange-status
    history. Request/JSON/schema errors propagate. See docs/tsetmc.md.
    """
    supervision_lists = []
    for index in range(1, 4):
        url = f"https://cdn.tsetmc.com/api/Supervision/GetSupervisionListBySourceID/1/{index}"
        supervision_lists.append(pd.DataFrame(requests.get(url, timeout=15).json()['supervision']))
    supervision_lists = pd.concat(supervision_lists, ignore_index=True)

    supervision_lists['Ticker'] = None
    supervision_lists['InstrumentName'] = None
    for index, supervision_list_record in supervision_lists.iterrows():
        supervision_lists.at[index, 'Ticker'] = supervision_list_record['instrument']['lVal18AFC']
        supervision_lists.at[index, 'InstrumentName'] = supervision_list_record['instrument']['lVal30']

    supervision_lists = supervision_lists[['insCode', 'reasons', 'Ticker', 'InstrumentName']]
    supervision_lists.rename(columns={'insCode': 'InstrumentCode', 'reasons': 'Reasons'}, inplace=True)

    supervision_lists['Reasons'] = supervision_lists['Reasons'].str.split('<br>')
    supervision_lists = supervision_lists.explode('Reasons').reset_index(drop=True)
    supervision_lists = supervision_lists[supervision_lists['Reasons'] != '']
    return _public_frame(supervision_lists)


def _request_history_member(path, member, jdate, instrument_code):
    gdate = jd.date(*map(int, str(jdate).split('-'))).togregorian().strftime('%Y%m%d')
    url = f'https://cdn.tsetmc.com/api/{path}/{instrument_code}/{gdate}'
    try:
        response = requests.get(url, timeout=15)
    except requests.RequestException:
        return None
    if not 200 <= response.status_code < 300:
        return None
    try:
        payload = response.json()
    except ValueError:
        return None
    return payload.get(member) if isinstance(payload, dict) else None


def _history_records_frame(rows, date_field, numeric_fields):
    # Keep raw financial values for normalization after concatenation.
    values = [row.get(field) for row in rows for field in numeric_fields]
    if any(type(value) not in (int, float, str) for value in values):
        return None
    dates = pd.Series([str(row.get(date_field)) for row in rows])
    if not dates.str.fullmatch(r'\d{8}|\d{4}-\d{2}-\d{2}').all():
        return None
    try:
        parsed_dates = pd.to_datetime(dates, format='mixed').astype('datetime64[ns]').dt.date
        if not np.isfinite(number_series(pd.Series(values, dtype=object))).all():
            return None
    except ValueError:
        return None
    data = pd.DataFrame(rows)
    data[date_field] = parsed_dates
    return data


def _collect_dated_history(fetch, args, max_workers, reader):
    results = []
    if args:
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            results = list(executor.map(fetch, args))

    failed_dates = tuple(date for (date, *_), result in zip(args, results) if result is None)
    empty_dates = tuple(date for (date, *_), result in zip(args, results) if result is not None and result.empty)
    observations = [result for result in results if result is not None and not result.empty]
    frame = pd.concat(observations, ignore_index=True) if observations else pd.DataFrame()
    requested = len(args)
    successful = requested - len(failed_dates)
    if not requested:
        status = 'NoTradingDates'
    elif failed_dates:
        status = 'Partial' if successful else 'Failed'
        warnings.warn(
            f'TSETMC {reader} omitted {len(failed_dates)} of {requested} requested trading dates. '
            "Inspect result.attrs['Retrieval']['FailedDates'] before using the history.",
            RuntimeWarning,
            stacklevel=3,
        )
    else:
        status = 'Success' if observations else 'Empty'
    frame.attrs['Retrieval'] = {
        'Status': status, 'RequestedDateCount': requested,
        'SuccessfulDateCount': successful, 'FailedDateCount': len(failed_dates),
        'EmptyDateCount': len(empty_dates), 'FailedDates': failed_dates, 'EmptyDates': empty_dates,
    }
    return frame


def _fetch_shareholders_for_date(args):
    jdate, instrument_code, isin = args
    rows = _request_history_member('Shareholder', 'shareShareholder', jdate, instrument_code)
    if not isinstance(rows, list):
        return None
    if not rows:
        return pd.DataFrame()
    source = f'shareholders for instrument {instrument_code!r} on {jdate}'
    for row in rows:
        if isinstance(row, dict):
            _check_instrument_identity(row, 'cIsin', isin, source)
    if any(not isinstance(row, dict) or not isinstance(row.get('shareHolderName'), str) for row in rows):
        return None
    return _history_records_frame(rows, 'dEven', ('numberOfShares', 'perOfShares'))


def get_ticker_historical_shareholders(ticker: str | None = None, _max_workers: int = 10, *,
                                      ticker_instrument_code: str | None = None) -> pd.DataFrame:
    """Return published shareholders across a ticker's available trading dates.

    Parameters
    ----------
    ticker : str, optional
        Exact Ticker from get_tickers(tse=True, ifb=True), required when no code is supplied.
    _max_workers : int, default 10
        Legacy internal maximum concurrent date requests.
    ticker_instrument_code : str, optional
        InstrumentCode as an exact decimal string. Takes precedence over ticker.

    Returns
    -------
    pandas.DataFrame
        JalaliDate strings, ShareholderName, NumberOfShares and SharePercentage
        (percentage points), in collected provider order. Only published holders
        are represented; this is not an ownership register of every investor.
        Failed dates produce one RuntimeWarning and are listed with request
        counts in attrs['Retrieval']. Successful counts include explicit empty
        dates. Status distinguishes Success, Partial, Empty, Failed and
        NoTradingDates. Empty results use the legacy columnless frame.

    Notes
    -----
    Initial lookup/history failures propagate. Missing or invalid selectors,
    ambiguous names and missing or contradictory identity fields raise ValueError.
    Shareholder rows are checked against the selected security's cIsin.
    Returned dates come from the source's dEven. Diagnostic dates are the
    attempted trading dates from available price history.
    See docs/tsetmc.md.
    """
    instrument_code = _require_instrument_code(ticker, ticker_instrument_code)
    jdates = get_ticker_historical_data(ticker_instrument_code=instrument_code).index.tolist()
    args = []
    if jdates:
        identity = _get_history_identity(instrument_code, 'cIsin')
        args = [(jdate, instrument_code, identity['cIsin']) for jdate in jdates]
    ticker_historical_shareholders = _collect_dated_history(
        _fetch_shareholders_for_date, args, _max_workers, 'get_ticker_historical_shareholders',
    )
    if ticker_historical_shareholders.empty:
        return ticker_historical_shareholders

    ticker_historical_shareholders.drop(
        columns=['shareHolderID', 'cIsin', 'change', 'changeAmount', 'shareHolderShareID'],
        inplace=True, errors='ignore',
    )
    ticker_historical_shareholders.rename(
        columns={'shareHolderName': 'ShareholderName', 'dEven': 'GregorianDate',
                 'numberOfShares': 'NumberOfShares', 'perOfShares': 'SharePercentage'}, inplace=True,
    )
    ticker_historical_shareholders['ShareholderName'] = ticker_historical_shareholders['ShareholderName'].apply(convert_ar_characters)
    ticker_historical_shareholders['JalaliDate'] = ticker_historical_shareholders['GregorianDate'].apply(
        lambda day: jd.date.fromgregorian(date=day),
    )
    ticker_historical_shareholders.drop('GregorianDate', axis=1, inplace=True)

    return _public_frame(ticker_historical_shareholders)


_CLIENT_TYPE_COLUMNS = {
    'buy_I_Volume': 'RetailBuyVolume', 'buy_N_Volume': 'InstitutionalBuyVolume',
    'buy_I_Value': 'RetailBuyValue', 'buy_N_Value': 'InstitutionalBuyValue',
    'buy_I_Count': 'RetailBuyCount', 'buy_N_Count': 'InstitutionalBuyCount',
    'sell_I_Volume': 'RetailSellVolume', 'sell_N_Volume': 'InstitutionalSellVolume',
    'sell_I_Value': 'RetailSellValue', 'sell_N_Value': 'InstitutionalSellValue',
    'sell_I_Count': 'RetailSellCount', 'sell_N_Count': 'InstitutionalSellCount',
}


def _fetch_client_types_for_date(args):
    jdate, instrument_code = args
    row = _request_history_member('ClientType/GetClientTypeHistory', 'clientType', jdate, instrument_code)
    if not isinstance(row, dict) or not row:
        return None
    _check_instrument_identity(row, 'insCode', instrument_code, f'client types for instrument {instrument_code!r} on {jdate}')
    return _history_records_frame([row], 'recDate', _CLIENT_TYPE_COLUMNS)


def _client_type_date_bound(value, name):
    if value is None:
        return None
    try:
        if isinstance(value, str) and re.fullmatch(r"\d{4}([-/])\d{2}\1\d{2}", value.strip()):
            return jalali_date(value)
    except ValueError as exc:
        raise ValueError(f"{name} must be a valid Jalali date (YYYY-MM-DD or YYYY/MM/DD)") from exc
    raise ValueError(f"{name} must be a valid Jalali date (YYYY-MM-DD or YYYY/MM/DD)")


def get_ticker_historical_trades_client_type(ticker: str | None = None, _max_workers: int = 10, *,
                                            ticker_instrument_code: str | None = None,
                                            start_date: str | None = None,
                                            end_date: str | None = None) -> pd.DataFrame:
    """Return a ticker's daily retail/institutional trading breakdown.

    Parameters
    ----------
    ticker : str, optional
        Exact Ticker from get_tickers(tse=True, ifb=True), required when no code is supplied.
    _max_workers : int, default 10
        Legacy internal maximum concurrent date requests.
    ticker_instrument_code : str, optional
        InstrumentCode as an exact decimal string. Takes precedence over ticker.
    start_date, end_date : str, optional
        Inclusive Jalali session bounds in YYYY-MM-DD or YYYY/MM/DD form.
        Either bound can be omitted. Omitting both requests all available sessions.

    Returns
    -------
    pandas.DataFrame
        String JalaliDate index; Retail/Institutional Buy/Sell Volume, Value and
        Count columns. Values retain source rials; volume and investor counts
        are distinct. Provider date order is retained. Failed dates produce one
        RuntimeWarning and are listed with counts in attrs['Retrieval']. Status
        distinguishes Success, Partial, Failed and NoTradingDates. Failed and
        no-date results use the legacy columnless frame.

    Notes
    -----
    Missing or invalid selectors, ambiguous names and missing or contradictory
    instrument codes in returned records raise ValueError. Initial lookup and
    price-history errors propagate. Invalid or reversed bounds raise ValueError.
    Returned dates come from the source's recDate. Bounds apply to diagnostic
    and requested trading dates from available price history. No request is
    made for a date absent from that history. See docs/tsetmc.md.
    """
    start = _client_type_date_bound(start_date, "start_date")
    end = _client_type_date_bound(end_date, "end_date")
    if start is not None and end is not None and start > end:
        raise ValueError("start_date must be on or before end_date")
    instrument_code = _require_instrument_code(ticker, ticker_instrument_code)
    jdates = get_ticker_historical_data(ticker_instrument_code=instrument_code).index.tolist()
    args = [(jdate, instrument_code) for jdate in jdates
            if (start is None or jdate >= start) and (end is None or jdate <= end)]

    ticker_historical_trades_client_type = _collect_dated_history(
        _fetch_client_types_for_date, args, _max_workers, 'get_ticker_historical_trades_client_type',
    )
    if ticker_historical_trades_client_type.empty:
        return ticker_historical_trades_client_type
    ticker_historical_trades_client_type.rename(
        columns={'recDate': 'GregorianDate', 'insCode': 'InstrumentCode', **_CLIENT_TYPE_COLUMNS},
        inplace=True,
    )
    ticker_historical_trades_client_type['JalaliDate'] = ticker_historical_trades_client_type['GregorianDate'].apply(
        lambda day: jd.date.fromgregorian(date=day),
    )

    ticker_historical_trades_client_type.drop(['GregorianDate', 'InstrumentCode'], axis=1, inplace=True)
    ticker_historical_trades_client_type.set_index('JalaliDate', inplace=True)
    return _public_frame(ticker_historical_trades_client_type)


def _fetch_shares_no_for_date(args):
    jdate, instrument_code, identity = args
    try:
        gdate = jd.date(*map(int, str(jdate).split('-'))).togregorian().isoformat().replace('-', '')
        url = f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentHistory/{instrument_code}/{gdate}"
        response = requests.get(url, timeout=15)
        if not 200 <= response.status_code < 300:
            return jdate, None
        row = response.json()['instrumentHistory']
        raw_shares = row['zTitad']
        shares = int(raw_shares)
    except (requests.RequestException, KeyError, TypeError, ValueError, OverflowError):
        return jdate, None
    if isinstance(raw_shares, bool) or shares <= 0 or (isinstance(raw_shares, float) and raw_shares != shares):
        return jdate, None
    source = f'share count for instrument {instrument_code!r} on {jdate}'
    # Instrument history can report a placeholder code alongside the actual instrument identifiers.
    if row.get('insCode') is not None and str(row['insCode']) != '0':
        _check_instrument_identity(row, 'insCode', instrument_code, source)
    for field in ('instrumentID', 'cIsin'):
        _check_instrument_identity(row, field, identity[field], source)
    # TSETMC's dated snapshot normally omits dEven. Validate it when supplied.
    if 'dEven' in row and str(row['dEven']) != gdate:
        return jdate, None
    return jdate, shares


def get_ticker_historical_market_caps(ticker: str | None = None, _max_workers: int = 10, *,
                                      ticker_instrument_code: str | None = None) -> pd.DataFrame:
    """Calculate daily official closing price times historical shares.

    Parameters
    ----------
    ticker : str, optional
        Exact Ticker from get_tickers(tse=True, ifb=True), required when no code is supplied.
    _max_workers : int, default 10
        Legacy internal maximum concurrent share-count requests.
    ticker_instrument_code : str, optional
        InstrumentCode as an exact decimal string. Takes precedence over ticker.

    Returns
    -------
    pandas.DataFrame
        String JalaliDate index with ClosingPrice (rials), NumberOfShares and
        MarketCap (rials), in price-history order. Failed share-count dates stay
        missing; they are not zero capitalization. This calculation is distinct
        from IFB's official aggregate MarketValue series. Initial lookup/history
        failures propagate; individual share-count failures are suppressed.

    Notes
    -----
    Missing or invalid selectors, ambiguous names and missing or contradictory
    identity fields raise ValueError. Historical share counts are checked
    against the selected instrument's instrumentID and cIsin. TSETMC's snapshot
    date is set by the request. When the response includes dEven, it must match
    the requested Gregorian session. See docs/tsetmc.md.
    """
    ticker_instrument_code = _require_instrument_code(ticker, ticker_instrument_code)
    df = get_ticker_historical_data(ticker_instrument_code=ticker_instrument_code)[['ClosingPrice']]
    identity = _get_history_identity(ticker_instrument_code, 'instrumentID', 'cIsin') if len(df) else None
    date_args = [(jdate, ticker_instrument_code, identity) for jdate in df.index]

    with ThreadPoolExecutor(max_workers=_max_workers) as executor:
        results = list(executor.map(_fetch_shares_no_for_date, date_args))

    shares_no_dict = dict(results)
    df['NumberOfShares'] = df.index.map(shares_no_dict.get)

    df['MarketCap'] = df['NumberOfShares'] * df['ClosingPrice']
    return _public_frame(df)


def _check_instrument_identity(row, field, expected, source):
    observed = row.get(field) if isinstance(row, dict) else None
    if field == 'insCode':
        observed = str(observed)
        valid = observed.isdecimal()
    else:
        valid = isinstance(observed, str) and bool(observed.strip())
    if not valid:
        raise ValueError(f'TSETMC {source} contains a missing or invalid {field}.')
    if observed != expected:
        raise ValueError(f'TSETMC {source} contains mismatched {field} {observed!r}; expected {expected!r}.')


def _get_history_identity(instrument_code, *fields):
    url = f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentInfo/{instrument_code}"
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    row = response.json()['instrumentInfo']
    source = f'instrument details for instrument {instrument_code!r}'
    _check_instrument_identity(row, 'insCode', instrument_code, source)
    for field in fields:
        if not isinstance(row.get(field), str) or not row[field].strip():
            raise ValueError(f'TSETMC {source} contains a missing or invalid {field}.')
    return row


def _get_ticker_info_with_instrument_code(instrument_id: int):
    try:
        url = f"https://cdn.tsetmc.com/api/Instrument/GetInstrumentInfo/{instrument_id}"
        data = requests.get(url, timeout=15).json()['instrumentInfo']
        return instrument_id, data.get('lVal18AFC', ''), data.get('lVal30', '')
    except:
        return instrument_id, None, None


def _update_ticker_info_parallel(df: pd.DataFrame, _max_workers: int = 10) -> pd.DataFrame:
    instrument_codes = df['InstrumentID'].tolist()

    with ThreadPoolExecutor(max_workers=_max_workers) as executor:
        results = list(executor.map(_get_ticker_info_with_instrument_code, instrument_codes))

    info_df = pd.DataFrame(results, columns=['InstrumentID', 'Ticker', 'InstrumentName']).set_index('InstrumentID')

    df = df.set_index('InstrumentID')
    df[['Ticker', 'InstrumentName']] = info_df
    return df.reset_index()


def _get_static_data() -> Tuple[pd.DataFrame, pd.DataFrame]:
    url = "https://cdn.tsetmc.com/api/StaticData/GetStaticData"
    static_data_combined = requests.get(url, timeout=15).json()['staticData']
    paper_types = []
    industrial_groups = []
    for static_data in static_data_combined:
        if static_data['type'] == 'IndustrialGroup':
            industrial_groups.append(static_data)
        elif static_data['type'] == 'PaperType':
            paper_types.append(static_data)

    paper_types = pd.DataFrame(paper_types)
    paper_types['name'] = paper_types['name'].apply(lambda name: convert_ar_characters(name.strip()))
    # paper_types['description'] = paper_types['description'].apply(lambda description: description.strip())
    paper_types.drop(['description', 'type'], axis=1, inplace=True)
    paper_types.rename(columns={'code': 'Code', 'name': 'Instrument', 'id': 'ID'}, inplace=True)

    industrial_groups = pd.DataFrame(industrial_groups)
    industrial_groups['name'] = industrial_groups['name'].apply(lambda name: convert_ar_characters(name.strip()))
    # industrial_groups['description'] = industrial_groups['description'].apply(lambda description: description.strip())
    industrial_groups.drop(['description', 'type'], axis=1, inplace=True)
    industrial_groups.rename(columns={'code': 'Code', 'name': 'IndustryGroup', 'id': 'ID'}, inplace=True)
    industrial_groups = industrial_groups[['ID', 'Code', 'IndustryGroup']]

    return paper_types, industrial_groups


def adjust_historical_prices(data: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with TSETMC reference-price-based backward-adjusted prices.

    Supply one instrument's raw history, including ClosingPrice, YesterdayPrice,
    LastPrice, OpeningPrice, LowPrice and HighPrice. Dates must be in GregorianDate
    (Gregorian), JalaliDate (Jalali), a DatetimeIndex, or the JalaliDate index returned by
    get_ticker_historical_data. Identifier columns, when present, must describe
    one known instrument; histories from different instruments must be processed
    separately, even when their tickers match.

    Calculation uses ascending actual dates and every supplied observation,
    including zero-trade rows. Each ratio is the current YesterdayPrice divided
    by the preceding ClosingPrice. A row's AdjustmentFactor is the product of all
    subsequent ratios. The latest supplied date has factor 1; filtering BEFORE
    calling this function changes that endpoint. Later actions can revise older
    adjusted levels. The oldest reference is unused, since no preceding close
    is available. Gaps are linked as observed, not certified as complete sessions
    or classified as corporate actions.

    Append AdjustmentFactor and AdjustedClosingPrice, AdjustedLastPrice,
    AdjustedOpeningPrice, AdjustedLowPrice and AdjustedHighPrice as float64 values
    without rounding. Preserve the index, row order and all raw columns. Empty
    histories return empty added columns; a single row has factor 1.

    Raise ValueError for missing columns/dates, duplicate dates, instrument
    mixing, invalid prices/references or nonfinite arithmetic. Prices must be
    positive and finite, except OpeningPrice may be zero even on traded rows:
    TSETMC can supply a zero opening field while reporting positive trade
    prices. Preserve that zero in AdjustedOpeningPrice without imputing a price.
    Other zero non-closing prices require TransactionCount == 0. Positive
    reference prices of 1000 are valid.
    No network requests are made. This is not a validated total-return series.

    Usage
    -----
    data is the required raw pandas DataFrame; see the input-column/date contract above.
    """
    prices = ['ClosingPrice', 'LastPrice', 'OpeningPrice', 'LowPrice', 'HighPrice']
    if not data.columns.is_unique:
        raise ValueError('Historical data must have unique column names.')
    missing = [column for column in prices + ['YesterdayPrice'] if column not in data]
    if missing:
        raise ValueError(f'Missing historical price columns: {missing}')
    result = data.copy()
    if data.empty:
        for column in ['AdjustmentFactor'] + ['Adjusted' + price for price in prices]:
            result[column] = np.array([], dtype=float)
        return result

    identifiers = [column for column in ['InstrumentCode', 'insCode'] if column in data]
    if not identifiers and 'Ticker' in data:
        identifiers = ['Ticker']
    for column in identifiers:
        values = data[column]
        if values.isna().any() or values.astype(str).str.strip().eq('').any() or values.nunique() != 1:
            raise ValueError(f'Historical data must contain one known instrument ({column}).')

    try:
        if 'GregorianDate' in data:
            dates = pd.to_datetime(data['GregorianDate'].astype(str), errors='raise', format='mixed')
        elif 'JalaliDate' in data or data.index.name == 'JalaliDate':
            source = data['JalaliDate'] if 'JalaliDate' in data else data.index
            dates = pd.to_datetime([
                (value if isinstance(value, jd.date) else jd.date(*map(int, str(value).split('-')))).togregorian()
                for value in source
            ])
        elif isinstance(data.index, pd.DatetimeIndex):
            dates = data.index
        else:
            raise ValueError('Supply GregorianDate, JalaliDate, a DatetimeIndex or a JalaliDate index.')
        dates = pd.DatetimeIndex(dates).normalize()
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError(f'Invalid historical dates: {exc}') from exc
    if dates.isna().any() or dates.has_duplicates:
        raise ValueError('Historical dates must be present and unique per instrument.')
    order = np.argsort(dates.asi8, kind='stable')

    numeric = {}
    zero_trade = (data['TransactionCount'].eq(0).fillna(False).to_numpy(dtype=bool)
                  if 'TransactionCount' in data else np.zeros(len(data), dtype=bool))
    for column in prices + ['YesterdayPrice']:
        values = pd.to_numeric(data[column], errors='coerce').to_numpy(dtype=float, na_value=np.nan)
        checked = values[order][1:] if column == 'YesterdayPrice' else values
        valid = np.isfinite(checked) & (checked > 0)
        if column == 'OpeningPrice':
            valid |= values == 0
        elif column in prices and column != 'ClosingPrice':
            valid |= zero_trade & (values == 0)
        if not valid.all():
            requirement = 'nonnegative' if column == 'OpeningPrice' else 'positive'
            raise ValueError(f'{column} must contain finite {requirement} prices; '
                             'zero LastPrice/LowPrice/HighPrice require TransactionCount == 0.')
        numeric[column] = values

    with np.errstate(over='ignore', under='ignore', invalid='ignore', divide='ignore'):
        subsequent = np.ones(len(data), dtype=float)
        subsequent[:-1] = numeric['YesterdayPrice'][order][1:] / numeric['ClosingPrice'][order][:-1]
        chronological_factors = np.cumprod(subsequent[::-1])[::-1]
        factors = np.empty(len(data), dtype=float)
        factors[order] = chronological_factors
        if not (np.isfinite(factors) & (factors > 0)).all():
            raise ValueError('Adjustment factors must remain finite and positive.')
        result['AdjustmentFactor'] = factors
        for column in prices:
            adjusted = numeric[column] * factors
            if not np.isfinite(adjusted).all() or ((numeric[column] > 0) & (adjusted == 0)).any():
                raise ValueError(f'Adjusted{column} must remain finite and positive for positive prices.')
            result['Adjusted' + column] = adjusted
    return result


def get_ticker_historical_data(ticker: str | None=None, ticker_instrument_code: str | None=None, *,
                               adjust_prices: bool=False) -> pd.DataFrame | None:
    """Download official TSETMC daily history with a Jalali date index.

    ticker is resolved only when ticker_instrument_code is None. ClosingPrice is
    pClosing (official close); LastPrice is pDrCotVal (last trade), and
    YesterdayPrice is priceYesterday (exchange reference). With adjust_prices
    False, return raw columns. True appends floating-point adjusted prices via
    adjust_historical_prices, anchored at the latest returned observation.
    All raw observations and non-price fields remain unchanged. No date filter
    is applied. Provider request errors propagate. A missing ticker returns
    None, and a valid empty daily history returns an empty DataFrame.
    Ambiguous tickers, missing or mismatched daily instrument codes and
    invalid adjustment inputs raise ValueError.

    Usage
    -----
    ticker/ticker_instrument_code default to None; supply at least one. Discover
    Ticker/InstrumentCode with get_tickers(tse=True, ifb=True). An explicit code
    takes precedence. When a normalized exact ticker has multiple codes,
    choose the intended InstrumentCode and pass it as ticker_instrument_code.
    Prices and trade value retain source rials. Sort the string date index
    explicitly before return calculations.
    """
    if ticker_instrument_code is None:
        ticker_instrument_code = _find_instrument_code(ticker)
    if ticker_instrument_code != '':
        url = f"https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/{ticker_instrument_code}/0"
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        records = response.json()['closingPriceDaily']
        if not isinstance(records, list):
            raise ValueError('TSETMC closingPriceDaily must be a list of daily records.')
        if not records:
            ticker_historical_data = pd.DataFrame(columns=[
                'PriceChange', 'LowPrice', 'HighPrice', 'YesterdayPrice', 'OpeningPrice',
                'ClosingPrice', 'LastPrice', 'TransactionCount', 'TradeVolume', 'TradeValue',
            ], index=pd.Index([], name='JalaliDate'))
            return _public_frame(adjust_historical_prices(ticker_historical_data) if adjust_prices else ticker_historical_data)
        # Check the raw IDs before pandas can coerce them into numbers.
        requested_code = str(ticker_instrument_code)
        for row in records:
            code = str(row.get('insCode')) if isinstance(row, dict) else ''
            if not code.isdecimal():
                raise ValueError(f'TSETMC daily history for instrument {requested_code!r} contains a missing or invalid insCode.')
            if code != requested_code:
                raise ValueError(f'TSETMC daily history for instrument {requested_code!r} contains mismatched insCode {code!r}.')
        ticker_historical_data = pd.DataFrame(records)
        ticker_historical_data.drop(['insCode', 'iClose', 'id', 'hEven', 'yClose', 'last'], axis=1, inplace=True)
        ticker_historical_data.rename(columns={'priceChange': 'PriceChange', 'priceMin': 'LowPrice', 'priceMax': 'HighPrice',
                                               'priceYesterday': 'YesterdayPrice', 'priceFirst': 'OpeningPrice',
                                               'dEven': 'GregorianDate', 'pClosing': 'ClosingPrice',
                                               'pDrCotVal': 'LastPrice', 'zTotTran': 'TransactionCount', 'qTotTran5J': 'TradeVolume',
                                               'qTotCap': 'TradeValue'}, inplace=True)
        ticker_historical_data['GregorianDate'] = pd.to_datetime(ticker_historical_data['GregorianDate'], format='%Y%m%d').dt.date
        ticker_historical_data['JalaliDate'] = ticker_historical_data['GregorianDate'].apply(lambda g_date: jd.date.fromgregorian(year=g_date.year, month=g_date.month, day=g_date.day))
        ticker_historical_data.drop('GregorianDate', axis=1, inplace=True)
        ticker_historical_data.set_index('JalaliDate', inplace=True)
        ticker_historical_data = _public_frame(ticker_historical_data)
        if adjust_prices:
            ticker_historical_data = adjust_historical_prices(ticker_historical_data)
        return _public_frame(ticker_historical_data)
    else:
        print('Could not find ticker instrument code to download the historical data.')
        return None


def _find_instrument_code(search_key: str, trade_type: Literal['Ordinary', 'Block', 'Jobrani', 'Omde'] = 'Ordinary') -> str:
    search_key = convert_ar_characters(search_key).strip()
    response = requests.get(f'https://cdn.tsetmc.com/api/Instrument/GetInstrumentSearch/{search_key}', timeout=15)
    response.raise_for_status()
    records = response.json()['instrumentSearch']
    if not isinstance(records, list):
        raise ValueError('TSETMC instrumentSearch must be a list of instruments.')

    code_field = {'Block': 'insCode2', 'Jobrani': 'insCode3', 'Omde': 'insCode4'}.get(trade_type, 'insCode')
    codes = set()
    for row in records:
        if convert_ar_characters(row['lVal18AFC']).strip() == search_key:
            code = str(row.get(code_field))
            if not code.isdecimal():
                raise ValueError(f'TSETMC search for ticker {search_key!r} contains a missing or invalid {code_field}.')
            codes.add(code)
    if not codes:
        print('The search key you entered is not present.')
        return ''
    if len(codes) > 1:
        raise ValueError(f'Ambiguous TSETMC ticker {search_key!r}. Candidate instrument codes: {", ".join(sorted(codes))}.')
    return codes.pop()


    # url = "https://old.tsetmc.com/tsev2/data/MarketWatchInit.aspx?h=0&r=0"
    # response = requests.get(url, timeout=15, timeout=10)
    # time.sleep(5)
    # raw_text = response.text
    #
    # percent_index = raw_text.find('%')
    # if percent_index == -1:
    #     raise ValueError("No '%' found in the response.")
    # trimmed_text = raw_text[percent_index + 1:]
    # if '@' not in trimmed_text:
    #     raise ValueError("The trimmed response does not contain '@'. Unexpected format.")
    #
    # _, main_data = trimmed_text.split('@', 1)
    # records = [row for row in main_data.split(';') if row.strip()]
    # parsed_data = [row.split(',') for row in records]
    #
    # market_watch = pd.DataFrame(parsed_data)
    # market_watch = market_watch.iloc[:, [0, 2, 3]]
    # market_watch.rename(columns={0: 'InstrumentID', 2: 'Ticker', 3: 'InstrumentName'}, inplace=True)
    #
    # unknown_instrument_codes = market_watch[market_watch['Ticker'].astype(str).str.fullmatch(r'\d+(\.\d+)?')].copy()
    # known_instrument_codes = market_watch[~market_watch['Ticker'].astype(str).str.fullmatch(r'\d+(\.\d+)?')].copy()
    # known_instrument_codes['Ticker'] = known_instrument_codes['Ticker'].apply(lambda ar_ticker: convert_ar_characters(ar_ticker))
    #
    # if ticker in known_instrument_codes['Ticker'].values:
    #     found_item = known_instrument_codes[known_instrument_codes['Ticker'] == ticker]
    #     return found_item['InstrumentID'].values[0]
    # else:
    #     tree_map_instrument_codes = _get_instrument_codes_tree_map()
    #     if ticker in tree_map_instrument_codes['Ticker'].values:
    #         found_item = tree_map_instrument_codes[tree_map_instrument_codes['Ticker'] == ticker]
    #         return found_item['InstrumentID'].values[0]
    #     else:
    #         unknown_instrument_codes = _update_ticker_info_parallel(unknown_instrument_codes)
    #         unknown_instrument_codes['Ticker'] = unknown_instrument_codes['Ticker'].apply(lambda ar_ticker: convert_ar_characters(ar_ticker))
    #         # still_unknown_instrument_codes = unknown_instrument_codes[unknown_instrument_codes['Ticker'].astype(str).str.fullmatch(r'\d+(\.\d+)?')].copy()
    #         if ticker in unknown_instrument_codes['Ticker'].values:
    #             found_item = unknown_instrument_codes[unknown_instrument_codes['Ticker'] == ticker]
    #             return found_item['InstrumentID'].values[0]
    # return ''


def _require_instrument_code(ticker: str | None, ticker_instrument_code: str | None) -> str:
    if ticker_instrument_code is not None:
        if (not isinstance(ticker_instrument_code, str)
                or not ticker_instrument_code.isascii() or not ticker_instrument_code.isdecimal()):
            raise ValueError('ticker_instrument_code must be a nonempty string of ASCII decimal digits.')
        return ticker_instrument_code
    if not isinstance(ticker, str) or not ticker.strip():
        raise ValueError('Supply a ticker name or ticker_instrument_code.')
    code = _find_instrument_code(ticker)
    if not code:
        raise ValueError(f'TSETMC ticker {ticker!r} was not found.')
    return code


def get_ticker_intraday_trades(ticker: str | None = None, *, ticker_instrument_code: str | None = None) -> pd.DataFrame:
    """Return the source's last-session individual trades for a ticker.

    Parameters
    ----------
    ticker : str, optional
        Exact Ticker from get_tickers(tse=True, ifb=True), required when no code is supplied.
    ticker_instrument_code : str, optional
        InstrumentCode as an exact decimal string. Takes precedence over ticker.

    Returns
    -------
    pandas.DataFrame
        TradeNumber (sequence, not count), Time (HH:MM:SS), TradeVolume, Price
        (source rials) and Canceled (nullable boolean), in provider order.
        Canceled trades are retained. No date column or historical-session
        selector is supplied; do not assume the session is today or finalized.

    Notes
    -----
    Request/JSON/schema errors propagate. Missing or invalid selectors and
    ambiguous names raise ValueError, as does a contradictory code in a trade
    row. When TSETMC returns null codes, the rows have no independent instrument
    identifier. See docs/tsetmc.md.
    """
    ticker_instrument_code = _require_instrument_code(ticker, ticker_instrument_code)
    url = f"https://cdn.tsetmc.com/api/Trade/GetTrade/{ticker_instrument_code}"
    records = requests.get(url, timeout=15).json()['trade']
    source = f'intraday trades for instrument {ticker_instrument_code!r}'
    for row in records:
        if row.get('insCode') is not None:
            _check_instrument_identity(row, 'insCode', ticker_instrument_code, source)
    ticker_intraday_trades = pd.DataFrame(records)
    ticker_intraday_trades.drop(['insCode', 'dEven', 'qTitNgJ', 'iSensVarP', 'pPhSeaCotJ', 'pPbSeaCotJ',
                                 'iAnuTran', 'xqVarPJDrPRf'], axis=1, inplace=True)
    ticker_intraday_trades.rename(columns={'nTran': 'TradeNumber', 'hEven': 'Time', 'qTitTran': 'TradeVolume', 'pTran':
        'Price', 'canceled': 'Canceled'}, inplace=True)
    ticker_intraday_trades['Time'] = pd.to_datetime(ticker_intraday_trades['Time'], format="%H%M%S").dt.time
    return _public_frame(ticker_intraday_trades)


def _get_instrument_codes_tree_map() -> pd.DataFrame:
    sector = 0
    size = 20000
    based_on: str = 1

    url = ("https://cdn.tsetmc.com/api/ClosingPrice/GetMarketMap?"
           "market=AllAll-TseAll-OtcAll-TseDebt-TseEtf-TseDerivative-TseStock-OtcDebt-OtcEtf-OtcBase-OtcDerivative-OtcStock-&"
           f"size={size}&sector={sector}&typeSelected={based_on}&hEven=0")
    tree_map_data = pd.DataFrame(requests.get(url, timeout=15).json())
    time.sleep(5)
    instrument_codes = tree_map_data.loc[:, ['insCode', 'lVal18AFC', 'lVal30']]
    instrument_codes.columns = ['InstrumentCode', 'Ticker', 'InstrumentName']
    instrument_codes['Ticker'] = instrument_codes['Ticker'].apply(lambda ticker_code: convert_ar_characters(ticker_code))
    return instrument_codes


def _instrument_code(value):
    code = str(value)
    if code.isascii() and code.isdecimal() and code.strip('0'):
        return code
    return None


def _index_name(value):
    return convert_ar_characters(value).replace('شاخص قیمت(وزنی-ارزشی)', 'شاخص قیمت (وزنی-ارزشی)')


def _get_tsetmc_records(url, member, source):
    response = requests.get(url, timeout=15)
    response.raise_for_status()
    if not 200 <= response.status_code < 300:
        raise requests.HTTPError(f'TSETMC {source} returned HTTP {response.status_code}.', response=response)
    payload = response.json()
    records = payload.get(member) if isinstance(payload, dict) else None
    if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
        raise ValueError(f'TSETMC {source} must contain a {member} list of records.')
    return records


def get_indexes_status() -> pd.DataFrame:
    """Discover selected TSE/IFB index names and latest published levels.

    No arguments. Returns a DataFrame indexed by Index; pass an exact index label
    to get_index_historical_data, get_index_last_intraday_data or
    get_index_companies. InstrumentCode is a string when the catalog supplies
    a valid code and missing otherwise. IndexValue/LowIndexValue/
    HighIndexValue are levels, PercentageChange is percentage points, and Time
    is HH:MM:SS. Source observation dates are not returned. This is a selected
    index list, without a freshness guarantee. Request/JSON/schema errors
    propagate. See docs/tsetmc.md.
    """
    tse_url = "https://cdn.tsetmc.com/api/Index/GetIndexB1LastAll/SelectedIndexes/1"
    tse_indexes_status = _get_tsetmc_records(tse_url, 'indexB1', 'SelectedIndexes/1')

    ifb_url = "https://cdn.tsetmc.com/api/Index/GetIndexB1LastAll/SelectedIndexes/2"
    ifb_indexes_status = _get_tsetmc_records(ifb_url, 'indexB1', 'SelectedIndexes/2')

    # Convert raw codes before pandas can coerce nullable integers to floats.
    indexes_status = pd.DataFrame(
        [dict(row, insCode=_instrument_code(row.get('insCode'))) for row in tse_indexes_status + ifb_indexes_status]
    )
    indexes_status.rename(columns={'insCode': 'InstrumentCode', 'hEven': 'Time', 'xDrNivJIdx004': 'IndexValue',
                                 'xPhNivJIdx004': 'HighIndexValue', 'xPbNivJIdx004': 'LowIndexValue', 'xVarIdxJRfV': 'PercentageChange',
                                 'indexChange': 'Change', 'lVal30': 'Index'}, inplace=True)
    indexes_status.drop(['dEven', 'c1', 'c2', 'c3', 'c4', 'last'], inplace=True, axis=1)
    indexes_status['Index'] = indexes_status['Index'].apply(_index_name)
    indexes_status.set_index('Index', inplace=True, drop=True)
    return _public_frame(indexes_status)


def _resolve_index_code(index):
    selected = get_indexes_status().loc[index, 'InstrumentCode']
    candidates = selected if isinstance(selected, pd.Series) else (selected,)
    codes = {_instrument_code(candidate) for candidate in candidates}
    if None in codes:
        raise ValueError(f'TSETMC catalog for index {index!r} contains a missing or invalid InstrumentCode.')
    if len(codes) != 1:
        raise ValueError(f'Ambiguous TSETMC index {index!r}. Candidate instrument codes: {", ".join(sorted(codes))}.')
    return codes.pop()


def _check_index_history_code(row, code, source):
    if 'insCode' not in row:
        raise ValueError(f'TSETMC {source} contains a missing insCode.')
    if _instrument_code(row['insCode']) is None:
        raise ValueError(f'TSETMC {source} contains an unverifiable insCode {row["insCode"]!r}.')
    _check_instrument_identity(row, 'insCode', code, source)


def _require_index_fields(row, required_fields, source):
    missing = required_fields.difference(row)
    if missing:
        raise ValueError(f'TSETMC {source} is missing {", ".join(sorted(missing))}.')


def _get_index_history(index, endpoint, member, required_fields):
    code = _resolve_index_code(index)
    source = f'{endpoint} for index {index!r} (code {code!r})'
    url = f'https://cdn.tsetmc.com/api/Index/{endpoint}/{code}'
    records = _get_tsetmc_records(url, member, source)
    for position, row in enumerate(records, start=1):
        row_source = f'{source} row {position}'
        _check_index_history_code(row, code, row_source)
        _require_index_fields(row, required_fields, row_source)
    return pd.DataFrame(records)


def get_index_historical_data(index: str) -> pd.DataFrame:
    """Return daily levels for an index selected by its exact published name.

    Parameters
    ----------
    index : str
        Exact label from get_indexes_status().index identifying one valid code.

    Returns
    -------
    pandas.DataFrame
        IndexValue indexed by string JalaliDate (YYYY-MM-DD), in provider order.
        No date filter or guaranteed continuous session coverage is supplied.
        Source levels retain the chosen price- or total-return index meaning.

    Raises
    ------
    KeyError
        If the index is absent from the selected catalog or history has no rows.
    ValueError
        If the name has ambiguous or invalid catalog codes, any row lacks a
        verifiable matching insCode, or the response schema is malformed.

    Request/JSON/schema errors also propagate. See docs/tsetmc.md.
    """
    index_historical_data = _get_index_history(
        index, 'GetIndexB2History', 'indexB2',
        {'dEven', 'xNivInuClMresIbs', 'xNivInuPbMresIbs', 'xNivInuPhMresIbs'},
    )
    index_historical_data.rename(columns={'insCode': 'InstrumentCode', 'dEven': 'GregorianDate', 'xNivInuClMresIbs': 'IndexValue', 'xNivInuPbMresIbs': 'LowIndexValue',
                                          'xNivInuPhMresIbs': 'HighIndexValue'}, inplace=True)
    index_historical_data['GregorianDate'] = pd.to_datetime(index_historical_data['GregorianDate'], format='%Y%m%d').dt.date
    index_historical_data['JalaliDate'] = index_historical_data['GregorianDate'].apply(lambda g_date: jd.date.fromgregorian(year=g_date.year, month=g_date.month, day=g_date.day))
    index_historical_data.drop(['InstrumentCode', 'GregorianDate'], inplace=True, axis=1)
    index_historical_data.set_index('JalaliDate', inplace=True, drop=True)
    index_historical_data.drop(columns=['LowIndexValue', 'HighIndexValue'], inplace=True)
    return _public_frame(index_historical_data)


def get_index_last_intraday_data(index: str, *, allow_unverified_identity: bool = False) -> pd.DataFrame:
    """Return the last available day's intraday observations for an index.

    Parameters
    ----------
    index : str
        Exact label from get_indexes_status().index identifying one valid code.
    allow_unverified_identity : bool, default False
        Existing calls raise if TSETMC omits observation identity. Set True to
        allow a single source-reported session with explicit JSON null insCode
        and lVal30 on every row. Contradictory, malformed or mixed identities
        always raise.

    Returns
    -------
    pandas.DataFrame
        JalaliDate strings, Time (HH:MM:SS), IndexValue, LowIndexValue,
        HighIndexValue and PercentageChange (percentage points), in provider
        order. Last available day need not be today; no historical date selector
        exists. A successful unverified retrieval emits one RuntimeWarning and
        records RequestedIndex, RequestedInstrumentCode, SourceURL,
        SourceReportedTradingDate (Gregorian YYYY-MM-DD) and
        IdentityStatus="Unverified" in attrs["Retrieval"]. The URL records
        request provenance. Neither identity nor the session date has been
        independently verified. pandas operations may discard these attrs.
        Matching-code results retain their existing metadata behavior.

    Raises
    ------
    KeyError
        If the index is absent from the selected catalog or history has no rows.
    ValueError
        If the name has ambiguous or invalid catalog codes, identities violate
        the selected policy, or observation data is malformed.
    TypeError
        If allow_unverified_identity is not a bool.

    Request/JSON/schema errors also propagate. See docs/tsetmc.md.
    """
    if not isinstance(allow_unverified_identity, bool):
        raise TypeError('allow_unverified_identity must be a bool.')

    code = _resolve_index_code(index)
    source = f'GetIndexB1LastDay for index {index!r} (code {code!r})'
    url = f'https://cdn.tsetmc.com/api/Index/GetIndexB1LastDay/{code}'
    records = _get_tsetmc_records(url, 'indexB1', source)
    unverified = allow_unverified_identity and bool(records) and all(
        'insCode' in row and row['insCode'] is None for row in records
    )
    financial_columns = {
        'xDrNivJIdx004': 'IndexValue', 'xPbNivJIdx004': 'LowIndexValue',
        'xPhNivJIdx004': 'HighIndexValue', 'xVarIdxJRfV': 'PercentageChange',
    }
    required_fields = {'lVal30', 'dEven', 'hEven', *financial_columns}
    for position, row in enumerate(records, start=1):
        row_source = f'{source} row {position}'
        if not unverified:
            _check_index_history_code(row, code, row_source)
        _require_index_fields(row, required_fields, row_source)
        name = row['lVal30']
        if name is not None and (unverified or not isinstance(name, str) or _index_name(name) != index):
            raise ValueError(f'TSETMC {row_source} contains an unexpected lVal30 {name!r}.')

    frame = pd.DataFrame(records).rename(columns={
        'dEven': 'GregorianDate', 'hEven': 'Time', **financial_columns,
    })
    dates = frame['GregorianDate'].astype(str)
    if not dates.str.fullmatch('[0-9]{8}').all():
        raise ValueError(f'TSETMC {source} contains an invalid trading date.')
    dates = pd.to_datetime(dates, format='%Y%m%d', errors='coerce').dt.date
    if dates.isna().any():
        raise ValueError(f'TSETMC {source} contains an invalid trading date.')
    if unverified and dates.nunique() != 1:
        raise ValueError(f'TSETMC {source} must contain a single trading session for unverified retrieval.')
    frame['JalaliDate'] = dates.map(lambda date: jd.date.fromgregorian(date=date))

    times = frame['Time'].astype(str)
    if not times.str.fullmatch('[0-9]{1,6}').all():
        raise ValueError(f'TSETMC {source} contains an invalid intraday time.')
    frame['Time'] = pd.to_datetime(times.str.zfill(6), format='%H%M%S', errors='coerce').dt.time
    if frame['Time'].isna().any():
        raise ValueError(f'TSETMC {source} contains an invalid intraday time.')

    result = frame[['JalaliDate', 'Time', *financial_columns.values()]].copy()
    try:
        result = _public_frame(result)
    except (TypeError, ValueError) as exc:
        raise ValueError(f'TSETMC {source} contains invalid financial values.') from exc
    if not np.isfinite(result[list(financial_columns.values())].to_numpy(dtype=float)).all():
        raise ValueError(f'TSETMC {source} contains non-finite financial values.')

    if unverified:
        result.attrs['Retrieval'] = {
            'RequestedIndex': index,
            'RequestedInstrumentCode': code,
            'SourceURL': url,
            'SourceReportedTradingDate': dates.iloc[0].isoformat(),
            'IdentityStatus': 'Unverified',
        }
        warnings.warn(
            f'TSETMC {source} omitted observation-level identity. Identity could not be independently '
            'verified. The caller opted in to this unverified response.',
            RuntimeWarning,
            stacklevel=2,
        )
    return result


def _constituent_frame(records):
    # Convert raw codes before pandas can coerce nullable integers to floats.
    return pd.DataFrame([
        dict(row, insCode=_instrument_code(row['insCode'])) if 'insCode' in row else row
        for row in records
    ])


def get_index_companies(index: str, thirty_days_history: bool=False) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Return index-constituent quotes and optional recent closing history.

    Parameters
    ----------
    index : str
        Exact label from get_indexes_status().index identifying one valid code.
    thirty_days_history : bool, default False
        Include the source's related-company thirty-day history when True;
        this does not construct historical constituent membership.

    Returns
    -------
    tuple of pandas.DataFrame
        (quotes, history). Quotes are indexed by Ticker and contain string
        InstrumentCode (missing if invalid or unavailable), raw source-rial
        prices, TransactionCount, TradeVolume and TradeValue.
        History has Ticker, JalaliDate strings and ClosingPrice;
        it is an empty frame when thirty_days_history=False. Provider order and
        selected coverage are retained. A constituent snapshot is not a complete
        instrument master. Unknown index raises KeyError. Ambiguous names or
        invalid catalog codes raise ValueError. Request/schema errors propagate.
        See docs/tsetmc.md.
    """
    index_instrument_code = _resolve_index_code(index)
    url = f"https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/{index_instrument_code}"
    index_companies_data = requests.get(url, timeout=15).json()
    index_companies = _constituent_frame(index_companies_data['indexCompany'])
    index_companies.rename(columns={'instrument': 'Instrument', 'priceChange': 'PriceChange', 'priceMin': 'LowPrice',
                                    'priceMax': 'HighPrice', 'priceYesterday': 'YesterdayPrice', 'priceFirst': 'OpeningPrice',
                                    'insCode': 'InstrumentCode', 'pClosing': 'ClosingPrice', 'pDrCotVal': 'LastPrice',
                                    'zTotTran': 'TransactionCount', 'qTotTran5J': 'TradeVolume', 'qTotCap': 'TradeValue'}, inplace=True)
    index_companies['Ticker'] = index_companies['Instrument'].apply(lambda instrument: convert_ar_characters(instrument['lVal18AFC']))
    index_companies['InstrumentName'] = index_companies['Instrument'].apply(lambda instrument: convert_ar_characters(instrument['lVal30']))
    index_companies.drop(['instrumentState', 'lastHEven', 'finalLastDate', 'nvt', 'mop', 'pRedTran',
                          'thirtyDayClosingHistory', 'last', 'id', 'dEven', 'hEven', 'iClose', 'yClose', 'Instrument'],
                         inplace=True, axis=1)
    index_companies = index_companies[['Ticker', 'InstrumentName', 'InstrumentCode', 'YesterdayPrice', 'OpeningPrice', 'LowPrice',
                                       'HighPrice', 'ClosingPrice', 'PriceChange', 'LastPrice', 'TransactionCount', 'TradeVolume', 'TradeValue']]
    index_companies.set_index('Ticker', inplace=True, drop=True)
    if thirty_days_history:
        tickers_instrument_code = index_companies['InstrumentCode'].dropna().reset_index().set_index('InstrumentCode')
        index_companies_past_30_days = _constituent_frame(index_companies_data['relatedCompanyThirtyDayHistory'])
        index_companies_past_30_days = index_companies_past_30_days[['insCode', 'dEven', 'pClosing']]
        index_companies_past_30_days.rename(columns={'insCode': 'InstrumentCode', 'dEven': 'GregorianDate', 'pClosing': 'ClosingPrice'}, inplace=True)
        index_companies_past_30_days['Ticker'] = \
            index_companies_past_30_days['InstrumentCode'].apply(lambda instrument_code: tickers_instrument_code.loc[instrument_code, 'Ticker'])
        index_companies_past_30_days['GregorianDate'] = pd.to_datetime(index_companies_past_30_days['GregorianDate'], format='%Y%m%d').dt.date
        index_companies_past_30_days['JalaliDate'] = index_companies_past_30_days['GregorianDate'].apply(
            lambda g_date: jd.date.fromgregorian(year=g_date.year, month=g_date.month, day=g_date.day))
        index_companies_past_30_days.drop(['InstrumentCode', 'GregorianDate'], axis=1, inplace=True)
        index_companies_past_30_days = index_companies_past_30_days[['Ticker', 'JalaliDate', 'ClosingPrice']]
    else:
        index_companies_past_30_days = pd.DataFrame()
    return _public_frame(index_companies), _public_frame(index_companies_past_30_days)


_PUBLISHER_FIELDS = {
    'FiscalYear': 'financialYear', 'Auditor': 'auditorName', 'Website': 'website',
    'Capital': 'listedCapital', 'ActivitySubject': 'activitySubject',
}


def _publisher_ticker_key(ticker):
    return convert_ar_characters(ticker).strip() if isinstance(ticker, str) else ''


def _add_ticker_publisher_details(tickers):
    keys = tickers['Ticker'].map(_publisher_ticker_key)
    rows = [(None,) * len(_PUBLISHER_FIELDS)] * len(tickers)
    for key, positions in keys.groupby(keys, sort=False).indices.items():
        codes = tickers['InstrumentCode'].iloc[positions].unique()
        if len(codes) > 1:
            candidates = ', '.join(sorted(map(str, codes)))
            print(f'Ambiguous TSETMC ticker {key!r}. Candidate instrument codes: {candidates}. '
                  'Codal publisher metadata was skipped.')
            continue
        if not key or pd.isna(codes[0]):
            print(f'There is no info related to {key}. A ticker and instrument code are required.')
            continue

        # Keep the provider's letter forms in the lookup URL. Unlike displaySymbol,
        # the Codal symbol can differ from the constituent ticker.
        ticker = tickers['Ticker'].iloc[positions[0]].strip()
        try:
            url = f'https://cdn.tsetmc.com/api/Codal/GetCodalPublisherBySymbol/{ticker}'
            response = requests.get(url, timeout=15)
            response.raise_for_status()
            publisher = response.json()['codalPublisher']
            display_symbol = publisher.get('displaySymbol') if isinstance(publisher, dict) else None
            if display_symbol is not None and _publisher_ticker_key(display_symbol) != key:
                print(f'There is no info related to {ticker}. Publisher displaySymbol {display_symbol!r} '
                      f'contradicts the ticker for instrument {codes[0]}.')
                continue

            fiscal_year, auditor, website, capital, activity = (publisher[field] for field in _PUBLISHER_FIELDS.values())
            if any(value is not None and not isinstance(value, str) for value in (fiscal_year, auditor, website, activity)):
                raise ValueError('Invalid publisher text field')
            if isinstance(capital, bool) or (capital is not None and not isinstance(capital, (str, int, float))):
                raise ValueError('Invalid publisher listedCapital')
            capital = number_series(pd.Series([capital], dtype=object)).iat[0]
            if np.isinf(capital):
                raise ValueError('Nonfinite publisher listedCapital')
        except (requests.RequestException, KeyError, TypeError, ValueError):
            print(f'There is no info related to {ticker}.')
            continue

        for position in positions:
            rows[position] = (fiscal_year, auditor, website, capital, activity)

    metadata = pd.DataFrame(rows, columns=list(_PUBLISHER_FIELDS), index=tickers.index, dtype=object)
    capital = pd.to_numeric(metadata['Capital'])
    # Keep the usual numeric dtype unless float promotion would round an integer.
    if all(int(raw) == converted for raw, converted in zip(metadata['Capital'], capital.tolist())
           if isinstance(raw, (int, np.integer))):
        metadata['Capital'] = capital
    # Assign same-index Series so pandas preserves the metadata dtypes.
    tickers[metadata.columns] = metadata
    return tickers.set_index('Ticker')


def get_tickers(tse: bool = True, ifb: bool = True, details: bool = False) -> pd.DataFrame:
    """Discover TSE/IFB tickers from the selected index-constituent sources.

    Parameters
    ----------
    tse, ifb : bool, default True
        Select either or both exchanges; get_tickers() selects both.
        Use ifb=False for TSE only or tse=False for IFB only. Both False
        prints a diagnostic and returns an empty DataFrame without HTTP.
    details : bool, default False
        Request supplementary Codal publisher metadata once per eligible ticker.
        True moves Ticker into the index and adds FiscalYear, Auditor, Website,
        Capital (the source listed capital) and ActivitySubject. Tickers that
        match multiple instrument codes after letter and whitespace normalization
        within the selected markets are skipped with a diagnostic listing the
        candidate codes. Failed, malformed or contradictory responses also print
        a diagnostic. In all these cases discovery rows are kept with missing
        supplementary fields. Explicit source nulls remain missing individually.
        Publisher lookup uses the ticker, so a single candidate in the selected
        constituents does not independently establish issuer identity.

    Returns
    -------
    pandas.DataFrame
        InstrumentCode (exact string or missing), Ticker, InstrumentName and
        Market (TSE/IFB), plus optional details. Copy Ticker into ticker-based
        APIs, or pass InstrumentCode as ticker_instrument_code to
        get_ticker_historical_data.
        Source order and source row indexes are retained without details.
        This universe consists of selected TSE/IFB index constituents, not an
        exhaustive master of historical, expired, derivative or other instruments.
        Initial request/JSON/schema failures propagate. See docs/tsetmc.md.
    """
    if not tse and not ifb:
        print("At least one of ifb and tse must be True")
        return pd.DataFrame()
    tickers = pd.DataFrame(columns=['InstrumentCode', 'Ticker', 'InstrumentName', 'Market'])
    if tse:
        url = "https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/32097828799138957"
        tse_tickers = _constituent_frame(requests.get(url, timeout=15).json()['indexCompany'])
        tse_tickers.rename(columns={'insCode': 'InstrumentCode'}, inplace=True)
        tse_tickers['Ticker'] = tse_tickers['instrument'].apply(lambda instrument: instrument['lVal18AFC'])
        tse_tickers['InstrumentName'] = tse_tickers['instrument'].apply(lambda instrument: instrument['lVal30'])
        tse_tickers = tse_tickers[['InstrumentCode', 'Ticker', 'InstrumentName']]
        tse_tickers['Market'] = 'TSE'
        tickers = pd.concat([tickers, tse_tickers], axis=0)
    if ifb:
        url = "https://cdn.tsetmc.com/api/ClosingPrice/GetIndexCompany/43685683301327984"
        ifb_tickers = _constituent_frame(requests.get(url, timeout=15).json()['indexCompany'])
        ifb_tickers.rename(columns={'insCode': 'InstrumentCode'}, inplace=True)
        ifb_tickers['Ticker'] = ifb_tickers['instrument'].apply(lambda instrument: instrument['lVal18AFC'])
        ifb_tickers['InstrumentName'] = ifb_tickers['instrument'].apply(lambda instrument: instrument['lVal30'])
        ifb_tickers = ifb_tickers[['InstrumentCode', 'Ticker', 'InstrumentName']]
        ifb_tickers['Market'] = 'IFB'
        tickers = pd.concat([tickers, ifb_tickers], axis=0)

    tickers = _public_frame(tickers)
    return _add_ticker_publisher_details(tickers) if details else tickers


_EQUITY_INDEX_CODES = {'TSE': '32097828799138957', 'IFB': '43685683301327984'}
_ARCHIVE_EQUITY_MARKETS = {
    'IRO1': ('TSE', None),
    'IRO3': ('IFB', None),
    'IRO5': ('IFB', 'SME Market'),
    'IRO7': ('IFB', 'Base Market'),
}
_HISTORICAL_TICKER_COLUMNS = [
    'InstrumentCode', 'InstrumentID', 'Ticker', 'InstrumentName', 'Market',
    'MarketBoard', 'FirstTradeJalaliDate', 'LastTradeJalaliDate',
]


def _historical_equity_records(url, member, source):
    try:
        return _get_tsetmc_records(url, member, source)
    except requests.HTTPError as exc:
        if exc.response is None or exc.response.status_code not in (502, 503, 504):
            raise
        time.sleep(0.5)
        return _get_tsetmc_records(url, member, source)


def _equity_index_sessions(market):
    code = _EQUITY_INDEX_CODES[market]
    source = f'{market} index calendar'
    url = f'https://cdn.tsetmc.com/api/Index/GetIndexB2History/{code}'
    records = _historical_equity_records(url, 'indexB2', source)
    if not records:
        raise ValueError(f'TSETMC {source} has no observations.')
    dates = set()
    for row in records:
        _check_index_history_code(row, code, source)
        try:
            raw_date = str(row.get('dEven'))
            if not re.fullmatch(r'[0-9]{8}', raw_date):
                raise ValueError
            dates.add(datetime.strptime(raw_date, '%Y%m%d').date())
        except ValueError as exc:
            raise ValueError(f'TSETMC {source} has an invalid dEven.') from exc
    return dates


def _historical_equity_day(day):
    date_key = day.strftime('%Y%m%d')
    source = f'equity archive for {date_key}'
    url = f'https://cdn.tsetmc.com/api/ClosingPrice/GetInstrmentsHistoryInDay/{date_key}'
    records = _historical_equity_records(url, 'closingPriceDailyHistoryWithInstDetails', source)
    observed_codes = set()
    equities = []
    for row in records:
        code = _instrument_code(row.get('insCode'))
        if code is None:
            raise ValueError(f'TSETMC {source} contains an invalid insCode.')
        if code in observed_codes:
            raise ValueError(f'TSETMC {source} contains a duplicate insCode {code!r}.')
        observed_codes.add(code)
        if str(row.get('dEven')) not in ('0', date_key):
            raise ValueError(f'TSETMC {source} contains an invalid or mismatched dEven.')
        instrument_id = row.get('instrumentID')
        if not isinstance(instrument_id, str) or not re.fullmatch(r'[A-Z0-9]{12}', instrument_id):
            raise ValueError(f'TSETMC {source} contains an invalid instrumentID.')
        count = row.get('zTotTran')
        if type(count) not in (int, float) or count < 0 or count % 1:
            raise ValueError(f'TSETMC {source} contains an invalid zTotTran.')
        market = _ARCHIVE_EQUITY_MARKETS.get(instrument_id[:4])
        if not (count and market and instrument_id.endswith('0001')):
            continue
        ticker, name = row.get('lVal18AFC'), row.get('lVal30')
        if any(value is not None and not isinstance(value, str) for value in (ticker, name)):
            raise ValueError(f'TSETMC {source} contains invalid instrument labels.')
        equities.append((code, instrument_id, ticker, name, *market))
    return equities


def get_historical_tickers(start_date: str, end_date: str, *, tse: bool = True,
                           ifb: bool = True) -> pd.DataFrame:
    """Discover ordinary equities with trades in the TSETMC daily archive.

    start_date and end_date are inclusive Jalali strings in YYYY-MM-DD or
    YYYY/MM/DD format. tse selects Tehran Stock Exchange and ifb selects Iran
    Fara Bourse, including the verified Base Market and SME identifier groups.
    At least one exchange is required.

    Returns a DataFrame of strings with InstrumentCode, InstrumentID, Ticker,
    InstrumentName, Market, MarketBoard, FirstTradeJalaliDate and
    LastTradeJalaliDate. The dates bound observations of each distinct
    archived identity and label combination within the interval. MarketBoard
    is missing where the archive identifier does not establish a board.
    InstrumentID is TSETMC's archive field. The archive has no separate cIsin
    field or full listing history. Labels are as supplied by the archive.

    Invalid input, malformed data or no eligible observations on a selected
    exchange's index session raise ValueError. Request errors propagate.
    See docs/tsetmc.md for coverage and completeness limits.
    """
    markets = [market for market, selected in (('TSE', tse), ('IFB', ifb)) if selected]
    if not markets:
        raise ValueError('At least one of tse and ifb must be True.')
    if start_date is None or end_date is None:
        raise ValueError('start_date and end_date must be valid Jalali dates.')
    start, end = (
        jd.date(*map(int, _client_type_date_bound(value, name).split('-'))).togregorian()
        for value, name in ((start_date, 'start_date'), (end_date, 'end_date'))
    )
    if start > end:
        raise ValueError('start_date must be on or before end_date.')
    days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]
    observations = {}
    with ThreadPoolExecutor(max_workers=6) as executor:
        sessions = dict(zip(markets, executor.map(_equity_index_sessions, markets)))
        for day, equities in zip(days, executor.map(_historical_equity_day, days)):
            observed_markets = {row[4] for row in equities}
            for market, market_sessions in sessions.items():
                if day in market_sessions and market not in observed_markets:
                    raise ValueError(
                        f'TSETMC equity archive for {day:%Y%m%d} is missing trades for a {market} index session.'
                    )
            jalali = jd.date.fromgregorian(date=day).isoformat()
            for equity in equities:
                if equity[4] in sessions:
                    observations.setdefault(equity, [jalali, jalali])[1] = jalali

    frame = pd.DataFrame([(*identity, *dates) for identity, dates in observations.items()],
                         columns=_HISTORICAL_TICKER_COLUMNS, dtype='string')
    return frame.sort_values(['FirstTradeJalaliDate', 'InstrumentCode'], ignore_index=True)
