"""The OpenAPI file and the home-network rule (#3 slice 4)."""
import json

import pytest
from fastapi.testclient import TestClient

from wandbild import openapi
from wandbild.app import app, client_address

ME = "/api/v1/me"
AUTH = {"Authorization": "Bearer test-token"}


def test_the_committed_file_matches_the_served_routes():
    assert openapi.FILE.read_text(encoding="utf-8") == openapi.render(), "run: python -m wandbild.openapi"


def test_the_drift_check_fails_on_an_extra_route():
    @app.get("/api/v1/extra-for-the-drift-test")
    def extra():
        return {}

    try:
        app.openapi_schema = None  # the schema is cached once built
        assert openapi.FILE.read_text(encoding="utf-8") != openapi.render()
    finally:
        app.router.routes[:] = [route for route in app.router.routes if getattr(route, "path", "") != "/api/v1/extra-for-the-drift-test"]
        app.openapi_schema = None


def test_the_file_is_served_and_the_old_and_interactive_pages_are_off():
    with TestClient(app) as client:
        served = client.get("/api/v1/openapi.json")
        assert served.status_code == 200 and served.json() == json.loads(openapi.FILE.read_text(encoding="utf-8"))
        for path in ("/openapi.json", "/docs", "/redoc", "/api/v1/docs", "/api/v1/redoc"):
            assert client.get(path).status_code == 404, path


def test_every_api_route_is_in_the_file():
    paths = set(json.loads(openapi.FILE.read_text(encoding="utf-8"))["paths"])
    served = {route.path for route in app.routes if getattr(route, "path", "").startswith("/api/v1/")}
    assert served - {"/api/v1/openapi.json"} == paths


@pytest.fixture
def home_only(monkeypatch):
    monkeypatch.delenv("APP_HOME_ONLY")
    monkeypatch.setenv("APP_TRUSTED_PROXIES", "127.0.0.1")


def call(peer, forwarded=None):
    headers = dict(AUTH, **({"X-Forwarded-For": forwarded} if forwarded else {}))
    with TestClient(app, client=(peer, 50000)) as client:
        return client.get(ME, headers=headers).status_code


@pytest.mark.parametrize("peer, forwarded, expected", [
    ("192.168.1.5", None, 200),  # a home address
    ("10.1.2.3", None, 200),
    ("172.20.0.1", None, 200),
    ("127.0.0.1", None, 200),  # loopback with nothing forwarded: a local script
    ("169.254.1.1", None, 200),  # link-local
    ("::1", None, 200),
    ("fd12::1", None, 200),
    ("::ffff:192.168.1.5", None, 200),  # an IPv4 address in IPv6 clothes
    ("8.8.8.8", None, 403),
    ("8.8.8.8", "192.168.1.5", 403),  # an outside peer cannot vouch for itself
    ("127.0.0.1", "8.8.8.8", 403),  # a trusted proxy that saw an outside client
    ("127.0.0.1", "192.168.1.5", 200),
    ("127.0.0.1", "192.168.1.5, 8.8.8.8", 403),  # the rightmost hop is the one the proxy saw
    ("127.0.0.1", "8.8.8.8, 127.0.0.1", 403),  # a trusted hop on the right is skipped
    ("127.0.0.1", "not-an-address", 403),
    ("203.0.113.5", "192.168.1.5", 403),  # a documentation address is not a home address, forwarding or not
    ("172.32.0.1", None, 403),  # just outside 172.16.0.0/12
    ("100.64.0.1", None, 200),  # Tailscale's range, first address
    ("100.64.0.0", None, 200),
    ("100.127.255.255", None, 200),  # the range's last address
    ("::ffff:100.64.0.1", None, 200),  # a tailnet client on a dual-stack listener
    ("::ffff:100.128.0.1", None, 403),
    ("127.0.0.1", "100.101.102.103", 200),  # a tailnet client behind the trusted proxy
    ("100.128.0.1", None, 403),  # just outside 100.64.0.0/10
    ("100.63.255.255", None, 403),  # and just below it
    ("127.0.0.1", "100.128.0.1", 403),
    ("8.8.8.8", "100.101.102.103", 403),  # an outside peer still cannot vouch for itself
])
def test_only_the_home_network_is_answered(home_only, peer, forwarded, expected):
    assert call(peer, forwarded) == expected


def test_a_peer_that_is_no_address_is_refused(home_only):
    with TestClient(app) as client:  # the test client's peer is the word "testclient"
        assert client.get(ME, headers=AUTH).status_code == 403


def test_forwarding_is_ignored_without_a_trusted_proxy(home_only, monkeypatch):
    monkeypatch.delenv("APP_TRUSTED_PROXIES")
    assert call("127.0.0.1", "8.8.8.8") == 200  # no proxy trusted: the peer decides


def test_the_static_shell_is_not_behind_the_rule(home_only):
    with TestClient(app, client=("8.8.8.8", 1)) as client:
        assert client.get("/").status_code == 200


def test_client_address_helper():
    assert str(client_address("10.0.0.1", None)) == "10.0.0.1"
    assert client_address(None, None) is None


def test_an_empty_hop_and_a_zone_id_do_not_refuse_the_request(home_only):
    assert call("127.0.0.1", "192.168.1.5,") == 200
    assert call("127.0.0.1", "fe80::1%eth0") == 200


def test_a_typo_in_the_proxy_list_is_logged_once(monkeypatch, caplog):
    from wandbild import app as app_module
    app_module._parse_proxies.cache_clear()
    monkeypatch.setenv("APP_TRUSTED_PROXIES", "caddy")
    for _ in range(3):
        client_address("127.0.0.1", "192.168.1.5")
    assert caplog.text.count("not an address") == 1


def test_the_server_warns_at_start_when_no_proxy_is_trusted(monkeypatch, caplog):
    monkeypatch.delenv("APP_HOME_ONLY")
    monkeypatch.delenv("APP_TRUSTED_PROXIES", raising=False)
    with TestClient(app):
        pass
    assert "APP_TRUSTED_PROXIES is empty" in caplog.text


def test_a_trusted_proxy_inside_the_tailnet_is_skipped_like_any_other(home_only, monkeypatch):
    monkeypatch.setenv("APP_TRUSTED_PROXIES", "100.64.0.0/10")
    assert call("100.64.0.5", "8.8.8.8") == 403  # the client behind it is public
    assert call("100.64.0.5", "192.168.1.5") == 200
