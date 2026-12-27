"""Guards for everything unsaid fetches from the network.

Links come from users (or from text they paste), so a link must never make unsaid talk to the
machine it runs on or to the local network: no localhost, no private ranges, no cloud metadata
endpoints. Every hop of a redirect is checked again.

Checking a URL before a download is not enough on its own: yt-dlp makes its own requests (API calls,
media URLs taken from page data, redirects) and resolves host names again. So while a download runs,
`guarded()` also checks every outgoing connection at the socket level, with the address actually
being connected to. A configured HTTP(S) proxy stays reachable. Programs started meanwhile (FFmpeg) open
their own connections, which no hook in this process sees, so they may work on local files only: a
program that is handed a network address is not started.

Limit: with HTTP(S)_PROXY set, the socket guard only sees the connection to the proxy, so the hosts
yt-dlp reaches through it (redirects, media links) are not checked at the socket level. The link
itself and every redirect unsaid follows are still checked. Use a proxy that refuses private addresses.

Settings (environment variables):
    UNSAID_ALLOWED_HOSTS     comma-separated domains; when set, only links to these (and their subdomains) are fetched
    UNSAID_ALLOW_PRIVATE     "1" allows private and local addresses (only for trusted setups)
"""

from __future__ import annotations

import contextlib
import hashlib
import http.client
import ipaddress
import os
import re
import socket
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NoReturn
from urllib.parse import urlsplit

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


class UnsafeURL(ValueError):
    """The link points somewhere unsaid must not go."""


class HostNotResolved(OSError):
    """The host name has no address right now: a typo, a site that is gone, or no network at the moment."""


_NO_NAME = re.compile(r"failed to resolve|name resolution|name or service not known|getaddrinfo|unreachable", re.I)


def looks_offline(ex: BaseException | None) -> bool:
    """Whether a download failed before any server answered: no name was found, or no network is there."""
    seen: set[int] = set()
    while ex and id(ex) not in seen:
        seen.add(id(ex))
        if isinstance(ex, (HostNotResolved, socket.gaierror)) or _NO_NAME.search(str(ex)):
            return True
        ex = ex.__cause__ or ex.__context__
    return False


def online() -> bool:
    """Whether host names resolve at all. Asks for names that always exist, only after a download failed."""
    for name in ("example.com", "www.tiktok.com"):
        with contextlib.suppress(OSError):
            socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP)
            return True
    return False


def _allowed_hosts() -> list[str]:
    raw = os.environ.get("UNSAID_ALLOWED_HOSTS", "")
    return [h.strip().lower().lstrip(".") for h in raw.split(",") if h.strip()]


def _host_allowed(host: str, allowed: list[str]) -> bool:
    return any(host == a or host.endswith("." + a) for a in allowed)


_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_IPV4_TRANSLATED = ipaddress.ip_network("::ffff:0:0:0/96")
_IPV4_COMPATIBLE = ipaddress.ip_network("::/96")


def _public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%", 1)[0])
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        elif addr in _NAT64 or addr in _IPV4_TRANSLATED:  # a gateway connects to the IPv4 address in the last 32 bits
            addr = ipaddress.IPv4Address(int(addr) & 0xFFFFFFFF)
        elif addr in _IPV4_COMPATIBLE or addr.is_site_local:  # both retired, never a public site
            return False
    return addr.is_global and not addr.is_multicast


def check_url(url: str, also: tuple[str, ...] = ()) -> str:
    """Raises UnsafeURL unless `url` is http(s) and resolves only to public addresses. Returns the URL.

    UNSAID_ALLOWED_HOSTS is about the links people add. `also` names the hosts a page of an allowed site loads
    its files from; they pass that list, but no other check."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise UnsafeURL(f"only http and https links are supported: {url[:80]}")
    if parts.username or parts.password:
        raise UnsafeURL("links with a user name or password are not accepted")
    host = (parts.hostname or "").lower()
    if not host:
        raise UnsafeURL(f"link without a host: {url[:80]}")
    allowed = _allowed_hosts()
    if allowed and not _host_allowed(host, [*allowed, *also]):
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
        raise HostNotResolved(f"cannot resolve {host}") from ex
    for *_rest, sockaddr in infos:
        if not _public(sockaddr[0]):
            raise UnsafeURL(f"{host} points to a private or local address")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, also: tuple[str, ...] = ()):
        self.also = also

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl, self.also)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirects)


def open_url(
    url: str, method: str = "GET", timeout: float = 30, max_bytes: int | None = None, also: tuple[str, ...] = ()
) -> tuple[str, bytes]:
    """Fetches a checked URL, following only checked redirects. Returns (final URL, body). `also`: see check_url."""
    check_url(url, also)
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    opener = urllib.request.build_opener(_CheckedRedirects(also)) if also else _opener
    with opener.open(req, timeout=timeout) as r:
        if method == "HEAD":
            return r.geturl(), b""
        data = r.read(max_bytes + 1 if max_bytes else -1)
        if max_bytes and len(data) > max_bytes:
            raise UnsafeURL(f"response larger than {max_bytes // (1024 * 1024)} MB")
        return r.geturl(), data


def fetch_file(
    url: str,
    file: Path,
    max_bytes: int,
    deadline: float = 600,
    check_head: Callable[[bytes, str], None] | None = None,
    timeout: float = 30,
) -> str:
    """Streams a checked URL into `file`, following only checked redirects. Returns the SHA-256.

    Stops (and deletes the file) when the body grows past max_bytes, when the whole download takes
    longer than `deadline` seconds (a server that sends a trickle), or when check_head(first bytes,
    content type) raises: the head is checked before anything is written."""
    check_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    end = time.monotonic() + deadline
    expired = threading.Event()
    digest = hashlib.sha256()
    size = 0
    too_big = f"file larger than {max_bytes // (1024 * 1024)} MB"
    try:
        with _opener.open(req, timeout=timeout) as r:
            # A read blocks until data comes; a server that sends one byte every 29 s never times out.
            # The timer cuts the connection when the whole download is over time.
            timer = threading.Timer(max(0.0, end - time.monotonic()), _cut, (r, expired))
            timer.daemon = True
            timer.start()
            try:
                length = r.headers.get("Content-Length")
                if length and length.isdigit() and int(length) > max_bytes:
                    raise UnsafeURL(too_big)
                content_type = r.headers.get("Content-Type", "")
                head, checked = b"", check_head is None
                with file.open("wb") as out:
                    while True:
                        try:
                            chunk = r.read1(1024 * 1024)
                        except (OSError, ValueError, http.client.HTTPException):
                            if expired.is_set():
                                break
                            raise
                        if not chunk or expired.is_set():
                            break
                        size += len(chunk)
                        if size > max_bytes:
                            raise UnsafeURL(too_big)
                        digest.update(chunk)
                        if not checked:  # nothing is written before the first kilobyte passed the check
                            head += chunk
                            if len(head) < 1024:
                                continue
                            check_head(head, content_type)
                            checked, chunk = True, head
                        out.write(chunk)
                    if expired.is_set():
                        raise UnsafeURL(f"download took longer than {round(deadline)} s")
                    if not checked and head:
                        check_head(head, content_type)
                        out.write(head)
            finally:
                timer.cancel()
    except BaseException:
        file.unlink(missing_ok=True)
        raise
    if not size:
        file.unlink(missing_ok=True)
        raise UnsafeURL("the link returned an empty file")
    return digest.hexdigest()


def _cut(response, expired: threading.Event) -> None:
    """Ends a download from another thread: shutting the socket down wakes up a blocked read."""
    expired.set()
    sock = getattr(getattr(getattr(response, "fp", None), "raw", None), "_sock", None)
    with contextlib.suppress(OSError, AttributeError):
        sock.shutdown(socket.SHUT_RDWR)


def content_type(url: str, timeout: float = 15) -> str:
    """The Content-Type a checked URL answers a HEAD request with ("" when it gives none)."""
    check_url(url)
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    with _opener.open(req, timeout=timeout) as r:
        return r.headers.get("Content-Type", "").split(";")[0].strip().lower()


# ---------------------------------------------------------------- connection guard

_guard_depth = 0
_hook_installed = False
_over_time = ""  # why no new connection is allowed any more
_connections: set[int] = set()  # file descriptors
_blocked: list[str] = []  # why something was refused, first reason first

# http://…, rtmp://…, and FFmpeg's nested forms such as crypto+https://… or concat:http://…; not file:///…
_NETWORK_ARG = re.compile(r"(?!file:)[a-z][\w+.\-:,]*://", re.IGNORECASE)


def _proxy_ips() -> set[str]:
    ips: set[str] = set()
    for name in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy"):
        host = urlsplit(os.environ.get(name, "")).hostname
        if not host:
            continue
        try:
            ips |= {i[4][0] for i in socket.getaddrinfo(host, None)}
        except OSError:
            continue
    return ips


def _refuse(why: str) -> NoReturn:
    _blocked.append(why)
    raise UnsafeURL(why)


def _check_program(args: tuple) -> None:
    command = args[1]
    if isinstance(command, (str, bytes, os.PathLike)):  # one string: Windows, or a shell
        words = os.fsdecode(command).replace('"', " ").replace("'", " ").split()
    else:
        words = [os.fsdecode(x) for x in command]
    if any(_NETWORK_ARG.match(w) for w in words):
        _refuse("this video could only be loaded by a separate program, whose connections unsaid cannot check")


def _hang_up(minutes: int) -> None:
    """The time is over: ends every connection from another thread, which wakes up a blocked read.

    By number, because TLS replaces the socket object that was seen connecting."""
    global _over_time
    _over_time = f"the download took longer than {minutes} minutes"
    _blocked.append(_over_time)
    for fd in list(_connections):
        with contextlib.suppress(OSError):  # already closed, or not a socket any more
            sock = socket.socket(fileno=os.dup(fd))
            try:
                sock.shutdown(socket.SHUT_RDWR)
            finally:
                sock.close()


def _audit(event: str, args: tuple) -> None:
    if _guard_depth == 0:
        return
    if event == "socket.connect":
        if _over_time:
            _refuse(_over_time)
        _connections.add(args[0].fileno())
    if os.environ.get("UNSAID_ALLOW_PRIVATE") == "1":
        return
    if event == "subprocess.Popen":
        _check_program(args)
    if event != "socket.connect":
        return
    address = args[1]
    if not (isinstance(address, tuple) and address and isinstance(address[0], str)):
        return  # Unix sockets and the like
    ip = address[0]
    try:
        public = _public(ip)
    except ValueError:
        return  # not an IP address
    if public or ip in _proxy_ips():
        return
    _refuse(f"a connection to the private or local address {ip} was refused")


@contextlib.contextmanager
def guarded(deadline: float | None = None) -> Iterator[None]:
    """Refuses every connection to a private or local address inside this block, whoever opens it, and
    every program that is started with a network address. After `deadline` seconds all connections are cut, so
    a server that sends a trickle cannot hold the caller forever.

    Raises UnsafeURL at the end if a connection was refused, even when the caller (yt-dlp) wrapped
    the original error into its own exception."""
    global _guard_depth, _hook_installed, _over_time
    if not _hook_installed:
        sys.addaudithook(_audit)  # audit hooks cannot be removed, so it stays idle outside guarded()
        _hook_installed = True
    _blocked.clear()
    _connections.clear()
    _over_time = ""
    timer = threading.Timer(deadline, _hang_up, (round(deadline / 60),)) if deadline else None
    if timer:
        timer.daemon = True
        timer.start()
    _guard_depth += 1
    try:
        yield
    except UnsafeURL:
        raise
    except Exception as ex:
        if _blocked:
            raise UnsafeURL(_blocked[0]) from ex
        raise
    finally:
        _guard_depth -= 1
        if timer:
            timer.cancel()
