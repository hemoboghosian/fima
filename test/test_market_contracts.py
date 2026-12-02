"""Deterministic contracts for older market adapters and cross-module types."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest
from requests import Response

import fima.IME as ime
import fima.IFB as ifb
import fima.TSEInstitutions as institutions


def physical_record():
    # Named fields from the current official physical report, deliberately reordered.
    return dict(reversed(list(dict(GoodsName="Product", Symbol="001", ProducerName="Producer",
        ContractType="Cash", MinPrice="۱٬۰۰۰", Price=1200, MaxPrice=1300, arze=80,
        ArzeBasePrice=900, arzeMinPrice=900, taghaza=90, taghazaMaxPrice=1300,
        Quantity=75, TotalPrice=90000, date="1405/07/20", DeliveryDate="1405/07/22",
        Warehouse="Warehouse", ArzehKonandeh="Supplier", SettlementDate=None,
        cBrokerSpcName="Broker", ModeDescription="Wholesale", MethodDescription="Normal",
        Currency="IRR", Unit="ton", Talar="Hall", PacketName="Bag", Tasvieh="Cash").items())))


def test_physical_keys_volume_value_prices_and_dates():
    result = ime._clean_ime_physical_records([physical_record()])
    assert result.iloc[0].TradeVolume == 75
    assert result.iloc[0].TradeValue == 90000
    assert result.iloc[0].ClosingPrice == 1200
    assert result.iloc[0].LowPrice == 1000
    assert result.iloc[0].HighPrice == 1300
    assert result.iloc[0].JalaliDate == "1405-07-20"
    assert result.iloc[0].DeliveryJalaliDate == "1405-07-22"
    assert pd.isna(result.iloc[0].SettlementJalaliDate)
    assert result.iloc[0].Unit == "ton"
    assert result.iloc[0].Symbol == "001"
    assert result.iloc[0].BrokerName == "Broker"


def ime_response(body):
    response = Response()
    response.status_code = 200
    response._content = (body if isinstance(body, str) else json.dumps(body)).encode()
    return response


@pytest.fixture
def physical_post(monkeypatch):
    post = Mock()
    monkeypatch.setattr(ime, "_get_thread_ime_session", lambda **kwargs: SimpleNamespace(post=post))
    monkeypatch.setattr(ime.time, "sleep", lambda _: None)
    return post


def physical_credit_record():
    # Public fields of IME offer 1374235, report row 694908. The official offer
    # notice gives 1405/10/10 as the payment due date for this exact offer.
    return dict(GoodsName="سیم و مفتول مسی", Symbol="ZNKM-CR018OO-00",
                ProducerName="ژرف نگار کاوش مهر", ContractType="نسیه",
                MinPrice=32634019.0, Price=32634019.0, MaxPrice=32634019.0,
                arze=50.0, ArzeBasePrice=32634019.0, arzeMinPrice=0,
                taghaza=10.0, taghazaMaxPrice=32634019.0,
                Quantity=10.0, TotalPrice=326340190.0,
                date="1405/09/10", DeliveryDate="1405/09/15", SettlementDate="2026/12/31",
                Warehouse="انبار کارخانه", ArzehKonandeh="ژرف نگار کاوش مهر",
                cBrokerSpcName="فارابی", ModeDescription="عمده", MethodDescription="عادی",
                Currency="ریال", Unit="تن", Talar="تالار صنعتی و معدنی",
                PacketName="سایر", Tasvieh="نقدی / اعتباری")


@pytest.mark.parametrize("strict", [True, False])
def test_physical_settlement_exact_capture_preserves_rows_and_producers(physical_post, strict):
    row = physical_credit_record()
    matching = row | {"ContractType": "نسیه (مچینگ)", "arze": 0.0, "taghaza": 40.0,
                      "Quantity": 40.0, "TotalPrice": 1305360760.0}
    ordinary = physical_record() | {"date": row["date"], "SettlementDate": "1405/10/09"}
    missing = row | {"SettlementDate": None}
    physical_post.return_value = ime_response({"d": json.dumps([row, matching, row, ordinary, missing])})

    frame = ime.get_all_ime_physical_trades("1405-09-10", "1405-09-10", _strict=strict)

    assert physical_post.call_count == 1
    assert frame.index.tolist() == [0, 1, 2, 3, 4]
    assert frame["JalaliDate"].tolist() == ["1405-09-10"] * 5
    assert frame["DeliveryJalaliDate"].tolist() == ["1405-09-15"] * 3 + ["1405-07-22", "1405-09-15"]
    assert frame["SettlementJalaliDate"].iloc[:4].tolist() == ["1405-10-10"] * 3 + ["1405-10-09"]
    assert pd.isna(frame["SettlementJalaliDate"].iloc[4])
    comparison = {"ProducerName": "ProducerName", "GoodsName": "GoodsName", "Currency": "Currency",
                  "Unit": "Unit", "TradeVolume": "Quantity", "TradeValue": "TotalPrice",
                  "ClosingPrice": "Price", "HighPrice": "MaxPrice"}
    for column, source in comparison.items():
        assert frame[column].tolist() == [record[source] for record in [row, matching, row, ordinary, missing]]
    assert frame["LowPrice"].tolist() == [32634019, 32634019, 32634019, 1000, 32634019]

    producers = ime.get_all_physical_producer_products(all_ime_physical_trades=frame)
    assert producers.set_index("ProducerName").loc[row["ProducerName"], "Products"] == [row["GoodsName"]]
    history = ime.get_producer_physical_trades(row["ProducerName"], "1405-09-10", "1405-09-10",
                                              all_ime_physical_trades=frame)
    pd.testing.assert_frame_equal(history, frame.iloc[[0, 1, 2, 4]].reset_index(drop=True))


@pytest.mark.parametrize(("trade_date", "settlement", "expected"), [
    ("1405-09-10", "2026/12/30", "1405-10-09"),  # This is also a valid Jalali date in a different era.
    ("1402-12-01", "2024/02/29", "1402-12-10"),
    ("1403-12-01", "2025/03/20", "1403-12-30"),
    ("1403-12-01", "2025/03/21", "1404-01-01"),
])
def test_physical_settlement_credit_calendar_boundaries(physical_post, trade_date, settlement, expected):
    row = physical_credit_record() | {"date": trade_date, "SettlementDate": settlement}
    physical_post.return_value = ime_response({"d": [row]})

    frame = ime.get_all_ime_physical_trades(trade_date, trade_date)

    assert frame["SettlementJalaliDate"].tolist() == [expected]


@pytest.mark.parametrize(("contract_type", "settlement"), [
    ("نسیه", "2026/02/29"),
    ("نسیه", "2026/12/31 extra"),
    ("نسیه", "1405/10/10"),  # As Gregorian this predates the trade, with no evidence of a Jalali credit format.
    ("نقدی", "2026/12/31"),  # Gregorian handling is confined to the verified credit contract types.
    ("نقدی", "1405/12/31"),
    ("نقدی", "1405/10/10 extra"),
])
def test_physical_settlement_invalid_source_date_rejects_window(physical_post, contract_type, settlement):
    row = physical_credit_record() | {"ContractType": contract_type, "SettlementDate": settlement}
    physical_post.return_value = ime_response({"d": [row]})

    with pytest.raises(RuntimeError, match=r"failed after rescue[\s\S]*invalid physical settlement date") as error:
        ime.get_all_ime_physical_trades("1405-09-10", "1405-09-10")

    assert repr(settlement) in str(error.value)
    assert physical_post.call_count == 2


def test_physical_settlement_invalid_window_can_be_rescued(physical_post):
    row = physical_credit_record()
    invalid = row | {"SettlementDate": "invalid"}
    physical_post.side_effect = [ime_response({"d": [invalid]}), ime_response({"d": [row]}),
                                 ime_response({"d": []})]

    frame = ime.get_all_ime_physical_trades("1405-09-10", "1405-09-11", _rescue_chunk_size=0)

    assert frame["SettlementJalaliDate"].tolist() == ["1405-10-10"]
    assert frame["TradeValue"].tolist() == [326340190]
    assert [(call.kwargs["json"]["GregorianFromDate"], call.kwargs["json"]["GregorianToDate"])
            for call in physical_post.call_args_list] == [
                ("1405/09/10", "1405/09/11"), ("1405/09/10", "1405/09/10"), ("1405/09/11", "1405/09/11")]


def test_physical_settlement_nonstrict_discloses_unresolved_window(physical_post):
    valid = physical_credit_record()
    invalid = valid | {"date": "1405/09/11", "SettlementDate": "invalid"}
    failed = ime_response({"d": [invalid]})
    physical_post.side_effect = [ime_response({"d": [valid]}), failed, failed]

    with pytest.warns(RuntimeWarning, match=r"Partial history[\s\S]*invalid physical settlement date"):
        frame = ime.get_all_ime_physical_trades("1405-09-10", "1405-09-11", _chunk_size=0,
                                               _max_workers=1, _strict=False)

    assert frame["SettlementJalaliDate"].tolist() == ["1405-10-10"]
    assert frame["TradeValue"].tolist() == [326340190]
    assert physical_post.call_count == 3


@pytest.mark.parametrize("result", ["[]", []])
def test_physical_valid_empty_window(physical_post, result):
    physical_post.side_effect = [ime_response({"d": result})]

    frame = ime.get_all_ime_physical_trades("1405/07/20", "1405/07/20")

    assert frame.shape == (0, 0)
    assert physical_post.call_count == 1


@pytest.mark.parametrize("body, reason", [
    ({"error": "schema changed"}, "missing.*d"),
    ([], "JSON object"),
    ("{", "JSON"),
    ({"d": "["}, "JSON"),
    ({"d": "{}"}, "list"),
    ({"d": [None]}, "record"),
    ({"d": [{}]}, "missing fields"),
    ({"d": [physical_record(), {"GoodsName": "Partial"}]}, "missing fields"),
])
def test_physical_malformed_window_still_fails_after_rescue(physical_post, body, reason):
    physical_post.side_effect = [ime_response(body), ime_response(body)]

    with pytest.raises(RuntimeError, match=rf"(?s)after rescue.*1405/07/20.*{reason}"):
        ime.get_all_ime_physical_trades("1405-07-20", "1405-07-20")

    assert physical_post.call_count == 2


def test_physical_malformed_window_is_rescued_in_smaller_intervals(physical_post):
    physical_post.side_effect = [
        ime_response({"error": "schema changed"}),
        ime_response({"d": json.dumps([physical_record()])}),
        ime_response({"d": "[]"}),
    ]

    frame = ime.get_all_ime_physical_trades("1405-07-20", "1405-07-21", _rescue_chunk_size=0)

    windows = [(call.kwargs["json"]["GregorianFromDate"], call.kwargs["json"]["GregorianToDate"])
               for call in physical_post.call_args_list]
    assert windows == [("1405/07/20", "1405/07/21"), ("1405/07/20", "1405/07/20"),
                       ("1405/07/21", "1405/07/21")]
    pd.testing.assert_frame_equal(frame, ime._clean_ime_physical_records([physical_record()]))


@pytest.mark.parametrize("strict", [True, False])
def test_physical_mixed_windows_disclose_unresolved_failures(physical_post, strict):
    failed = ime_response({"error": "schema changed"})
    physical_post.side_effect = [ime_response({"d": [physical_record()]}), failed, failed]
    message = r"(?s)after rescue.*1405/07/21.*missing.*d"

    if strict:
        with pytest.raises(RuntimeError, match=message):
            ime.get_all_ime_physical_trades("1405-07-20", "1405-07-21", _chunk_size=0, _max_workers=1)
    else:
        with pytest.warns(RuntimeWarning, match=message):
            frame = ime.get_all_ime_physical_trades("1405-07-20", "1405-07-21",
                                                    _chunk_size=0, _max_workers=1, _strict=False)
        pd.testing.assert_frame_equal(frame, ime._clean_ime_physical_records([physical_record()]))

    assert physical_post.call_count == 3


def test_physical_nonstrict_raises_when_no_window_succeeds(physical_post):
    failed = ime_response({"error": "schema changed"})
    physical_post.side_effect = [failed, failed]

    with pytest.raises(RuntimeError, match=r"(?s)after rescue.*missing.*d"):
        ime.get_all_ime_physical_trades("1405-07-20", "1405-07-20", _strict=False)


def test_physical_nonstrict_discloses_partial_coverage_with_no_trades(physical_post):
    failed = ime_response({"error": "schema changed"})
    physical_post.side_effect = [failed, ime_response({"d": "[]"}), failed]

    with pytest.warns(RuntimeWarning, match=r"(?s)Partial history.*1405/07/21"):
        frame = ime.get_all_ime_physical_trades("1405-07-20", "1405-07-21",
                                                _rescue_chunk_size=0, _strict=False)

    assert frame.shape == (0, 0)
    assert physical_post.call_count == 3


@pytest.mark.parametrize("strict", [True, False])
def test_physical_previous_day_turnover_fails_after_rescue(physical_post, strict):
    # RB-01: 75 units and 90,000 of value from the 20th in a request for the 21st.
    physical_post.return_value = ime_response({"d": [physical_record()]})

    with pytest.raises(RuntimeError, match=r"(?s)after rescue.*1405/07/21.*trading date"):
        ime.get_all_ime_physical_trades("1405-07-21", "1405-07-21", _max_workers=1, _strict=strict)
    assert physical_post.call_count == 2


@pytest.mark.parametrize("date_fields", [
    {}, {"date": None}, {"date": "unknown"}, {"date": "1405/07/31"},
    {"date": "1405/07/20junk"}, {"date": "1405/07/21"},
])
def test_physical_invalid_trading_date_rejects_window(physical_post, date_fields):
    row = physical_record()
    del row["date"]
    physical_post.return_value = ime_response({"d": [row | date_fields]})

    with pytest.raises(RuntimeError, match=r"(?s)after rescue.*1405/07/20.*date"):
        ime.get_all_ime_physical_trades("1405-07-20", "1405-07-20")
    assert physical_post.call_count == 2


def test_physical_window_preserves_boundaries_same_day_trades_and_other_dates(physical_post):
    first = physical_record() | {"SettlementDate": "1405/07/25"}
    last = first | {"date": "۱۴۰۵-۰۷-۲۱", "Quantity": 3, "TotalPrice": 4500}
    physical_post.return_value = ime_response({"d": [first, first, last]})

    frame = ime.get_all_ime_physical_trades("1405/07/20", "1405-07-21")

    assert frame[["JalaliDate", "TradeVolume", "TradeValue"]].values.tolist() == [
        ["1405-07-20", 75, 90000], ["1405-07-20", 75, 90000], ["1405-07-21", 3, 4500]]
    assert frame.DeliveryJalaliDate.tolist() == ["1405-07-22"] * 3
    assert frame.SettlementJalaliDate.tolist() == ["1405-07-25"] * 3
    assert physical_post.call_count == 1


def test_physical_rescue_replaces_mixed_window_without_duplicating_turnover(physical_post, monkeypatch):
    # Consume the concurrent futures in reverse chunk order, independent of thread timing.
    monkeypatch.setattr(ime, "as_completed", lambda futures: reversed(list(futures)))
    windows = []

    def post(url, *, json, **kwargs):
        bounds = json["GregorianFromDate"], json["GregorianToDate"]
        windows.append(bounds)
        first = physical_record()
        second = first | {"date": "14050721", "Quantity": 5, "TotalPrice": 6000}
        third = first | {"date": "1405/07/22", "Quantity": 2, "TotalPrice": 2400}
        replies = {
            ("1405/07/20", "1405/07/21"): [first, third],  # Third belongs to the next chunk.
            ("1405/07/22", "1405/07/22"): [third],
            ("1405/07/20", "1405/07/20"): [first],
            ("1405/07/21", "1405/07/21"): [second],
        }
        return ime_response({"d": replies[bounds]})

    physical_post.side_effect = post
    frame = ime.get_all_ime_physical_trades("1405-07-20", "1405-07-22", _chunk_size=1,
                                            _max_workers=2, _rescue_chunk_size=0)

    assert sorted(windows) == [("1405/07/20", "1405/07/20"), ("1405/07/20", "1405/07/21"),
                               ("1405/07/21", "1405/07/21"), ("1405/07/22", "1405/07/22")]
    assert frame[["JalaliDate", "TradeVolume", "TradeValue"]].values.tolist() == [
        ["1405-07-20", 75, 90000], ["1405-07-21", 5, 6000], ["1405-07-22", 2, 2400]]


@pytest.mark.parametrize("strict", [True, False])
def test_physical_rescue_checks_its_own_subwindow(physical_post, strict):
    first = physical_record()
    physical_post.side_effect = [
        ime_response({"d": [first | {"date": "1405/07/19"}]}),
        ime_response({"d": [first]}),
        ime_response({"d": [first]}),  # In the original interval, outside this rescue day.
    ]
    message = r"(?s)after rescue.*1405/07/21.*trading date"
    args = dict(start_date="1405-07-20", end_date="1405-07-21", _rescue_chunk_size=0, _strict=strict)
    if strict:
        with pytest.raises(RuntimeError, match=message):
            ime.get_all_ime_physical_trades(**args)
    else:
        with pytest.warns(RuntimeWarning, match=r"(?s)Partial history.*after rescue.*1405/07/21.*trading date"):
            frame = ime.get_all_ime_physical_trades(**args)
        assert frame[["JalaliDate", "TradeVolume", "TradeValue"]].values.tolist() == [["1405-07-20", 75, 90000]]
    assert physical_post.call_count == 3


def test_ime_option_timestamp_and_numeric_ids(monkeypatch):
    row = dict(id="00012", DT="1405/07/20", DT_en="2026-10-12", DeliveryDate="1405/08/01",
               CreateDateTime="2026-10-12T09:30:45", TradesVolume="۱٬۲۳۴", TradesValue="12,340",
               MaxPrice="12", MinPrice=0, LastPrice=10, FirstPrice=9, IsActive=True,
               ContractID=1002531, ContractCode="NQOR06P3000", ContractDescription="Option",
               OpenInterest=4, ChangeOpenInterest=-1, ActiveCustomers=2, ActiveBrokers=2,
               C_Buy=1, C_Sell=1, Vol_Hoghooghi_Buy=0, Val_Hoghooghi_Buy=0,
               Vol_Hoghooghi_Sell=0, Val_Hoghooghi_Sell=0, Vol_Haghighi_Buy=1234,
               Val_Haghighi_Buy=12340, Vol_Haghighi_Sell=1234, Val_Haghighi_Sell=12340,
               LastSettlementPrice=9, TodaySettlementPrice=10, SettlementPricePercent=11.1)
    monkeypatch.setattr(ime.requests, "get", lambda *a, **k: SimpleNamespace(
        json=lambda: {"total": 1, "rows": [row]}, raise_for_status=lambda: None))
    result = ime.get_all_ime_option_trades(start_date="1405-07-20", end_date="1405-07-20")
    assert result.iloc[0].CreateDateTime == pd.Timestamp("2026-10-12T09:30:45")
    assert str(result.CreateDateTime.dtype) == "datetime64[ns]"
    assert str(result.GregorianDate.dtype) == "datetime64[ns]"
    assert result.iloc[0].ID == "00012"
    assert result.iloc[0].TradeVolume == 1234
    assert result.iloc[0].TradeValue == 12340
    assert result.iloc[0].LowPrice == 0


@pytest.mark.parametrize("function", [ifb.get_ifb_equally_weighted_total_index_historical_data,
    ifb.get_ifb_equally_weighted_price_index_historical_data, ifb.get_ifb_price_index_historical_data,
    ifb.get_ifb_total_index_historical_data, ifb.get_ifb_total_sukuk_index_historical_data])
def test_ifb_indexes_share_date_and_level_contract(monkeypatch, function):
    values = [[pd.Timestamp("2026-10-17").timestamp() * 1000, "1,234"]]
    payload = [values] if function is ifb.get_ifb_total_sukuk_index_historical_data else values
    monkeypatch.setattr(ifb.requests, "post", lambda *a, **k: SimpleNamespace(status_code=200, json=lambda: {"d": payload}))
    result = function()
    assert result.iloc[0].IndexValue == 1234
    assert result.iloc[0].JalaliDate == "1405-07-25"
    assert str(result.GregorianDate.dtype) == "datetime64[ns]"


def test_ifb_risk_free_scalar_retains_decimal_units(monkeypatch):
    monkeypatch.setattr(ifb, "get_all_bonds_without_coupons", lambda **k: pd.DataFrame({
        "Ticker": ["اخزا1", "اخزا2", "Other"], "LastTradeJalaliDate": ["1405-07-24", "1405-07-25", "1405-07-25"],
        "YTM": [25, 30, 90]}))
    assert ifb.get_risk_free_rate() == .30


def test_institution_ids_are_text_and_names_are_specific(monkeypatch):
    row = dict(InstituteTypeId=1, InstituteKindId=2, StateId=3, Id=4, InquiryStatus=0,
               Name="Institution", NationalId="001234", SEORegisterNo=123.0,
               CEOMobileNo="09120000000", InstituteKind="Kind")
    monkeypatch.setattr(institutions.requests.Session, "request", lambda *a, **k: SimpleNamespace(
        json=lambda: {"data": [row]}, raise_for_status=lambda: None))
    result = institutions.get_all_institutions()
    assert result.iloc[0].InstitutionName == "Institution"
    assert result.iloc[0].NationalID == "001234"
    assert result.iloc[0].SEORegisterNo == "123"
    assert result.iloc[0].CEOMobileNo == "09120000000"


def test_ime_cd_count_volume_value_and_closing_last_are_distinct(monkeypatch):
    row = dict(id=12, Namad="0001", LVal18AFC="Ticker", DT="1405/07/20", DT_En="2026-10-12",
               NamadDescription="Instrument", PClosing=100, PDrCotVal=110, ZTotTran=7,
               QTotTran5J="۱٬۲۳۴", QTotCap="123,400", PriceMin=90, PriceMax=120,
               PriceYesterday=98, LastTradeChangePrice=12, LastTradeChangePricePercent=2.5,
               LastPriceChangePrice=2, LastPriceChangePricePercent=1.2)
    monkeypatch.setattr(ime.requests, "get", lambda *a, **k: SimpleNamespace(
        json=lambda: {"total": 1, "rows": [row]}, raise_for_status=lambda: None))
    result = ime.get_all_ime_cd_trades(start_date="1405-07-20", end_date="1405-07-20")
    assert result.iloc[0][["ClosingPrice", "LastPrice", "TransactionCount", "TradeVolume", "TradeValue"]].tolist() == [100, 110, 7, 1234, 123400]
    assert result.iloc[0].Code == "0001"
    assert result.iloc[0].LastPricePercentageChange == 2.5
    assert result.iloc[0].ClosingPricePercentageChange == 1.2


def test_producer_filters_consume_canonical_jalali_strings():
    data = pd.DataFrame({"ProducerName": ["A", "A", "B"], "GoodsName": ["X", "Y", "Z"],
                         "JalaliDate": ["1405-07-20", "1405-07-21", "1405-07-20"]})
    result = ime.get_producer_physical_trades("A", start_date="1405-07-21", all_ime_physical_trades=data)
    assert result.GoodsName.tolist() == ["Y"]
    products = ime.get_all_physical_producer_products(all_ime_physical_trades=data)
    assert products.columns.tolist() == ["ProducerName", "Products"]
    assert products.iloc[0].Products == ["X", "Y"]


@pytest.mark.parametrize("coupons", [False, True])
def test_ifb_bond_public_yields_are_percent_points(monkeypatch, coupons):
    table_id = "ContentPlaceHolder1_grdytm" if coupons else "ContentPlaceHolder1_grdytmforkhazaneh"
    table_class = "mGrid" if coupons else "KhazanehGrid"
    headers = ["Index", "Ticker", "Price", "LastDate", "Maturity", "YTM"] + ([] if coupons else ["SimpleReturn"])
    values = ["1", "اخزا1", "1,234", "1405/07/25", "1406/07/25", "۳۰٫۵٪"] + ([] if coupons else ["2/5%"])
    html = f'<table id="{table_id}" class="{table_class}"><tr>' + ''.join(f'<th>{x}</th>' for x in headers) + '</tr><tr>' + ''.join(f'<td>{x}</td>' for x in values) + '</tr></table>'
    monkeypatch.setattr(ifb.requests.Session, "get", lambda *a, **k: SimpleNamespace(status_code=200, content=html.encode()))
    result = (ifb.get_all_bonds_with_coupons if coupons else ifb.get_all_bonds_without_coupons)()
    assert result.iloc[0].YTM == 30.5
    assert result.iloc[0].LastPrice == 1234
    assert result.iloc[0].LastTradeJalaliDate == "1405-07-25"
    assert result.iloc[0].MaturityJalaliDate == "1406-07-25"
    if not coupons:
        assert result.iloc[0].SimpleReturn == 2.5


def test_missing_boolean_flags_are_not_truthy_strings():
    from fima._data import boolean_series
    result = boolean_series(pd.Series([True, "true", "false", 0, 1, None]))
    assert result.iloc[:5].tolist() == [True, True, False, False, True]
    assert pd.isna(result.iloc[5])
    assert not boolean_series(pd.Series([0, None])).iloc[0]
    from fima._data import identifier_series
    assert identifier_series(pd.Series(["001.0"])).iloc[0] == "001.0"
    with pytest.raises(ValueError):
        boolean_series(pd.Series(["not-a-flag"]))


def cdc_page(total=0, rows=(), has_next=False):
    return {"Success": True, "TotalCount": total, "Data": list(rows), "HasNextPage": has_next}


def cdc_row(day):
    return dict(ROW=day, ContractID=12, ContractCode="CD1GOB0001", PersianDate=f"1405/07/{day}",
                DT=f"2026-10-{day - 8:02d}", DeliveryDate="2026-10-22", TradesVolume=75,
                TradesValue=90000, ClosePrice=1200)


@pytest.fixture
def cdc_post(monkeypatch):
    post = Mock()
    monkeypatch.setattr(ime.requests, "post", post)
    monkeypatch.setattr(ime.time, "sleep", lambda _: None)
    return post


def test_valid_empty_gold_history_is_an_empty_typed_table(cdc_post):
    cdc_post.side_effect = [ime_response(cdc_page())]
    result = ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert result.empty
    assert result.columns.tolist() == ["GregorianDate", "JalaliDate", "TradeVolume", "TradeValue",
                                       "DeliveryGregorianDate", "DeliveryJalaliDate"]
    assert str(result.GregorianDate.dtype) == str(result.DeliveryGregorianDate.dtype) == "datetime64[ns]"
    assert pd.api.types.is_numeric_dtype(result.TradeVolume)
    assert pd.api.types.is_numeric_dtype(result.TradeValue)


@pytest.mark.parametrize("contract, code, metal", [
    ("gold_coin_cd", "CD1GOC0001", "gold"),
    ("gold_bar_cd", "CD1GOB0001", "gold"),
    ("silver_bar_cd", "CD1SIB0001", "silver"),
])
def test_cdc_single_page_uses_existing_filters_and_preserves_values(cdc_post, contract, code, metal):
    cdc_post.side_effect = [ime_response(cdc_page(1, [cdc_row(20) | {"ContractCode": code}]))]

    result = ime.get_gold_and_silver_cd_trades(contract, "1405-07-20", "1405-07-21", _timeout=(2, 4))

    call = cdc_post.call_args
    assert call.args == ("https://dataapi.ime.co.ir/api/CDC/CDCTrades",)
    assert call.kwargs["json"] == dict(fromDate="2026-10-12", toDate="2026-10-13", pageNumber=1,
                                       pageSize=100, marketId=22, customFilter=code)
    assert call.kwargs["timeout"] == (2, 4)
    assert call.kwargs["headers"]["Origin"] == f"https://{metal}.ime.co.ir"
    assert call.kwargs["headers"]["Referer"] == f"https://{metal}.ime.co.ir/"
    row = result.iloc[0]
    assert row[["ContractID", "ContractCode", "TradeVolume", "TradeValue", "ClosingPrice"]].tolist() == [
        "12", code, 75, 90000, 1200]
    assert row[["GregorianDate", "JalaliDate", "DeliveryGregorianDate", "DeliveryJalaliDate"]].tolist() == [
        pd.Timestamp("2026-10-12"), "1405-07-20", pd.Timestamp("2026-10-22"), "1405-07-30"]


def test_cdc_retrieves_complete_multipage_history(cdc_post):
    cdc_post.side_effect = [ime_response(cdc_page(2, [cdc_row(21)], True)),
                            ime_response(cdc_page(2, [cdc_row(20)]))]

    result = ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert result.JalaliDate.tolist() == ["1405-07-20", "1405-07-21"]
    assert [call.kwargs["json"]["pageNumber"] for call in cdc_post.call_args_list] == [1, 2]


@pytest.mark.parametrize("day, rows, reason", [
    pytest.param(20, [cdc_row(20) | {"ContractCode": "CD1SIB0001"}], "ContractCode", id="silver-in-gold"),
    pytest.param(21, [cdc_row(20)], "outside.*interval", id="previous-trading-day"),
    pytest.param(20, [cdc_row(20), cdc_row(20) | {"ROW": 21}], "repeated.*within", id="75-units-counted-twice"),
])
def test_cdc_rejects_rb02_audit_counterexamples(cdc_post, day, rows, reason):
    cdc_post.return_value = ime_response(cdc_page(len(rows), rows))
    query_date = f"1405-07-{day}"

    with pytest.raises(RuntimeError, match=rf"gold_bar_cd.*{query_date} to {query_date}.*page 1.*{reason}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", query_date, query_date)


@pytest.mark.parametrize("code", [None, "", 12, ["CD1GOB0001"], " CD1GOB0001", "cd1gob0001"])
def test_cdc_rejects_unverifiable_contract_codes(cdc_post, code):
    cdc_post.return_value = ime_response(cdc_page(1, [cdc_row(20) | {"ContractCode": code}]))

    with pytest.raises(RuntimeError, match="page 1.*ContractCode"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")


def test_cdc_rejects_mixed_page_with_missing_contract_code(cdc_post):
    unknown = cdc_row(21)
    del unknown["ContractCode"]
    cdc_post.return_value = ime_response(cdc_page(2, [cdc_row(20), unknown]))

    with pytest.raises(RuntimeError, match="page 1.*ContractCode"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")


@pytest.mark.parametrize("field, value", [
    ("PersianDate", None),
    ("PersianDate", "1405/07/20 extra"),
    ("PersianDate", "1405/07-20"),
    ("PersianDate", "1405/07/31"),
    ("PersianDate", ["1405/07/20"]),
    ("DT", None),
    ("DT", "2026-10"),
    ("DT", "2026-10-12T"),
    ("DT", "2026-02-30"),
    ("DT", "0000-10-12"),
    ("DT", "2026-10-12T25:00:00"),
    ("DT", "2026-10-12T00:01:00+03:99"),
    ("DT", 20261012),
])
def test_cdc_rejects_invalid_trading_dates(cdc_post, field, value):
    cdc_post.return_value = ime_response(cdc_page(1, [cdc_row(20) | {field: value}]))

    with pytest.raises(RuntimeError, match=rf"page 1.*{field}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")


@pytest.mark.parametrize("field", ["PersianDate", "DT"])
def test_cdc_rejects_missing_trading_dates(cdc_post, field):
    row = cdc_row(20)
    del row[field]
    cdc_post.return_value = ime_response(cdc_page(1, [row]))

    with pytest.raises(RuntimeError, match=rf"page 1.*{field}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")


@pytest.mark.parametrize("changes, reason", [
    ({"ContractCode": "CD1SIB0001"}, "ContractCode"),
    ({"DT": "2026-10-12"}, "PersianDate and DT.*disagree"),
    ({"PersianDate": "1405/07/22", "DT": "2026-10-14"}, "outside.*interval"),
])
def test_cdc_rejects_invalid_later_observations(cdc_post, changes, reason):
    cdc_post.side_effect = [
        ime_response(cdc_page(2, [cdc_row(20)], True)),
        ime_response(cdc_page(2, [cdc_row(21) | changes])),
    ]

    with pytest.raises(RuntimeError, match=rf"gold_bar_cd.*1405-07-20 to 1405-07-21.*page 2.*{reason}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert cdc_post.call_count == 2


@pytest.mark.parametrize("repeat", [cdc_row(20), dict(reversed(list(cdc_row(20).items())))])
def test_cdc_rejects_exact_same_page_repetitions(cdc_post, repeat):
    cdc_post.return_value = ime_response(cdc_page(2, [cdc_row(20), repeat]))

    with pytest.raises(RuntimeError, match="page 1.*repeated.*within"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")


def test_cdc_preserves_distinct_same_day_observations_and_source_values(cdc_post):
    first = cdc_row(20) | {
        "DT": "2026-10-12T00:15:00.1234567+03:30", "ContractID": "0012",
        "OpenInterest": 101, "ChangeOpenInterest": -3, "C_Buy": 7, "C_Sell": 8,
        "Vol_Haghighi_Buy": 63, "Vol_Hoghooghi_Buy": 12,
        "Val_Haghighi_Sell": 72000, "Val_Hoghooghi_Sell": 18000,
    }
    second = first | {"ROW": 21, "ContractID": "0013", "DeliveryDate": "2026-10-23"}
    cdc_post.return_value = ime_response(cdc_page(2, [first, second]))

    result = ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert result.GregorianDate.tolist() == [pd.Timestamp("2026-10-12")] * 2
    assert result.JalaliDate.tolist() == ["1405-07-20"] * 2
    assert result.ContractID.tolist() == ["0012", "0013"]
    assert result.DeliveryJalaliDate.tolist() == ["1405-07-30", "1405-08-01"]
    fields = ["TradeVolume", "TradeValue", "ClosingPrice", "OpenInterest", "OpenInterestChange",
              "CBuy", "CSell", "RetailBuyVolume", "InstitutionalBuyVolume",
              "RetailSellValue", "InstitutionalSellValue"]
    assert result[fields].values.tolist() == [[75, 90000, 1200, 101, -3, 7, 8, 63, 12, 72000, 18000]] * 2


def test_cdc_preserves_selector_and_range_behavior(cdc_post):
    cdc_post.return_value = ime_response(cdc_page())
    assert ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-21", "1405-07-20") is None
    with pytest.raises(KeyError, match="unknown"):
        ime.get_gold_and_silver_cd_trades("unknown", "1405-07-20", "1405-07-21")
    cdc_post.assert_not_called()

    for start in [None, "1401-11-29"]:
        result = ime.get_gold_and_silver_cd_trades("gold_bar_cd", start)
        assert result.empty
        payload = cdc_post.call_args.kwargs["json"]
        assert payload["fromDate"] == "2023-02-20"
        assert payload["toDate"] == str(ime.jd.date.today().togregorian())
        assert cdc_post.call_args.kwargs["timeout"] == (10, 45)


@pytest.mark.parametrize("body, reason", [
    (cdc_page() | {"Success": False}, "provider reported failure"),
    (cdc_page(12), "incomplete"),
    ("{", "JSON"),
    ([], "JSON object"),
    ({}, "Success"),
    (cdc_page() | {"Success": "true"}, "Success"),
    ({key: value for key, value in cdc_page().items() if key != "TotalCount"}, "TotalCount"),
    (cdc_page(True), "TotalCount"),
    (cdc_page(-1), "TotalCount"),
    (cdc_page("0"), "TotalCount"),
    (cdc_page() | {"Data": None}, "Data"),
    ({key: value for key, value in cdc_page().items() if key != "Data"}, "Data"),
    (cdc_page(1, [None]), "Data"),
    (cdc_page(1, [{}]), "Data"),
    ({key: value for key, value in cdc_page().items() if key != "HasNextPage"}, "HasNextPage"),
    (cdc_page(has_next=0), "HasNextPage"),
    (cdc_page(has_next=True), "HasNextPage"),
    (cdc_page(1, [cdc_row(20)], True), "HasNextPage"),
    (cdc_page(0, [cdc_row(20)]), "TotalCount"),
    (cdc_page(2, [], True), "no progress"),
])
def test_cdc_rejects_bad_first_page(cdc_post, body, reason):
    cdc_post.side_effect = [ime_response(body)]

    with pytest.raises(RuntimeError, match=rf"page 1.*{reason}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert cdc_post.call_count == 1


@pytest.mark.parametrize("total, second_page, reason", [
    (2, cdc_page(1, [cdc_row(21)]), "TotalCount changed"),
    (3, cdc_page(3, [cdc_row(21)]), "incomplete"),
    (2, cdc_page(2, [], True), "no progress"),
    (2, cdc_page(2), "incomplete"),
    (2, cdc_page(2, [cdc_row(20) | {"ROW": 1}]), "repeated"),
    (2, cdc_page() | {"Success": False}, "provider reported failure"),
])
def test_cdc_rejects_incomplete_or_repeated_later_pages(cdc_post, total, second_page, reason):
    cdc_post.side_effect = [ime_response(cdc_page(total, [cdc_row(20)], True)), ime_response(second_page)]

    with pytest.raises(RuntimeError, match=rf"page 2.*{reason}"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert cdc_post.call_count == 2


def test_cdc_raises_at_pagination_safety_limit(monkeypatch, cdc_post):
    monkeypatch.setattr(ime, "_IME_CDC_MAX_PAGES", 1)
    cdc_post.side_effect = [ime_response(cdc_page(2, [cdc_row(20)], True))]

    with pytest.raises(RuntimeError, match="page 1.*pagination safety limit"):
        ime.get_gold_and_silver_cd_trades("gold_bar_cd", "1405-07-20", "1405-07-21")

    assert cdc_post.call_count == 1
