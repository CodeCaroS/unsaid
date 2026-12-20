"""Importers for the favorites store: each one turns an export into a list of `Entry`.

Importers only read files. They never fetch anything from the network; a favorite is downloaded only
when it is queued, and then through the queue's guarded download (net.py).
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Entry:
    url: str  # the link as it will be queued
    dedupe_key: str  # e.g. tiktok:7600433038144736534
    platform: str = "tiktok"
    external_id: str | None = None
    post_type: str | None = None  # video, photo or None when the link does not say
    favorited_at: str | None = None
    creator: str | None = None
    caption: str | None = None


@dataclass
class Parsed:
    entries: list[Entry]
    skipped: int  # links that were found but are not usable (not TikTok, not a post)
