from unittest.mock import Mock

import pandas as pd
import pytest

import fima.Funds as Funds
from .test_funds_http import response


FUND_NAME = "Rahkar test fund"
WEBSITE = "https://rahkar.example"
NAV_URL = f"{WEBSITE}/api/app/nav/nav-list?MutualFundCompanyID=1"
ASSET_URL = f"{WEBSITE}/api/app/asset/daily-asset-list?MutualFundCompanyID=1"

# These synthetic NAV fields have no assigned financial meanings.
NAV_RECORD = {"date": "1404/01/01", "a": 100, "b": 90, "c": 95, "d": 100000}
REORDERED_NAV = {"date": "1404/01/01", "b": 90, "a": 100, "c": 95, "d": 100000}


@pytest.fixture
def rahkar_catalog(monkeypatch):
    catalog = pd.DataFrame([{
        "FundName": FUND_NAME,
        "FundTypeName": "Equity",
        "WebsiteAddress": "rahkar.example",
    }])
    monkeypatch.setattr(Funds, "get_all_funds", lambda **kwargs: catalog)


@pytest.mark.parametrize("records", [
    [NAV_RECORD],
    [REORDERED_NAV],
    [{"rowNum": 1, **NAV_RECORD}],
    [{"date": "1404/01/01", "a": 100, "b": 90, "c": 95}],
    [{"date": "1404/01/01", "a": 100, "rowNum": 1, "extra": 50}],
    [{"unexpected": 100}],
    [NAV_RECORD, {**REORDERED_NAV, "date": "1404/01/02"}],
], ids=["original", "reordered", "leading-field", "missing-field", "partial",
        "unknown", "mixed-record-orders"])
def test_identified_rahkar_nav_fails_without_reading_payload(monkeypatch, rahkar_catalog, records):
    monkeypatch.setattr(Funds, "_detect_website_developer", lambda website: "راهکار حامی پرداز")
    request = Mock(return_value=response(records, url=NAV_URL))
    monkeypatch.setattr(Funds, "_request", request)

    with pytest.raises(NotImplementedError, match=r"Rahkar daily NAV.*source-field meanings are unverified"):
        Funds.get_daily_navs(FUND_NAME)

    request.assert_not_called()


def test_shared_rahkar_detection_keeps_allocation_available(monkeypatch, rahkar_catalog):
    allocation_record = {
        "date": "1404/01/01", "rowNum": 1, "totalRows": 1,
        "shareAsset": 400, "shareAssetPersent": 40,
        "topFiveShareAsset": 300, "topFiveShareAssetPersent": 30,
        "jointShareAsset": 200, "jointShareAssetPersent": 20,
        "bankDepositAsset": 100, "bankDepositAssetPersent": 10,
        "bankAsset": 80, "bankAssetPersent": 8,
        "unitMutualFundAsset": 70, "unitMutualFundAssetPersent": 7,
        "bankDepositKalaAsset": 60, "bankDepositKalaAssetPersent": 6,
        "otherAsset": 90, "otherAssetPersent": 9,
    }
    requested_urls = []

    def request(method, url, **kwargs):
        requested_urls.append(url)
        if url == NAV_URL:
            return response([REORDERED_NAV], url=url)
        if url == ASSET_URL:
            return response([allocation_record], url=url)
        return response(None, url=url)

    monkeypatch.setattr(Funds, "_request", request)

    with pytest.raises(NotImplementedError, match=r"Rahkar daily NAV.*source-field meanings are unverified"):
        Funds.get_daily_navs(FUND_NAME)
    assert requested_urls.count(NAV_URL) == 1
    assert ASSET_URL not in requested_urls

    requested_urls.clear()
    assert Funds.get_daily_asset_allocation(FUND_NAME).to_dict("records") == [{
        "JalaliDate": "1404-01-01",
        "Stocks": 400, "TopFiveStocks": 300, "Bonds": 200, "Bank": 100,
        "Cash": 80, "FundUnits": 70, "CCDs": 60, "OtherAssets": 90,
        "StocksWeight": 40, "TopFiveStocksWeight": 30, "BondsWeight": 20,
        "BankWeight": 10, "CashWeight": 8, "FundUnitsWeight": 7,
        "CCDsWeight": 6, "OtherAssetsWeight": 9,
    }]
    assert requested_urls.count(NAV_URL) == 1
    assert requested_urls.count(ASSET_URL) == 1
