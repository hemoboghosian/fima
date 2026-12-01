from unittest.mock import Mock

import pandas as pd
import pytest

import fima.Funds as Funds


FUND = {
    "FundName": "TEST",
    "RegistrationNumber": "101",
    "WebsiteAddress": "fund101.example",
    "FundTypeID": "6",
    "FundTypeName": "Equity",
    "GroupId": "0",
    "InstrumentCode": "111",
    "Ticker": "First",
    "InceptionJalaliDate": "1400-01-01",
}


@pytest.fixture(params=[
    (Funds.get_daily_navs, "_get_daily_navs_pikad", "JDate", "Subscription", "SubscriptionNAV"),
    (Funds.get_daily_asset_allocation, "_get_daily_asset_allocation_pikad", "Date", "Stocks", "Stocks"),
], ids=["nav", "allocation"])
def history(request, monkeypatch):
    reader, adapter, raw_date, raw_value, value = request.param
    catalog = Mock()
    migration = Mock(wraps=Funds._history_website)
    detect = Mock(return_value="پیکاد")
    http = Mock(side_effect=AssertionError("Unexpected provider HTTP request"))

    def parse(name):
        website = Funds._get_fund_website_address(name)
        observation = {"fund101.example": 101, "fund202.example": 202}[website]
        return pd.DataFrame({raw_date: ["1405-07-19"], raw_value: [observation]})

    monkeypatch.setattr(Funds, "get_all_funds", catalog)
    monkeypatch.setattr(Funds, "_history_website", migration)
    monkeypatch.setattr(Funds, "_detect_website_developer", detect)
    monkeypatch.setattr(Funds, "_request", http)
    monkeypatch.setattr(Funds, adapter, Mock(side_effect=parse))
    return reader, value, catalog, migration, detect, http


@pytest.mark.parametrize("changes, evidence", [
    ({"RegistrationNumber": "202", "WebsiteAddress": "fund202.example"},
     ("RegistrationNumber='101'", "RegistrationNumber='202'", "fund202.example")),
    ({"RegistrationNumber": "202"}, ("RegistrationNumber='202'",)),
    ({"WebsiteAddress": "fund202.example"}, ("WebsiteAddress='fund202.example'",)),
    ({"GroupId": "2"}, ("GroupId='2'",)),
    ({"FundTypeID": "21"}, ("FundTypeID='21'",)),
    ({"FundTypeName": "Sector"}, ("FundTypeName='Sector'",)),
    ({"InstrumentCode": "222"}, ("InstrumentCode='222'",)),
    ({"Ticker": "Second"}, ("Ticker='Second'",)),
    ({"InceptionJalaliDate": "1401-01-01"}, ("InceptionJalaliDate='1401-01-01'",)),
    ({"GroupId": pd.NA}, ("GroupId='0'", "GroupId=<missing>")),
])
def test_same_name_history_rejects_conflicting_candidates_in_either_order(history, changes, evidence):
    reader, _, catalog, migration, detect, http = history
    rows = [FUND, {**FUND, **changes}]
    messages = []
    for order in (rows, rows[::-1]):
        catalog.reset_mock()
        catalog.return_value = pd.DataFrame(order)
        with pytest.raises(ValueError, match="Ambiguous.*TEST") as exc:
            reader("TEST")
        messages.append(str(exc.value))
        catalog.assert_called_once_with(_set_website_developers=False)

    assert messages[0] == messages[1]
    assert all(field in messages[0] for field in evidence)
    migration.assert_not_called()
    detect.assert_not_called()
    http.assert_not_called()


@pytest.mark.parametrize("missing", ["RegistrationNumber", "WebsiteAddress", "GroupId", "FundTypeName"])
def test_same_name_history_rejects_duplicates_without_required_evidence(history, missing):
    reader, _, catalog, migration, detect, http = history
    row = {key: value for key, value in FUND.items() if key != missing}
    catalog.return_value = pd.DataFrame([row, row])
    with pytest.raises(ValueError, match=f"Ambiguous.*TEST.*{missing}=<missing>"):
        reader("TEST")
    migration.assert_not_called()
    detect.assert_not_called()
    http.assert_not_called()


@pytest.mark.parametrize("duplicate", [None, {}, {"TotalNAV": 999}],
                         ids=["unique", "identical", "different-snapshot"])
def test_history_accepts_one_exact_identity_in_either_order(history, duplicate):
    reader, value, catalog, _, detect, _ = history
    # Another compartment can share the registration and site under its own name.
    rows = [{**FUND, "TotalNAV": 101}, {**FUND, "FundName": "TEST - compartment 2", "GroupId": "2"}]
    if duplicate is not None:
        rows.append({**rows[0], **duplicate})
    for order in (rows, rows[::-1]):
        detect.reset_mock()
        catalog.reset_mock()
        catalog.return_value = pd.DataFrame(order)
        result = reader("TEST")
        assert result.to_dict("records") == [{"JalaliDate": "1405-07-19", value: 101}]
        catalog.assert_called_once_with(_set_website_developers=False)
        detect.assert_called_once_with(website="fund101.example")


def test_history_requires_an_exact_fund_name(history):
    reader, _, catalog, migration, detect, http = history
    catalog.return_value = pd.DataFrame([FUND])
    with pytest.raises(ValueError, match="Fund not found: test"):
        reader("test")
    migration.assert_not_called()
    detect.assert_not_called()
    http.assert_not_called()
