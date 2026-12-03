import json

import pandas as pd
import pytest
import requests

import fima.Funds as Funds


def _row(name, reg_no, fund_type=6, group_id=0):
    return {
        "regNo": reg_no, "groupId": group_id, "name": name,
        "fundType": fund_type, "typeOfInvest": "Negotiable",
        "fundSize": 100, "initiationDate": "2020-01-01",
        "date": "2026-10-12", "websiteAddress": ["fund.example"],
    }


def _mock_provider(monkeypatch, rows, ordinary=None, **metadata):
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs))
        is_catalog = url.endswith("fundcompare")
        items = (rows if ordinary is None or kwargs["json"]["showMarketMakers"] else ordinary) if is_catalog else [
            {"fundType": value, "name": name, "isActive": True}
            for value, name in [(6, "Equity"), (11, "Marketmaker"),
                                (21, "Sector"), (4, "Fixed income"), (5, "Commodity")]
        ]
        response = requests.Response()
        response.status_code = 200
        response.url = url
        envelope = {"status": 200, "items": items}
        if is_catalog:
            envelope.update(pageNumber=1, pageSize=len(items), totalCount=len(items))
            envelope.update(metadata)
        response._content = json.dumps(envelope).encode()
        return response

    monkeypatch.setattr(Funds, "_request", request)
    return calls


def test_catalog_excludes_instruments_but_preserves_funds_and_compartments(monkeypatch):
    # Instrument rows deliberately precede their parent: deduplication is unsafe.
    rows = [
        _row("Sukuk instrument", "MM-A", 11, 13),
        _row("Stock instrument", "MM-B", 11, 7),
        _row("CD instrument", "MM-A", 11, 2),
        _row("Marketmaker A", "MM-A", 11, 0),
        _row("Marketmaker B", "MM-B", 11, 1),
        _row("Equity fund", "E", 6, 2),
        _row("Sector compartment", "S", 21, 2),
        _row("Sector fund", "S", 21, 1),
        _row("Bond fund", "B", 4),
        _row("Commodity CD fund", "C", 5),
    ]
    calls = _mock_provider(monkeypatch, rows[:5], rows[5:])
    result = Funds.get_all_funds(_set_website_developers=False)
    assert result["FundName"].tolist() == [row["name"] for row in rows[3:]]
    assert result["RegistrationNumber"].tolist() == [row["regNo"] for row in rows[3:]]
    assert result["TotalNAV"].tolist() == [100] * 7
    assert result["WebsiteAddress"].tolist() == ["fund.example"] * 7
    assert result.index.equals(pd.RangeIndex(7))
    assert calls[0][2]["json"] == {"regNos": [], "showMarketMakers": True}
    assert calls[1][2]["json"] == {"regNos": [], "showMarketMakers": False}


def test_catalog_overlap_keeps_distinct_unit_classes_and_rejects_ambiguous_names(monkeypatch):
    one = dict(_row("Listed class", "E", group_id=2), insCode=35425587644337451)
    two = dict(one, insCode=35425587644337452)
    _mock_provider(monkeypatch, [_row("Marketmaker", "MM", 11), one], [one, two])
    result = Funds.get_all_funds()
    assert result["FundName"].tolist() == ["Marketmaker", "Listed class", "Listed class"]
    assert result["InstrumentCode"].iloc[1:].tolist() == ["35425587644337451", "35425587644337452"]
    with pytest.raises(ValueError, match="Ambiguous Fipiran fund name"):
        Funds._get_fund_row("Listed class", result)


def test_catalog_rejects_incomplete_population(monkeypatch):
    _mock_provider(monkeypatch, [_row("Marketmaker", "MM", 11)], [], totalCount=1, pageSize=1)
    with pytest.raises(ValueError, match="Fipiran ordinary fund catalog.*incomplete"):
        Funds.get_all_funds()


def test_catalog_does_not_choose_between_conflicting_rows_for_one_id(monkeypatch):
    row = _row("Equity", "E")
    _mock_provider(monkeypatch, [row], [dict(row, websiteAddress=["other.example"])])
    with pytest.raises(ValueError, match="Fipiran.*conflicting rows"):
        Funds.get_all_funds()


def test_catalog_keeps_funds_with_no_published_nav(monkeypatch):
    rows = [_row("Marketmaker", "MM", 11), _row("Equity", "E")]
    for row in rows:
        del row["fundSize"]
    _mock_provider(monkeypatch, rows[:1], rows[1:])
    result = Funds.get_all_funds()
    assert result["FundName"].tolist() == ["Marketmaker", "Equity"]
    assert result["TotalNAV"].isna().all()


def test_ordinary_fund_name_dispatches_nav_after_both_populations(monkeypatch):
    ordinary = dict(_row("Equity", "E"), websiteAddress=["equity.example"])
    calls = _mock_provider(monkeypatch, [_row("Marketmaker", "MM", 11)], [ordinary])
    navs = pd.DataFrame({"JDate": ["1405-07-20"], "TotalNAV": [100]})
    monkeypatch.setattr(Funds, "_detect_website_developer", lambda website: "پیکاد")

    def get_navs(name):
        assert Funds._get_fund_row(name)["WebsiteAddress"] == "equity.example"
        return navs

    monkeypatch.setattr(Funds, "_get_daily_navs_pikad", get_navs)
    result = Funds.get_daily_navs("Equity")
    assert result["TotalNAV"].tolist() == [100]
    assert len(calls) == 3


@pytest.mark.parametrize("group_id", [None, "instrument", 0.5, -1, True])
def test_catalog_rejects_invalid_marketmaker_group(monkeypatch, group_id):
    _mock_provider(monkeypatch, [_row("Marketmaker", "MM", 11, group_id)])
    with pytest.raises(ValueError, match="Fipiran.*groupId"):
        Funds.get_all_funds()


@pytest.mark.parametrize("include_ordinary_fund", [False, True])
def test_catalog_requires_marketmaker_group_identifiers(monkeypatch, include_ordinary_fund):
    marketmaker = _row("Marketmaker", "MM", 11)
    del marketmaker["groupId"]
    rows = [marketmaker]
    if include_ordinary_fund:
        rows.append(_row("Equity fund", "E"))
    _mock_provider(monkeypatch, rows)
    with pytest.raises(ValueError, match="Fipiran.*groupId"):
        Funds.get_all_funds()


def test_catalog_without_fund_level_rows_is_an_error(monkeypatch):
    _mock_provider(monkeypatch, [_row("Sukuk instrument", "MM", 11, 3)])
    with pytest.raises(ValueError, match="Fipiran.*fund-level"):
        Funds.get_all_funds()


def test_catalog_without_marketmakers_does_not_require_group_id(monkeypatch):
    row = _row("Equity fund", "E")
    del row["groupId"]
    _mock_provider(monkeypatch, [], [row])
    assert Funds.get_all_funds()["FundName"].tolist() == ["Equity fund"]


def test_optional_website_discovery_only_receives_funds(monkeypatch):
    _mock_provider(monkeypatch, [
        _row("Sukuk instrument", "MM", 11, 3),
        _row("Marketmaker", "MM", 11, 0),
    ])
    names = []

    def discover(frame):
        names.extend(frame["FundName"])
        return frame.assign(WebsiteDeveloper="Known")

    monkeypatch.setattr(Funds, "_autoset_website_developers", discover)
    result = Funds.get_all_funds(_set_website_developers=True)
    assert names == ["Marketmaker"]
    assert result["WebsiteDeveloper"].tolist() == ["Known"]
