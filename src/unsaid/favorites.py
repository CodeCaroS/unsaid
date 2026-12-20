"""Favorites: saved sources, kept apart from the queue.

A saved favorite is not a processing job. Favorites live in their own tables in the queue's SQLite file
and stay there whatever happens to the video (deleted, private, not downloadable). Selected favorites
can be handed to the queue (`Queue.add()`); the worker then downloads them with the usual checks in
net.py. Nothing in this module touches the network.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import time
from dataclasses import asdict, dataclass

from .importers import Entry

STATUSES = ("new", "queued", "processed", "failed")
QUEUEABLE = ("new", "failed")


@dataclass
class Favorite:
    id: int
    platform: str
    external_id: str | None
    dedupe_key: str
    url: str
    creator: str | None
    caption: str | None
    post_type: str | None
    favorited_at: str | None
    first_seen: str
    last_seen: str
    import_id: int | None


@dataclass
class ImportReport:
    id: int
    source: str
    imported_at: str
    total: int
    added: int
    duplicates: int
    skipped: int


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S")


class Favorites:
    """The favorites tables on an open connection (the queue's, so one file holds both)."""

    def __init__(self, con: sqlite3.Connection):
        self.con = con
        con.execute(
            """CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY,
                platform TEXT NOT NULL,
                external_id TEXT,
                dedupe_key TEXT NOT NULL UNIQUE,  -- e.g. tiktok:7600433038144736534
                url TEXT NOT NULL,
                creator TEXT, caption TEXT, post_type TEXT,
                favorited_at TEXT,                -- as the source gives it
                first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
                import_id INTEGER)                -- the import that added it first"""
        )
        con.execute(
            """CREATE TABLE IF NOT EXISTS favorite_imports (
                id INTEGER PRIMARY KEY,
                source TEXT NOT NULL,
                imported_at TEXT NOT NULL,
                total INTEGER NOT NULL, added INTEGER NOT NULL,
                duplicates INTEGER NOT NULL, skipped INTEGER NOT NULL)"""
        )

    _COLS = (
        "id, platform, external_id, dedupe_key, url, creator, caption, post_type, "
        "favorited_at, first_seen, last_seen, import_id"
    )

    def add(self, entries: list[Entry], source: str, skipped: int = 0) -> ImportReport:
        """Stores new favorites, refreshes known ones, and logs the import. One transaction."""
        now = _now()
        added = 0
        self.con.execute("BEGIN IMMEDIATE")
        try:
            cur = self.con.execute(
                "INSERT INTO favorite_imports (source, imported_at, total, added, duplicates, skipped) "
                "VALUES (?, ?, 0, 0, 0, 0)",
                (source[:200], now),
            )
            imp = cur.lastrowid
            for e in entries:
                cur = self.con.execute(
                    "INSERT OR IGNORE INTO favorites (platform, external_id, dedupe_key, url, creator, caption, "
                    "post_type, favorited_at, first_seen, last_seen, import_id) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        e.platform,
                        e.external_id,
                        e.dedupe_key,
                        e.url,
                        e.creator,
                        e.caption,
                        e.post_type,
                        e.favorited_at,
                        now,
                        now,
                        imp,
                    ),
                )
                if cur.rowcount:
                    added += 1
                else:  # known: newer sighting, and fill what was missing
                    self.con.execute(
                        "UPDATE favorites SET last_seen = ?, favorited_at = COALESCE(favorited_at, ?), "
                        "creator = COALESCE(creator, ?), caption = COALESCE(caption, ?), "
                        "post_type = COALESCE(post_type, ?) WHERE dedupe_key = ?",
                        (now, e.favorited_at, e.creator, e.caption, e.post_type, e.dedupe_key),
                    )
            total = len(entries) + skipped
            self.con.execute(
                "UPDATE favorite_imports SET total = ?, added = ?, duplicates = ?, skipped = ? WHERE id = ?",
                (total, added, len(entries) - added, skipped, imp),
            )
            self.con.execute("COMMIT")
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        return ImportReport(imp, source[:200], now, total, added, len(entries) - added, skipped)

    def all(self) -> list[Favorite]:
        """Newest favorite first (by the date it was saved, then by import order)."""
        sql = f"SELECT {self._COLS} FROM favorites ORDER BY COALESCE(favorited_at, '') DESC, id DESC"
        return [Favorite(*r) for r in self.con.execute(sql)]

    def get(self, ids: list[int]) -> list[Favorite]:
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        return [
            Favorite(*r) for r in self.con.execute(f"SELECT {self._COLS} FROM favorites WHERE id IN ({marks})", ids)
        ]

    def remove(self, i: int) -> bool:
        return self.con.execute("DELETE FROM favorites WHERE id = ?", (i,)).rowcount == 1

    def imports(self, limit: int = 20) -> list[ImportReport]:
        rows = self.con.execute(
            "SELECT id, source, imported_at, total, added, duplicates, skipped FROM favorite_imports "
            "ORDER BY id DESC LIMIT ?",
            (limit,),
        )
        return [ImportReport(*r) for r in rows]

    def jobs_by_key(self) -> dict[str, tuple[int, str]]:
        """Queue jobs by every key a favorite may match: content key, TikTok id in the link, the link itself."""
        found: dict[str, tuple[int, str]] = {}
        for i, inp, key, state in self.con.execute("SELECT id, input, key, state FROM jobs ORDER BY id"):
            keys = {inp}
            if key:
                keys.add(key)
            if m := re.search(r"tiktokv?\.com/(?:@[^/]*|share)/(?:video|photo)/(\d+)", inp):
                keys.add(f"tiktok:{m.group(1)}")
            for k in keys:
                # a finished job wins over a failed or duplicate one for the same video
                if k not in found or state == "done":
                    found[k] = (i, state)
        return found


def status_of(f: Favorite, jobs: dict[str, tuple[int, str]]) -> tuple[str, int | None]:
    """new (never queued), queued (waiting or running), processed, or failed; with the job id."""
    job = jobs.get(f.dedupe_key) or jobs.get(f.url)
    if not job:
        return "new", None
    i, state = job
    if state == "done":
        return "processed", i
    if state == "failed":
        return "failed", i
    if state == "duplicate":
        # its content was claimed by another job, which is gone now (else the key above had found it)
        return "new", i
    return "queued", i


# ---------------------------------------------------------------- exports

EXPORT_FIELDS = (
    "url",
    "platform",
    "external_id",
    "post_type",
    "favorited_at",
    "creator",
    "caption",
    "status",
    "first_seen",
    "last_seen",
)


def to_txt(items: list[dict]) -> str:
    """One link per line, ready for the queue or any other tool."""
    return "".join(f"{x['url']}\n" for x in items)


def _cell(v) -> str:
    s = "" if v is None else str(v)
    # Spreadsheets run cells starting with these as formulas (CSV injection)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(items: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(EXPORT_FIELDS)
    for x in items:
        w.writerow([_cell(x.get(k)) for k in EXPORT_FIELDS])
    return "\ufeff" + out.getvalue()  # the BOM makes Excel read UTF-8


def to_json(items: list[dict]) -> str:
    rows = [{k: x.get(k) for k in EXPORT_FIELDS} for x in items]
    return json.dumps({"schema": "unsaid-favorites/1", "favorites": rows}, ensure_ascii=False, indent=2)


def as_dict(f: Favorite) -> dict:
    return asdict(f)
