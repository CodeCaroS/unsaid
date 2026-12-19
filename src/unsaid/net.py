"""Guards for everything unsaid fetches from the network.

Links come from users (or from text they paste), so a link must never make unsaid talk to the
machine it runs on or to the local network: no localhost, no private ranges, no cloud metadata
endpoints. Every hop of a redirect is checked again.

Settings (environment variables):
    UNSAID_ALLOWED_HOSTS     comma-separated domains; when set, only these (and their subdomains) are fetched
    UNSAID_ALLOW_PRIVATE     "1" allows private and local addresses (only for trusted setups)
"""

from __future__ import annotations

import ipaddress
import os
import socket
import urllib.request
from urllib.parse import urlsplit

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


class UnsafeURL(ValueError):
    """The link points somewhere unsaid must not go."""


def _allowed_hosts() -> list[str]:
    raw = os.environ.get("UNSAID_ALLOWED_HOSTS", "")
    return [h.strip().lower().lstrip(".") for h in raw.split(",") if h.strip()]


def _host_allowed(host: str, allowed: list[str]) -> bool:
    return any(host == a or host.endswith("." + a) for a in allowed)


def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return addr.is_global and not addr.is_multicast


def check_url(url: str) -> str:
    """Raises UnsafeURL unless `url` is http(s) and resolves only to public addresses. Returns the URL."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"only http and https links are supported: {url[:80]}")
    if parts.username or parts.password:
        raise UnsafeURL("links with a user name or password are not accepted")
    host = (parts.hostname or "").lower()
    if not host:
        raise UnsafeURL(f"link without a host: {url[:80]}")
    allowed = _allowed_hosts()
    if allowed and not _host_allowed(host, allowed):
        raise UnsafeURL(f"{host} is not in UNSAID_ALLOWED_HOSTS")
    if os.environ.get("UNSAID_ALLOW_PRIVATE") == "1":
        return url
    try:
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except ValueError as ex:
        raise UnsafeURL(f"invalid port in {url[:80]}") from ex
    try:
        infos = socket.getaddrinfo(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror as ex:
        raise UnsafeURL(f"cannot resolve {host}") from ex
    for *_rest, sockaddr in infos:
        if not _public(sockaddr[0]):
            raise UnsafeURL(f"{host} points to a private or local address")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirects)


def open_url(url: str, method: str = "GET", timeout: float = 30, max_bytes: int | None = None) -> tuple[str, bytes]:
    """Fetches a checked URL, following only checked redirects. Returns (final URL, body)."""
    check_url(url)
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    with _opener.open(req, timeout=timeout) as r:
        if method == "HEAD":
            return r.geturl(), b""
        data = r.read(max_bytes + 1 if max_bytes else -1)
        if max_bytes and len(data) > max_bytes:
            raise UnsafeURL(f"response larger than {max_bytes // (1024 * 1024)} MB")
        return r.geturl(), data
