import io
import json
import shutil
import socket
import ssl
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import truststore
import urllib3

import fima.TSEInstitutions as institutions


@pytest.mark.parametrize("module_name", ["fima", "fima.TSEInstitutions"])
def test_import_preserves_process_ssl_and_does_not_make_requests(module_name):
    script = """
import importlib
import socket
import ssl
import sys
from unittest.mock import patch

import requests.adapters
import urllib3.util
import urllib3.util.ssl_

watched = (
    (ssl, "SSLContext"),
    (ssl, "_create_default_https_context"),
    (urllib3.util, "SSLContext"),
    (urllib3.util.ssl_, "SSLContext"),
    (requests.adapters, "_preloaded_ssl_context"),
)
originals = [getattr(module, name, None) for module, name in watched]
with (
    patch.object(requests.Session, "request", side_effect=AssertionError("HTTP during import")) as http,
    patch.object(socket.socket, "connect", side_effect=AssertionError("socket during import")) as connect,
    patch.object(socket, "getaddrinfo", side_effect=AssertionError("DNS during import")) as dns,
):
    importlib.import_module(sys.argv[1])
    http.assert_not_called()
    connect.assert_not_called()
    dns.assert_not_called()
for (module, name), original in zip(watched, originals):
    assert getattr(module, name, None) is original, f"{module.__name__}.{name} was replaced"
"""
    result = subprocess.run(
        [sys.executable, "-c", script, module_name],
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr


@pytest.fixture
def requests_environment(monkeypatch):
    for name in ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(requests.sessions, "get_environ_proxies", lambda *args, **kwargs: {})


@pytest.mark.parametrize("function,path,offset", [
    ("_get_institute_types", "/instituteTypes", "1"),
    ("_get_institute_kinds", "/instituteTypes/0/instituteKinds", "1"),
    ("_get_cities", "/cities", "1"),
    ("_get_provinces", "/provinces", "1"),
    ("_get_license_statuses", "/licenseStatuses", "0"),
    ("_get_activity_types", "/activityTypes", "0"),
    ("get_all_institutions", "/institutes", "0"),
])
def test_request_paths_use_verified_tls_without_changing_caller_state(
    monkeypatch, requests_environment, function, path, offset,
):
    ssl_class = ssl.SSLContext
    urllib3_class = urllib3.util.ssl_.SSLContext
    pool_context = getattr(requests.adapters, "_preloaded_ssl_context", None)
    caller_context = ssl.create_default_context()
    caller_context.minimum_version = ssl.TLSVersion.TLSv1_3
    caller_settings = (caller_context.minimum_version, caller_context.check_hostname,
                       caller_context.verify_mode, caller_context.cert_store_stats())

    def respond(pool, method, url, *, headers, timeout, **kwargs):
        context = pool.conn_kw.get("ssl_context")
        parsed = urlsplit(url)
        assert (pool.scheme, pool.host, method, parsed.path) == (
            "https", "cfi.rbcapi.ir", "GET", path,
        )
        assert headers["User-Agent"] == "Mozilla/5.0"
        assert isinstance(context, truststore.SSLContext)
        assert context.check_hostname
        assert context.verify_mode == ssl.CERT_REQUIRED
        assert context is not caller_context
        if function == "get_all_institutions":
            expected = dict.fromkeys(
                ["name", "city", "province", "instituteType", "instituteKind",
                 "activityType", "licenseType", "status"], [""],
            )
            expected.update(offset=[offset], limit=["10000"], lng=["fa"])
            assert timeout.connect_timeout == timeout.read_timeout == 15
            payload = {"data": [{
                "Name": "Institution", "NationalId": "001234", "SEORegisterNo": "003",
                "CEOMobileNo": "09120000000", "Status": False, "InstituteType": "Type",
                "InstituteTypeId": 1, "InstituteKindId": 2, "StateId": 3, "Id": 4,
                "InquiryStatus": 0,
            }]}
        else:
            expected = {"offset": [offset], "limit": ["10"], "lng": ["fa"]}
            assert timeout.connect_timeout == timeout.read_timeout == 10
            payload = [{"Name": "Classification", "Id": 1}]
        assert parse_qs(parsed.query, keep_blank_values=True) == expected
        return urllib3.response.HTTPResponse(
            body=io.BytesIO(json.dumps(payload).encode()), status=200, preload_content=False,
        )

    monkeypatch.setattr(urllib3.connectionpool.HTTPSConnectionPool, "urlopen", respond)
    with requests.Session() as caller:
        class CallerAdapter(requests.adapters.HTTPAdapter):
            def build_connection_pool_key_attributes(self, request, verify, cert=None):
                host, settings = super().build_connection_pool_key_attributes(request, verify, cert)
                settings["ssl_context"] = caller_context
                return host, settings

        caller.mount("https://", CallerAdapter())
        result = getattr(institutions, function)()
        request = requests.Request("GET", "https://example.com").prepare()
        caller_pool = caller.get_adapter(request.url).get_connection_with_tls_context(request, True)
        assert caller_pool.conn_kw["ssl_context"] is caller_context
        with requests.Session() as unrelated:
            request = requests.Request("GET", "https://cfi.rbcapi.ir/institutes").prepare()
            adapter = unrelated.get_adapter(request.url)
            pool = adapter.get_connection_with_tls_context(request, True)
            assert pool.conn_kw.get("ssl_context") is pool_context
    assert ssl.SSLContext is ssl_class
    assert urllib3.util.ssl_.SSLContext is urllib3_class
    assert getattr(requests.adapters, "_preloaded_ssl_context", None) is pool_context
    assert (caller_context.minimum_version, caller_context.check_hostname,
            caller_context.verify_mode, caller_context.cert_store_stats()) == caller_settings
    if function == "get_all_institutions":
        assert result.to_dict("records") == [{
            "InstitutionName": "Institution", "NationalID": "001234", "SEORegisterNo": "003",
            "CEOMobileNo": "09120000000", "Status": False, "InstituteType": "Type",
        }]
    else:
        assert result.to_dict("records") == [{"Name": "Classification", "Id": 1}]


@pytest.fixture(scope="module")
def https_server(tmp_path_factory):
    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("OpenSSL command is required to generate an ephemeral HTTPS test certificate")
    tmp_path = tmp_path_factory.mktemp("institution-https")
    cert, key = tmp_path / "server.pem", tmp_path / "key.pem"
    config = tmp_path / "openssl.cnf"
    config.write_text("""
[req]
distinguished_name = subject
prompt = no
[subject]
CN = localhost
[extensions]
basicConstraints = critical,CA:TRUE
keyUsage = critical,digitalSignature,keyEncipherment,keyCertSign
extendedKeyUsage = serverAuth
subjectAltName = DNS:localhost
""")
    result = subprocess.run(
        [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
         "-days", "1", "-config", str(config), "-extensions",
         "extensions", "-out", str(cert), "-keyout", str(key)],
        capture_output=True, text=True, timeout=15,
    )
    assert result.returncode == 0, result.stderr

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/downgrade":
                self.send_response(302)
                self.send_header("Location", "http://localhost/unencrypted")
            elif self.path == "/redirect":
                self.send_response(302)
                self.send_header("Location", "/institutes")
            elif self.path == "/missing":
                self.send_response(404)
            else:
                self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"data":[]}')

        def log_message(self, *args):
            pass

    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port, cert
        finally:
            server.shutdown()
            thread.join()


def test_real_https_requires_trust_and_matching_hostname(
    monkeypatch, requests_environment, https_server,
):
    port, cert = https_server
    monkeypatch.setattr(institutions, "_BASE_URL", f"https://localhost:{port}/")
    with pytest.raises(requests.exceptions.SSLError):
        institutions._get_json("institutes", {}, timeout=3)

    def context_with_test_certificate(protocol):
        context = truststore.SSLContext(protocol)
        context.load_verify_locations(cafile=str(cert))
        return context

    monkeypatch.setattr(institutions, "SSLContext", context_with_test_certificate)
    assert institutions._get_json("redirect", {}, timeout=3) == {"data": []}
    with pytest.raises(requests.exceptions.HTTPError, match="404"):
        institutions._get_json("missing", {}, timeout=3)
    with pytest.raises(requests.exceptions.InvalidSchema, match="http://localhost"):
        institutions._get_json("downgrade", {}, timeout=3)
    resolve = socket.getaddrinfo

    def resolve_test_host(host, *args, **kwargs):
        return resolve("127.0.0.1" if host == "wrong-host.invalid" else host, *args, **kwargs)

    # Keep the server and trust material fixed while changing the DNS hostname.
    # Windows truststore can surface its original system-root error on mismatch.
    monkeypatch.setattr(socket, "getaddrinfo", resolve_test_host)
    monkeypatch.setattr(institutions, "_BASE_URL", f"https://wrong-host.invalid:{port}/")
    with pytest.raises(requests.exceptions.SSLError):
        institutions._get_json("institutes", {}, timeout=3)


def test_explicit_requests_ca_bundle_is_respected(monkeypatch, requests_environment, https_server):
    port, cert = https_server
    monkeypatch.setattr(institutions, "_BASE_URL", f"https://localhost:{port}/")
    monkeypatch.setenv("REQUESTS_CA_BUNDLE", str(cert))

    def unexpected_context(protocol):
        pytest.fail("The explicit Requests CA bundle must use the standard Requests context")

    monkeypatch.setattr(institutions, "SSLContext", unexpected_context)
    assert institutions._get_json("institutes", {}, timeout=3) == {"data": []}


def test_environment_proxy_carries_the_scoped_origin_context(monkeypatch, requests_environment):
    proxy = "http://127.0.0.1:8080"
    monkeypatch.setattr(requests.sessions, "get_environ_proxies", lambda *args, **kwargs: {"https": proxy})

    def respond(pool, method, url, **kwargs):
        assert str(pool.proxy) == proxy
        assert isinstance(pool.conn_kw["ssl_context"], truststore.SSLContext)
        return urllib3.response.HTTPResponse(body=io.BytesIO(b"[]"), status=200, preload_content=False)

    monkeypatch.setattr(urllib3.connectionpool.HTTPSConnectionPool, "urlopen", respond)
    assert institutions._get_cities().empty
