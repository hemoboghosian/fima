import pandas as pd
import pytest
import requests

import fima.Funds as Funds
from .test_funds_http import response
from .test_institution_tls import https_server, requests_environment


BASE = "https://fund.example"
HTTP = "http://fund.example/history"


@pytest.fixture
def transport(monkeypatch):
    calls = []
    routes = {}

    def send(adapter, request, **kwargs):
        calls.append((request, kwargs))
        reply = routes[request.url]
        if isinstance(reply, Exception):
            raise reply
        reply.request = request
        reply.url = request.url
        return reply

    # Keep Requests' real redirect handling and observe each prepared origin request.
    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", send)
    monkeypatch.setenv("NO_PROXY", "*")
    monkeypatch.delenv("REQUESTS_CA_BUNDLE", raising=False)
    monkeypatch.delenv("CURL_CA_BUNDLE", raising=False)
    return calls, routes


@pytest.mark.parametrize("website, expected", [
    ("fund.example", [BASE]),
    ("https://fund.example/home", [BASE]),
    ("http://www.fund.example/home", ["https://www.fund.example", BASE]),
    ("https://www.fund.example", ["https://www.fund.example", BASE]),
    (None, []), (pd.NA, []), ("", []), ("https://", []),
])
def test_base_candidates_use_only_https(website, expected):
    assert Funds._build_base_urls(website) == expected


@pytest.mark.parametrize("miss", [404, 200], ids=["not-found", "unsupported-json"])
def test_detector_continues_to_secure_host_alternative(transport, miss):
    calls, routes = transport
    path = "/Chart/TotalNAV?type=getnavtotal&basketId=1"
    first = "https://www.fund.example" + path
    insecure = "http://www.fund.example" + path
    alternate = BASE + path
    routes.update({first: response({"unexpected": []}, status=miss),
                   insecure: response({"unexpected": []}),
                   alternate: response({"unexpected": []})})
    routes["http://fund.example" + path] = response({"unexpected": []})
    assert Funds._detect_tadbirpardaz_by_nav_api("http://www.fund.example/home") is False
    assert [request.url for request, _ in calls] == [first, alternate]


def test_direct_http_is_rejected_before_adapter_send(transport):
    calls, routes = transport
    routes[HTTP] = response({"nav": 1})
    with pytest.raises(requests.RequestException, match="requires HTTPS"):
        Funds._safe_get_json(HTTP)
    assert calls == []


def test_https_request_preserves_proxy_and_ca_configuration(transport, monkeypatch):
    calls, routes = transport
    url = BASE + "/history"
    routes[url] = response({"nav": 1})
    monkeypatch.setenv("NO_PROXY", "unrelated.example")
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example:3128")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", "configured-ca.pem")
    assert Funds._safe_get_json(url) == {"nav": 1}
    [(request, options)] = calls
    assert request.url == url
    assert options["verify"] == "configured-ca.pem"
    assert options["proxies"]["https"] == "http://proxy.example:3128"


@pytest.mark.parametrize("last", ["https://other.example/history", HTTP, "//other.example/history"])
def test_redirect_chain_checks_each_prepared_origin(transport, last):
    calls, routes = transport
    start = BASE + "/start"
    next_hop = BASE + "/next"
    secure_end = "https://other.example/history"
    routes.update({start: response(status=302, headers={"Location": "/next"}),
                   next_hop: response(status=302, headers={"Location": last}),
                   secure_end: response({"nav": 1}), HTTP: response({"nav": 1})})
    expected = [start, next_hop]
    if last == HTTP:
        with pytest.raises(requests.RequestException, match="requires HTTPS.*http://fund.example/history"):
            Funds._safe_get_json(start)
    else:
        assert Funds._safe_get_json(start) == {"nav": 1}
        expected.append(secure_end)
    assert [request.url for request, _ in calls] == expected
    assert all(options["verify"] is True for _, options in calls)


@pytest.mark.parametrize("read", [Funds.get_daily_navs, Funds.get_daily_asset_allocation])
def test_public_history_reports_a_downgrade_during_discovery(transport, monkeypatch, read):
    calls, routes = transport
    probe = BASE + "/Chart/TotalNAV?type=getnavtotal&basketId=1"
    routes[probe] = response(status=302, headers={"Location": HTTP})
    routes[HTTP] = response(status=403)
    catalog = pd.DataFrame([{"FundName": "Fund A", "FundTypeName": "Equity",
                             "WebsiteAddress": "fund.example"}])
    monkeypatch.setattr(Funds, "get_all_funds", lambda **kwargs: catalog.copy())
    with pytest.raises(requests.RequestException, match="requires HTTPS.*http://fund.example/history"):
        read("Fund A")
    assert [request.url for request, _ in calls] == [probe]


def test_redirect_certificate_error_retains_its_type(transport):
    calls, routes = transport
    start = BASE + "/start"
    bad = "https://other.example/history"
    routes[start] = response(status=302, headers={"Location": bad})
    routes[bad] = requests.exceptions.SSLError("certificate hostname mismatch")
    with pytest.raises(requests.exceptions.SSLError, match="certificate hostname mismatch"):
        Funds._safe_get_json(start)
    assert [request.url for request, _ in calls] == [start, bad]
    assert all(options["verify"] is True for _, options in calls)


def test_real_https_requires_trust_and_a_matching_hostname(monkeypatch, requests_environment, https_server):
    port, cert = https_server
    origin = f"https://localhost:{port}"
    with pytest.raises(requests.exceptions.SSLError, match="CERTIFICATE_VERIFY_FAILED"):
        Funds._safe_get_json(origin + "/institutes", timeout=3)

    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(cert))
    assert Funds._safe_get_json(origin + "/redirect", timeout=3) == {"data": []}
    with pytest.raises(requests.exceptions.InvalidSchema, match="http://localhost/unencrypted"):
        Funds._safe_get_json(origin + "/downgrade", timeout=3)
    with pytest.raises(requests.exceptions.SSLError, match="IP address mismatch"):
        Funds._safe_get_json(f"https://127.0.0.1:{port}/institutes", timeout=3)
