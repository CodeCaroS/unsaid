"""Link checks: nothing local, nothing private, only http(s)."""

import socket

import pytest

from unsaid import net
from unsaid.net import UnsafeURL, check_url


def _resolve_to(monkeypatch, ip):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(socket.AF_INET, 1, 6, "", (ip, 443))])


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/x",
        "javascript:alert(1)",
        "https://user:pw@example.com/",
        "https:///nohost",
    ],
)
def test_bad_forms(url):
    with pytest.raises(UnsafeURL):
        check_url(url)


@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",
        "10.0.0.5",
        "192.168.1.10",
        "169.254.169.254",
        "172.17.0.1",
        "::1",
        "fd00::1",
        "::ffff:127.0.0.1",
        "0.0.0.0",
        "100.64.0.1",
    ],
)
def test_private_addresses_refused(monkeypatch, ip):
    _resolve_to(monkeypatch, ip)
    with pytest.raises(UnsafeURL):
        check_url("https://looks-public.example/")


def test_public_address_ok(monkeypatch):
    _resolve_to(monkeypatch, "93.184.215.14")
    assert check_url("https://www.example.com/v") == "https://www.example.com/v"


def test_allow_list(monkeypatch):
    _resolve_to(monkeypatch, "93.184.215.14")
    monkeypatch.setenv("UNSAID_ALLOWED_HOSTS", "tiktok.com, youtube.com")
    assert check_url("https://vm.tiktok.com/abc/")
    with pytest.raises(UnsafeURL):
        check_url("https://eviltiktok.com/abc/")


def test_allow_private_opt_in(monkeypatch):
    _resolve_to(monkeypatch, "192.168.1.10")
    monkeypatch.setenv("UNSAID_ALLOW_PRIVATE", "1")
    assert check_url("http://nas.local/clip.mp4")


def test_redirect_to_private_is_refused(monkeypatch):
    _resolve_to(monkeypatch, "10.0.0.1")
    handler = net._CheckedRedirects()
    with pytest.raises(UnsafeURL):
        handler.redirect_request(None, None, 302, "Found", {}, "http://internal/")
