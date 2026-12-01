import ssl

import pandas as pd
import requests
from requests.adapters import HTTPAdapter
from truststore import SSLContext

from ._data import identifier_series


_BASE_URL = "https://cfi.rbcapi.ir/"


class _InstitutionHTTPSAdapter(HTTPAdapter):
    def __init__(self):
        super().__init__()
        self._ssl_context = None

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        host, settings = super().build_connection_pool_key_attributes(request, verify, cert)
        if verify is True:
            if self._ssl_context is None:
                self._ssl_context = SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            # Requests can supply its own context in the per-request pool settings.
            # Set the origin context here for both direct and proxied HTTPS.
            settings["ssl_context"] = self._ssl_context
        return host, settings


def _get_json(path, params, timeout):
    with requests.Session() as session:
        # Reject redirects to unencrypted HTTP, while allowing normal HTTPS redirects.
        session.adapters.pop("http://").close()
        session.mount(_BASE_URL, _InstitutionHTTPSAdapter())
        response = session.get(
            _BASE_URL + path, params=params, headers={"User-Agent": "Mozilla/5.0"},
            timeout=timeout,
        )
        response.raise_for_status()
        return response.json()


def _get_institute_types():
    params = {"offset": 1, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("instituteTypes", params, timeout=10))


def _get_institute_kinds():
    params = {"offset": 1, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("instituteTypes/0/instituteKinds", params, timeout=10))


def _get_cities():
    params = {"offset": 1, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("cities", params, timeout=10))


def _get_provinces():
    params = {"offset": 1, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("provinces", params, timeout=10))


def _get_license_statuses():
    params = {"offset": 0, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("licenseStatuses", params, timeout=10))


def _get_activity_types():
    params = {"offset": 0, "limit": 10, "lng": "fa"}
    return pd.DataFrame(_get_json("activityTypes", params, timeout=10))


def get_all_institutions() -> pd.DataFrame:
    """Return the published financial-institution directory.

    No arguments. Returns a DataFrame with InstitutionName, classifications,
    contact/status metadata and string NationalID/SEORegisterNo/CEOMobileNo when
    supplied. Leading zeros are preserved; Status retains provider meaning and
    is not inferred to certify a current license. One request asks for up to
    10,000 records; no independent total/pagination completeness is verified.
    HTTPS uses system trust for the directory host with certificate and hostname
    verification. Requests CA bundle overrides are honored. Importing fima and
    calling this function leave process-wide SSL settings untouched.
    HTTP/network errors propagate, including certificate errors as
    requests.exceptions.SSLError. Malformed or empty schemas can raise KeyError.
    See docs/markets.md#financial-institution-directory.
    """
    params = {"offset": 0, "limit": 10000, "lng": "fa", "name": "", "city": "", "province": "", "instituteType": "",
              "instituteKind": "", "activityType": "", "licenseType": "", "status": ""}
    institutions = pd.DataFrame(_get_json("institutes", params, timeout=15).get("data", []))
    institutions.drop(columns=['InstituteTypeId', 'InstituteKindId', 'StateId', 'Id', 'InquiryStatus'], inplace=True)
    institutions.rename(columns={'Name': 'InstitutionName', 'NationalId': 'NationalID'}, inplace=True)
    for column in ('NationalID', 'SEORegisterNo', 'CEOMobileNo'):
        if column in institutions:
            institutions[column] = identifier_series(institutions[column])
    return institutions
