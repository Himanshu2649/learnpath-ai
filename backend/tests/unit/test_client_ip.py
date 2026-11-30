"""Phase 10I hardening: the client IP used by the login limits can't be chosen by the caller.

X-Forwarded-For lists the caller's own text first and each proxy's appended address last; only
the right-hand entries written by proxies we control (TRUSTED_PROXY_HOPS) may be believed."""

import pytest
from starlette.requests import Request

from app.core.config import get_settings
from app.core.rate_limit import client_ip

PEER = "10.20.30.40"          # the direct connection (e.g. Render's proxy)


def request(*forwarded: str, peer: str = PEER) -> Request:
    headers = [(b"x-forwarded-for", value.encode()) for value in forwarded]
    return Request({"type": "http", "method": "GET", "path": "/", "headers": headers,
                    "client": (peer, 50000), "query_string": b""})


@pytest.fixture
def hops(monkeypatch):
    def _set(n: int):
        monkeypatch.setattr(get_settings(), "trusted_proxy_hops", n)
    return _set


def test_by_default_forwarded_headers_are_ignored(hops):
    hops(0)
    assert client_ip(request("6.6.6.6")) == PEER
    assert client_ip(request("6.6.6.6, 203.0.113.7")) == PEER


@pytest.mark.parametrize("header, expected", [
    ("203.0.113.7", "203.0.113.7"),                              # what one proxy appended
    ("6.6.6.6, 203.0.113.7", "203.0.113.7"),                     # forged prefix ignored
    ("6.6.6.6, 7.7.7.7, 8.8.8.8, 203.0.113.7", "203.0.113.7"),   # any amount of forgery
])
def test_one_trusted_proxy_uses_the_entry_it_appended(hops, header, expected):
    hops(1)
    assert client_ip(request(header)) == expected


def test_two_trusted_proxies_skip_the_last_proxy_address(hops):
    hops(2)   # e.g. CDN appends the client, then the load balancer appends the CDN's address
    assert client_ip(request("6.6.6.6, 203.0.113.7, 198.51.100.1")) == "203.0.113.7"


@pytest.mark.parametrize("headers", [
    (),                                   # bypassed the proxy: no header at all
    ("203.0.113.7",),                     # fewer entries than trusted proxies (hops=2)
])
def test_too_few_entries_fall_back_to_the_direct_address(hops, headers):
    hops(2)
    assert client_ip(request(*headers)) == PEER


@pytest.mark.parametrize("header", ["not-an-ip", "203.0.113.7:5000", "", "unknown"])
def test_an_entry_that_isnt_an_ip_falls_back_to_the_direct_address(hops, header):
    hops(1)
    assert client_ip(request(header)) == PEER


def test_repeated_header_lines_are_read_in_order(hops):
    hops(1)   # a forged first line can't push the proxy's entry out of the last position
    assert client_ip(request("6.6.6.6", "203.0.113.7")) == "203.0.113.7"


def test_ipv6_clients_are_supported(hops):
    hops(1)
    assert client_ip(request("6.6.6.6, 2001:db8::7")) == "2001:db8::7"


def test_a_caller_connecting_from_the_internet_cant_use_the_header(hops):
    """The trust boundary: forwarded entries count only when the direct connection comes from a
    private network (an internal proxy). A public peer reached the app directly."""
    hops(1)
    assert client_ip(request("6.6.6.6", peer="203.0.113.50")) == "203.0.113.50"
    assert client_ip(request("6.6.6.6, 198.51.100.7", peer="198.51.100.200")) == "198.51.100.200"


@pytest.mark.parametrize("peer, trusted", [
    ("8.8.8.8", False), ("203.0.113.50", False), ("198.51.100.200", False),   # internet / docs
    ("10.0.0.5", True), ("172.20.0.3", True), ("192.168.1.10", True),         # RFC 1918
    ("100.64.1.2", True), ("127.0.0.1", True), ("fd00::5", True),             # LB, loopback, ULA
])
def test_only_internal_network_peers_are_treated_as_proxies(hops, peer, trusted):
    hops(1)
    expected = "198.51.100.7" if trusted else peer
    assert client_ip(request("6.6.6.6, 198.51.100.7", peer=peer)) == expected


@pytest.mark.parametrize("peer", ["testclient", "unknown", "proxy.internal"])
def test_a_peer_that_isnt_an_ip_is_never_treated_as_a_proxy(hops, peer):
    hops(1)
    assert client_ip(request("6.6.6.6, 198.51.100.7", peer=peer)) == peer
