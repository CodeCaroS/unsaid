"""Link checks: nothing local, nothing private, only http(s)."""

import socket
import subprocess
import sys
import threading
import time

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


def test_guard_refuses_local_connections_from_any_library():
    # what yt-dlp does internally: open its own socket to whatever address it was given
    with pytest.raises(UnsafeURL), net.guarded():
        socket.create_connection(("127.0.0.1", 9), timeout=1)


def test_guard_turns_wrapped_errors_into_unsafe_url():
    def library_call():
        try:
            socket.create_connection(("10.0.0.1", 80), timeout=1)
        except Exception as ex:
            raise RuntimeError("download failed") from ex  # yt-dlp wraps errors like this

    with pytest.raises(UnsafeURL), net.guarded():
        library_call()


def test_guard_is_idle_outside_and_with_opt_in(monkeypatch):
    with net.guarded():
        pass
    with pytest.raises(OSError) as e:  # nothing listens on port 9, but the guard does not interfere
        socket.create_connection(("127.0.0.1", 9), timeout=1)
    assert not isinstance(e.value, UnsafeURL)
    monkeypatch.setenv("UNSAID_ALLOW_PRIVATE", "1")
    with pytest.raises(OSError) as e, net.guarded():
        socket.create_connection(("127.0.0.1", 9), timeout=1)
    assert not isinstance(e.value, UnsafeURL)


def test_guard_lets_the_configured_proxy_through(monkeypatch):
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:3128")
    with pytest.raises(OSError) as e, net.guarded():
        socket.create_connection(("127.0.0.1", 9), timeout=1)
    assert not isinstance(e.value, UnsafeURL)


@pytest.mark.parametrize(
    ("ip", "public"),
    [
        ("64:ff9b::7f00:1", False),  # NAT64: 127.0.0.1
        ("64:ff9b::a9fe:a9fe", False),  # NAT64: 169.254.169.254, cloud metadata
        ("64:ff9b::808:808", True),  # NAT64: 8.8.8.8, how a phone network without IPv4 reaches it
        ("::ffff:0:10.0.0.1", False),  # IPv4-translated
        ("::7f00:1", False),
        ("::ffff:10.0.0.1", False),
        ("fec0::1", False),
        ("2606:4700::1111", True),
    ],
)
def test_ipv4_inside_ipv6_is_checked(ip, public):
    assert net._public(ip) is public


@pytest.mark.parametrize(
    "command",
    [
        ["ffmpeg", "-y", "-i", "https://a.example/v.m3u8", "out.mp4"],
        ["ffmpeg", "-i", "crypto+HTTPS://a.example/v.ts", "out.mp4"],
        ["ffmpeg", "-i", "concat:http://a.example/v.ts|x.ts", "out.mp4"],
        ["rtmpdump", "-r", "rtmp://a.example/live"],
    ],
)
def test_guard_starts_no_program_with_a_network_address(command):
    def library_call():
        try:
            subprocess.Popen(command)
        except Exception as ex:
            raise RuntimeError("download failed") from ex

    with pytest.raises(UnsafeURL, match="separate program"), net.guarded():
        library_call()


def test_guard_lets_programs_work_on_local_files():
    local = ["-i", "file:/tmp/a.mp4", "-metadata", "comment=https://a.example/", "file:///tmp/b.mp4"]
    with net.guarded():
        assert subprocess.run([sys.executable, "-c", "", *local], check=False).returncode == 0
    assert subprocess.run([sys.executable, "-c", "", "https://a.example/"], check=False).returncode == 0  # idle outside


def test_a_command_given_as_one_string_is_checked_too():
    """Windows hands the audit hook one string."""
    with pytest.raises(UnsafeURL):
        net._check_program(("ffmpeg.exe", 'ffmpeg -i "https://a.example/v.m3u8" out.mp4', None, None))
    net._check_program(("ffmpeg.exe", 'ffmpeg -i "file:C:/a b.mp4" out.mp4', None, None))


def test_guard_cuts_a_trickle_at_the_deadline(monkeypatch):
    """One byte now and then never runs into the socket timeout. The caller even tries again."""
    monkeypatch.setenv("UNSAID_ALLOW_PRIVATE", "1")  # the deadline counts there too
    server = socket.create_server(("127.0.0.1", 0))
    over = threading.Event()

    def trickle():
        con, _ = server.accept()
        with con:
            while not over.wait(0.05):
                try:
                    con.sendall(b"x")
                except OSError:
                    return

    threading.Thread(target=trickle, daemon=True).start()
    start = time.monotonic()
    try:
        with pytest.raises(UnsafeURL, match="took longer"), net.guarded(0.4):
            first = socket.create_connection(server.getsockname(), timeout=5)
            sock = socket.socket(fileno=first.detach())  # what TLS does: another object, the same connection
            sock.settimeout(5)
            with sock:
                while sock.recv(1024):
                    pass
            socket.create_connection(server.getsockname(), timeout=5)
    finally:
        over.set()
        server.close()
    assert time.monotonic() - start < 3


def test_a_name_that_does_not_resolve_is_not_a_refused_link(monkeypatch):
    def fail(*_a, **_kw):
        raise socket.gaierror(-3, "Temporary failure in name resolution")

    monkeypatch.setattr(socket, "getaddrinfo", fail)
    with pytest.raises(net.HostNotResolved):
        net.check_url("https://www.youtube.com/watch?v=1")
    assert not issubclass(net.HostNotResolved, net.UnsafeURL) and not net.online()


def test_images_of_an_allowed_site_pass_the_list_but_not_the_address_check(monkeypatch):
    monkeypatch.setenv("UNSAID_ALLOWED_HOSTS", "tiktok.com")
    _resolve_to(monkeypatch, "93.184.215.14")
    image = "https://p16-sign.tiktokcdn-us.com/1.jpg"
    with pytest.raises(net.UnsafeURL):
        net.check_url(image)
    assert net.check_url(image, ("tiktokcdn-us.com",)) == image
    with pytest.raises(net.UnsafeURL):
        net.check_url("https://evil.example/1.jpg", ("tiktokcdn-us.com",))
    _resolve_to(monkeypatch, "192.168.1.10")
    with pytest.raises(net.UnsafeURL):
        net.check_url(image, ("tiktokcdn-us.com",))


def test_only_a_missing_network_looks_offline():
    wrapped = RuntimeError("download failed")
    wrapped.__cause__ = socket.gaierror(-2, "Name or service not known")
    assert net.looks_offline(wrapped) and net.looks_offline(RuntimeError("Failed to resolve 'x' ([Errno 11001])"))
    assert not net.looks_offline(RuntimeError("HTTP Error 404: Not Found"))
    assert not net.looks_offline(ConnectionRefusedError(111, "Connection refused"))
