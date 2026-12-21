"""Share to queue: a small inbox that a phone's share sheet can post links to.

    POST /api/inbox
    Authorization: Bearer <UNSAID_INBOX_TOKEN>
    {"url": "https://vm.tiktok.com/…"}        (or {"text": "…"}, or the shared text as text/plain)

Off unless UNSAID_INBOX_TOKEN is set (at least 24 characters); without it the endpoint answers 404.
The token replaces the page header and the UI password for this one endpoint, and nothing else:
it can only add links. Links go through the same checks as every download (net.check_url) and
straight into the queue, where the worker picks them up; duplicates are caught there as usual.

Settings (environment variables):
    UNSAID_INBOX_TOKEN    secret for the inbox; empty = inbox off
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import sys
import threading
import time
from collections import deque

from .jobs import links_in_text

MIN_TOKEN = 24
MAX_BODY = 8 * 1024  # a shared link plus some text, never more
MAX_LINKS = 10  # per request


def token() -> str | None:
    """The configured token, or None when the inbox is off (unset or too short to be safe)."""
    t = os.environ.get("UNSAID_INBOX_TOKEN", "").strip()
    if not t:
        return None
    if len(t) < MIN_TOKEN:
        print(
            f"unsaid: UNSAID_INBOX_TOKEN is shorter than {MIN_TOKEN} characters, the inbox stays off",
            file=sys.stderr,
        )
        return None
    return t


def token_ok(header: str, expected: str) -> bool:
    """Checks `Authorization: Bearer <token>` in constant time (hashes first, so the length leaks nothing)."""
    scheme, _, given = header.partition(" ")
    if scheme.lower() != "bearer" or not given.strip():
        return False
    a = hashlib.sha256(given.strip().encode()).digest()
    b = hashlib.sha256(expected.encode()).digest()
    return secrets.compare_digest(a, b)


class RateLimit:
    """At most `limit` events in any `per` seconds, for the whole process (one user, one phone)."""

    def __init__(self, limit: int, per: float):
        self.limit, self.per = limit, per
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def _trim(self, now: float) -> None:
        while self._times and now - self._times[0] >= self.per:
            self._times.popleft()

    def full(self) -> bool:
        with self._lock:
            self._trim(time.monotonic())
            return len(self._times) >= self.limit

    def hit(self) -> bool:
        """Counts one event. False if the limit was already reached (the event is then not counted)."""
        with self._lock:
            now = time.monotonic()
            self._trim(now)
            if len(self._times) >= self.limit:
                return False
            self._times.append(now)
            return True


def links_from(body: bytes, content_type: str) -> list[str]:
    """The links in a share: JSON {"url": …} or {"text": …}, or the shared text itself. Each link once."""
    text = body.decode("utf-8", errors="replace")
    if "json" in content_type.lower():
        try:
            data = json.loads(text)
        except ValueError:
            return []
        if not isinstance(data, dict):
            return []
        parts = [v for k in ("url", "text") if isinstance(v := data.get(k), str)]
        text = "\n".join(parts)
    return list(dict.fromkeys(links_in_text(text)))
