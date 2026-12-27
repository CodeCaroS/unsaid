"""Job queue: collect links and files, download and process them one after another.

    unsaid-queue add https://www.tiktok.com/@user/video/… https://youtu.be/…   # or text with links on stdin: add -
    unsaid-queue status
    unsaid-queue run            # process everything pending
    unsaid-queue run --watch    # then keep waiting for new jobs
    unsaid-queue retry          # try failed jobs again

The queue is a SQLite file. New links can be added at any time, also while `run` is going, and
`run` can simply be restarted after an interruption: it continues where it left off.
Photo posts (TikTok photo slides) are downloaded as a folder of images plus sound and read as slides.

Download limits (environment variables):
    UNSAID_MAX_DOWNLOAD_MB    largest file to download, default 500
    UNSAID_MAX_DURATION       longest video in seconds, default 3600 (livestreams are refused)
    UNSAID_ALLOW_GENERIC      "1" also downloads from sites yt-dlp has no extractor for (any direct media link)
    UNSAID_KEEP_MEDIA         "1" keeps downloaded videos after processing (default: deleted once the result exists)
See net.py for the host rules.
"""

from __future__ import annotations

import argparse
import contextlib
import functools
import json
import os
import re
import shutil
import signal
import sqlite3
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar
from urllib.parse import urlsplit

from .core import IMAGE
from .net import (
    HostNotResolved,
    UnsafeURL,
    check_url,
    content_type,
    fetch_file,
    guarded,
    looks_offline,
    online,
    open_url,
)
from .pdf import PDFError, looks_like_pdf

STATES = ("pending", "running", "done", "failed", "duplicate")
MAX_ATTEMPTS = 3
RETRY_WAITS = (30, 180)  # seconds before the second and the third attempt: most failures are a site that is busy
CRASHED = (
    f"The worker was stopped {MAX_ATTEMPTS} times while reading this. Most likely it ran out of memory. "
    "The other videos go on without it."
)
OFFLINE_WAIT = 30  # seconds until the links are tried again while there is no network
DOWNLOAD_DEADLINE = 2 * 3600  # seconds one video may take to download
LIVESTREAM = "livestreams are not supported; add the link again once the recording is online"
# yt-dlp has no data for these, only an error text
_NOT_LIVE_YET = re.compile(r"live event will begin|premieres in|not currently live", re.IGNORECASE)
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_TIKTOK_HOSTS = ("tiktok.com", "tiktokcdn.com", "tiktokcdn-us.com", "tiktokcdn-eu.com", "tiktokv.com")


def home() -> Path:
    return Path(os.environ.get("UNSAID_HOME", Path.home() / ".local" / "share" / "unsaid"))


def upload_dir() -> Path:
    """Files added in the web UI, one folder per upload."""
    return home() / "uploads"


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass
class Job:
    id: int
    input: str
    state: str
    attempts: int
    media: str | None
    result: str | None
    error: str | None


class Queue:
    def __init__(self, db: Path | None = None):
        self.db = db or home() / "queue.db"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        # check_same_thread=False: the web UI may open and use a connection on different worker threads,
        # but never from two threads at once
        self.con = sqlite3.connect(self.db, timeout=30, isolation_level=None, check_same_thread=False)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute(
            """CREATE TABLE IF NOT EXISTS jobs (
                id INTEGER PRIMARY KEY,
                input TEXT NOT NULL UNIQUE,
                key TEXT UNIQUE,                  -- e.g. tiktok:7720426023405260040, catches duplicates
                state TEXT NOT NULL DEFAULT 'pending',
                attempts INTEGER NOT NULL DEFAULT 0,
                media TEXT, result TEXT, error TEXT,
                position REAL NOT NULL,           -- processing order; a retried job moves to the end
                created REAL NOT NULL, updated REAL NOT NULL)"""
        )
        have = {r[1] for r in self.con.execute("PRAGMA table_info(jobs)")}
        # Added later. With a default, a worker that still runs the older version keeps working.
        # twin: the key a job does not have (any more): another job had it (duplicates), or it was given up (failed)
        columns = (
            ("not_before", "REAL NOT NULL DEFAULT 0"),
            ("crashes", "INTEGER NOT NULL DEFAULT 0"),
            ("twin", "TEXT"),
        )
        for column, kind in columns:
            if column in have:
                continue
            try:
                self.con.execute(f"ALTER TABLE jobs ADD COLUMN {column} {kind}")
            except sqlite3.OperationalError as ex:
                if "duplicate column" not in str(ex):  # web and worker started at the same moment
                    raise
        self.con.execute("CREATE INDEX IF NOT EXISTS jobs_queue ON jobs (state, position)")

    def close(self) -> None:
        self.con.close()

    def __enter__(self) -> Queue:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @contextlib.contextmanager
    def _transaction(self) -> Iterator[None]:
        self.con.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.con.execute("COMMIT")
        except BaseException:
            self.con.execute("ROLLBACK")
            raise

    # ------------------------------------------------------------ fill and read

    def add(self, inputs: list[str]) -> tuple[int, int]:
        """Adds links or file paths. Returns (new, already queued).

        A link that failed before counts as new and is tried again; so does a duplicate whose other link is gone."""
        new = 0
        given = [x.strip() for x in inputs if x.strip()]
        with self._transaction():  # one commit for the whole batch, not one per link
            for x in given:
                if not x.startswith(("http://", "https://")):
                    x = str(Path(x).expanduser().resolve())
                now = time.time()
                cur = self.con.execute(
                    "INSERT OR IGNORE INTO jobs (input, position, created, updated) VALUES (?, ?, ?, ?)",
                    (x, now, now, now),
                )
                new += cur.rowcount or self._reopen(
                    "input = ? AND (state = 'failed' OR (state = 'duplicate' AND NOT EXISTS "
                    "(SELECT 1 FROM jobs AS other WHERE other.key = jobs.twin)))",
                    x,
                )
        return new, len(given) - new

    _COLS: ClassVar[str] = "id, input, state, attempts, media, result, error"

    def jobs(self, state: str | None = None) -> list[Job]:
        sql, args = f"SELECT {self._COLS} FROM jobs", ()
        if state:
            sql, args = sql + " WHERE state = ?", (state,)
        return [Job(*r) for r in self.con.execute(sql + " ORDER BY id", args)]

    def unfinished(self) -> list[Job]:
        """Everything but the finished jobs, which can be thousands."""
        return [Job(*r) for r in self.con.execute(f"SELECT {self._COLS} FROM jobs WHERE state != 'done' ORDER BY id")]

    def latest_done(self, limit: int) -> list[Job]:
        sql = f"SELECT {self._COLS} FROM jobs WHERE state = 'done' ORDER BY updated DESC LIMIT ?"
        return [Job(*r) for r in self.con.execute(sql, (limit,))]

    def get(self, i: int) -> Job | None:
        r = self.con.execute(f"SELECT {self._COLS} FROM jobs WHERE id = ?", (i,)).fetchone()
        return Job(*r) if r else None

    def counts(self) -> dict[str, int]:
        z = {k: 0 for k in STATES}
        for state, n in self.con.execute("SELECT state, COUNT(*) FROM jobs GROUP BY state"):
            z[state] = n
        return z

    # ------------------------------------------------------------ processing

    def next(self) -> Job | None:
        """Takes the next pending job and marks it running (safe with several workers)."""
        self.con.execute("BEGIN IMMEDIATE")
        try:
            r = self.con.execute(
                "SELECT id FROM jobs WHERE state = 'pending' AND not_before <= ? ORDER BY position, id LIMIT 1",
                (time.time(),),
            ).fetchone()
            if not r:
                self.con.execute("COMMIT")
                return None
            self.con.execute(
                "UPDATE jobs SET state = 'running', attempts = attempts + 1, updated = ? WHERE id = ?",
                (time.time(), r[0]),
            )
            self.con.execute("COMMIT")
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        return self.get(r[0])

    def next_in(self) -> float | None:
        """Seconds until the next pending job may start (0 = now), None when nothing is pending."""
        (t,) = self.con.execute("SELECT MIN(not_before) FROM jobs WHERE state = 'pending'").fetchone()
        return None if t is None else max(0.0, t - time.time())

    _FIELDS: ClassVar[set[str]] = {"state", "attempts", "media", "result", "error", "key"}

    def update(self, i: int, **fields) -> None:
        if unknown := set(fields) - self._FIELDS:
            raise ValueError(f"unknown fields: {unknown}")
        fields["updated"] = time.time()
        cols = ", ".join(f"{k} = ?" for k in fields)
        self.con.execute(f"UPDATE jobs SET {cols} WHERE id = ?", (*fields.values(), i))

    def remember_key(self, i: int, key: str) -> bool:
        """False if the same content is already queued under another link."""
        try:
            self.update(i, key=key)
            return True
        except sqlite3.IntegrityError:
            return False

    def mark_duplicate(self, i: int, key: str) -> None:
        """Another job has this content. If that job is gone by now, this one is tried again instead."""
        with self._transaction():
            self.con.execute(
                "UPDATE jobs SET twin = ?, error = NULL, updated = ?, state = "
                "CASE WHEN EXISTS (SELECT 1 FROM jobs WHERE key = ?) THEN 'duplicate' ELSE 'pending' END WHERE id = ?",
                (key, time.time(), key, i),
            )

    def _reopen(self, where: str, *args) -> int:
        """Puts failed and duplicate jobs back into the queue, at the end."""
        now = time.time()
        return self.con.execute(
            "UPDATE jobs SET state = 'pending', attempts = 0, error = NULL, key = NULL, not_before = 0, "
            f"crashes = 0, position = ?, updated = ? WHERE state IN ('failed', 'duplicate') AND ({where})",
            (now, now, *args),
        ).rowcount

    def _reopen_twins(self, key: str | None) -> None:
        """The job that had this content is gone: the other links to it get their turn."""
        if key:
            self._reopen("state = 'duplicate' AND twin = ?", key)

    def claim_again(self, i: int) -> None:
        """Before a download is read that is still there from a failed job: another link may have had its turn."""
        (key,) = self.con.execute("SELECT ifnull(key, twin) FROM jobs WHERE id = ?", (i,)).fetchone()
        if key and not self.remember_key(i, key):
            raise Duplicate(key)

    def _key(self, i: int) -> str | None:
        r = self.con.execute("SELECT key FROM jobs WHERE id = ?", (i,)).fetchone()
        return r[0] if r else None

    def recover(self) -> int:
        """Reopens jobs left running by a worker that was killed, behind the others.

        This is no failed attempt, but it is counted: a video that kills the worker must not come back
        forever (see give_up)."""
        return self.con.execute(
            "UPDATE jobs SET state = 'pending', attempts = MAX(attempts - 1, 0), crashes = crashes + 1, position = ? "
            "WHERE state = 'running'",
            (time.time(),),
        ).rowcount

    def give_up(self) -> list[int]:
        """Fails the jobs that were running when the worker was killed, now and MAX_ATTEMPTS - 1 times before.

        Returns their ids."""
        ids = [
            r[0]
            for r in self.con.execute(
                "SELECT id FROM jobs WHERE state = 'running' AND crashes >= ?", (MAX_ATTEMPTS - 1,)
            )
        ]
        for i in ids:
            self.fail(i, CRASHED)
        return ids

    def remove(self, i: int) -> bool:
        """Deletes a job that is not running. Result files stay where they are."""
        with self._transaction():
            key = self._key(i)
            gone = self.con.execute("DELETE FROM jobs WHERE id = ? AND state != 'running'", (i,)).rowcount == 1
            if gone:
                self._reopen_twins(key)
        return gone

    def reopen(self, i: int) -> bool:
        """Puts one failed or duplicate job back into the queue, at the end."""
        return self._reopen("id = ?", i) == 1

    def read_again(self, i: int) -> bool:
        """Puts one finished job back into the queue, at the end. Its result stays until there is a new one."""
        now = time.time()
        return (
            self.con.execute(
                "UPDATE jobs SET state = 'pending', attempts = 0, error = NULL, not_before = 0, crashes = 0, "
                "position = ?, updated = ? WHERE id = ? AND state = 'done'",
                (now, now, i),
            ).rowcount
            == 1
        )

    def cancel_again(self, i: int) -> bool:
        """Takes a finished job that waits to be read again out of the queue. Its result is still there."""
        sql = "UPDATE jobs SET state = 'done', error = NULL WHERE id = ? AND state = 'pending' AND result IS NOT NULL"
        return self.con.execute(sql, (i,)).rowcount == 1

    def fail(self, i: int, error: str) -> None:
        """The job is over. The key is freed: another link to the same video may still work, so those that
        were set aside as duplicates get their turn.

        A job that already had a result (see read_again) keeps it and is done, as before."""
        j = self.get(i)
        if j and j.result and Path(j.result).exists():
            self.update(i, state="done", error=error[:500], media=None)
        else:
            with self._transaction():
                key = self._key(i)
                self.update(i, state="failed", error=error[:500], key=None)
                self.con.execute("UPDATE jobs SET twin = ifnull(?, twin) WHERE id = ?", (key, i))
                self._reopen_twins(key)

    def retry(self) -> int:
        return self.con.execute(
            "UPDATE jobs SET state = 'pending', attempts = 0, error = NULL, not_before = 0, crashes = 0 "
            "WHERE state = 'failed'"
        ).rowcount

    def postpone(self, i: int, seconds: float) -> None:
        """Moves a job to the end of the queue and keeps it there for at least this long."""
        now = time.time()
        self.con.execute("UPDATE jobs SET position = ?, not_before = ? WHERE id = ?", (now, now + seconds, i))

    def offline(self, i: int, error: str) -> None:
        """No network: this was no attempt. All links wait, while files are still read. This one goes behind the
        others, so it cannot keep them from being tried."""
        with self._transaction():
            self.con.execute(
                "UPDATE jobs SET state = 'pending', attempts = MAX(attempts - 1, 0), error = ?, position = ?, "
                "updated = ? WHERE id = ?",
                (error[:500], time.time(), time.time(), i),
            )
            self.con.execute(
                "UPDATE jobs SET not_before = MAX(not_before, ?) WHERE state = 'pending' AND input LIKE 'http%://%'",
                (time.time() + OFFLINE_WAIT,),
            )


# ---------------------------------------------------------------- downloading


def links_in_text(text: str) -> list[str]:
    return [u.rstrip(".,;:!?") for u in _URL.findall(text)]


def _tiktok_id(url: str) -> str | None:
    m = re.search(r"tiktok\.com/@[^/]*/(?:video|photo)/(\d+)", url)
    return m.group(1) if m else None


def _is_tiktok(url: str) -> bool:
    host = (urlsplit(url).hostname or "").lower()
    return any(host == h or host.endswith("." + h) for h in _TIKTOK_HOSTS)


def _resolve_short_link(url: str) -> str:
    """Follows short links like vm.tiktok.com without loading the page."""
    final, _ = open_url(url, method="HEAD")
    return final


def _ytdlp_options(target: Path, **extra) -> dict:
    max_mb = _env_int("UNSAID_MAX_DOWNLOAD_MB", 500)
    max_s = _env_int("UNSAID_MAX_DURATION", 3600)

    def too_long(info, *, incomplete=False):
        d = info.get("duration")
        return f"longer than {max_s} s" if d and d > max_s else None

    # max_filesize and too_long only work when the site says how big and how long a video is. These limits
    # count what really arrives. The time limit is in download().
    sizes: dict[str, int] = {}

    def limits(d: dict) -> None:
        sizes[d.get("filename") or ""] = d.get("downloaded_bytes") or 0
        if sum(sizes.values()) > max_mb * 1024 * 1024:
            raise UnsafeURL(f"the video is larger than {max_mb} MB")

    opts = {
        "outtmpl": str(target / "%(id)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,  # a video link inside a playlist means just that video
        "max_filesize": max_mb * 1024 * 1024,
        "match_filter": too_long,
        "progress_hooks": [limits],
        "restrictfilenames": True,
        "socket_timeout": 30,
    }
    if os.environ.get("UNSAID_ALLOW_GENERIC") != "1":
        # Only sites yt-dlp knows. The generic extractor would fetch any URL as a file.
        opts["allowed_extractors"] = ["default", "-generic"]
    opts.update(extra)
    return opts


class Duplicate(Exception):
    """The same content is already queued under another link."""


def download(url: str, target: Path, claim: Callable[[str], bool] | None = None) -> tuple[Path, str]:
    """Downloads a link into `target`. Returns (file or slide folder, content key).

    `claim(key)` is asked before anything big is downloaded; when it returns False, Duplicate is raised."""
    check_url(url)
    with guarded(DOWNLOAD_DEADLINE):
        return _download(url, target, claim or (lambda _key: True))


def _download(url: str, target: Path, claim: Callable[[str], bool]) -> tuple[Path, str]:
    target.mkdir(parents=True, exist_ok=True)
    real = _resolve_short_link(url) if re.match(r"https?://(vm|vt)\.tiktok\.com/", url) else url
    tid = _tiktok_id(real)
    if tid and not claim(f"tiktok:{tid}"):
        raise Duplicate(f"tiktok:{tid}")
    if tid and "/photo/" in real:
        return _download_photos(real, tid, target), f"tiktok:{tid}"
    if not tid and urlsplit(real).path.lower().endswith(".pdf"):
        return _download_pdf(real, target, claim)
    import yt_dlp

    with yt_dlp.YoutubeDL(_ytdlp_options(target, writeinfojson=True)) as ydl:
        try:
            info = ydl.extract_info(real, download=False)
        except yt_dlp.utils.DownloadError as ex:
            if tid and _no_video_formats(ex):
                # a slide post without sound, linked as /video/ (#21)
                return _download_photos(_photo_link(real, tid), tid, target), f"tiktok:{tid}"
            if _NOT_LIVE_YET.search(str(ex)):
                raise UnsafeURL(LIVESTREAM) from ex
            if not isinstance((ex.exc_info or (None, None))[1], yt_dlp.utils.UnsupportedError):
                raise
            if not tid and _serves_pdf(real):  # a PDF behind a link without ".pdf", e.g. arxiv.org/pdf/2401.00001
                return _download_pdf(real, target, claim)
            raise UnsafeURL(
                "no supported video at this link (set UNSAID_ALLOW_GENERIC=1 to allow direct media links)"
            ) from ex
        if tid and _audio_only(info):
            # TikTok serves slide posts under /video/ links too, but yt-dlp then finds only the sound (#21)
            return _download_photos(_photo_link(real, tid), tid, target), f"tiktok:{tid}"
        if info.get("_type") in ("playlist", "multi_video"):
            raise UnsafeURL("playlists and channels are not processed; add the single video links instead")
        if info.get("is_live") or info.get("live_status") in ("is_live", "is_upcoming"):
            raise UnsafeURL(LIVESTREAM)
        key = f"{info.get('extractor_key', 'web').lower()}:{info.get('id')}"
        if not claim(key):
            raise Duplicate(key)
        info = ydl.process_ie_result(info, download=True)
        done = info.get("requested_downloads") or []
        file = Path(done[0]["filepath"]) if done else Path(ydl.prepare_filename(info))
        if not file.exists():
            raise RuntimeError("nothing was downloaded (larger or longer than the limits?)")
    return file, key


def _serves_pdf(url: str) -> bool:
    """Asks with HEAD (no GET to an unknown link, which could be a one-click "confirm" link)."""
    try:
        return content_type(url) == "application/pdf"
    except (UnsafeURL, HostNotResolved):
        raise
    except Exception:  # noqa: BLE001 - any other answer: not a PDF, the link stays unsupported
        return False


class NotAPDF(UnsafeURL):
    """The link serves something other than a PDF."""


def _download_pdf(url: str, target: Path, claim: Callable[[str], bool]) -> tuple[Path, str]:
    """A direct link to a PDF: streamed to disk through the network guard, size and time capped,
    and only kept when the first bytes are a PDF header. Deduplicated by content."""
    max_mb = _env_int("UNSAID_MAX_DOWNLOAD_MB", 500)
    stem = re.sub(r"[^\w.-]", "_", Path(urlsplit(url).path).stem)[:80].strip("._") or "document"
    target.mkdir(parents=True, exist_ok=True)
    file = target / f"{stem}.pdf"

    def is_pdf(head: bytes, content_type: str) -> None:
        if not looks_like_pdf(head):
            raise NotAPDF(f"not a PDF ({content_type or 'unknown type'}): {url[:80]}")

    digest = fetch_file(url, file, max_bytes=max_mb * 1024 * 1024, deadline=600, check_head=is_pdf)
    key = f"pdf:{digest[:32]}"
    if not claim(key):
        raise Duplicate(key)
    return file, key


def _audio_only(info: dict) -> bool:
    """True when yt-dlp found formats, but none with a picture (TikTok slide posts behind a /video/ link)."""
    formats = info.get("formats") or []
    if not formats:
        return False
    return all((f.get("vcodec") or "none") == "none" and not f.get("width") for f in formats)


def _no_video_formats(ex: Exception) -> bool:
    return "no video formats found" in str(ex).lower()


def _photo_link(url: str, tid: str) -> str:
    """The /photo/ form of a TikTok post link, keeping the user name when the link has one."""
    m = re.search(r"tiktok\.com/@([^/?#]+)/", url)
    return f"https://www.tiktok.com/@{m.group(1) if m else '_'}/photo/{tid}"


def _download_photos(url: str, tid: str, target: Path) -> Path:
    """TikTok photo slides: images from the page data, sound via yt-dlp. Results in a slide folder."""
    folder = target / tid
    folder.mkdir(exist_ok=True)
    video_url = url.split("?")[0].replace("/photo/", "/video/")
    if not _is_tiktok(video_url):
        raise UnsafeURL("photo posts are only supported on tiktok.com")
    _, html = open_url(video_url, max_bytes=20 * 1024 * 1024)
    m = re.search(r'id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html.decode("utf-8", "replace"), re.S)
    if not m:
        raise RuntimeError("page data of the photo post not found")
    scope = json.loads(m.group(1)).get("__DEFAULT_SCOPE__", {})
    detail = scope.get("webapp.video-detail") or scope.get("webapp.reflow.video.detail")
    if not detail:
        raise RuntimeError("photo post without details (private or deleted?)")
    item = detail["itemInfo"]["itemStruct"]
    images = item.get("imagePost", {}).get("images", [])[:100]
    if not images:
        raise RuntimeError("photo post without images")
    for n, img in enumerate(images, 1):
        sources = [q for q in img.get("imageURL", {}).get("urlList", []) if _is_tiktok(q)]
        last: Exception | None = None
        for q in sources:
            try:
                _, data = open_url(q, max_bytes=30 * 1024 * 1024, also=_TIKTOK_HOSTS)
                (folder / f"{n:02d}.jpg").write_bytes(data)
                break
            except Exception as ex:  # noqa: BLE001 - try the next mirror
                last = ex
        else:
            raise RuntimeError(f"image {n} could not be downloaded: {last}")
    (folder / f"{tid}.info.json").write_text(
        json.dumps(
            {
                "id": tid,
                "webpage_url": url.split("?")[0],
                "uploader": item.get("author", {}).get("uniqueId"),
                "description": item.get("desc"),
            },
            ensure_ascii=False,
            indent=2,
        ),
        "utf-8",
    )
    try:  # the sound of photo posts is often just music; without it, OCR is enough
        import yt_dlp

        with yt_dlp.YoutubeDL(_ytdlp_options(folder, outtmpl=str(folder / "sound.%(ext)s"), format="audio")) as ydl:
            ydl.download([video_url])
    except Exception:  # noqa: BLE001
        pass
    return folder


# ---------------------------------------------------------------- overview


def slides_name(folder: Path) -> str:
    """What a slide set is called when it has no caption: how many images, and the first one. "" without images."""
    images = sorted(f.name for f in folder.iterdir() if f.suffix.lower() in IMAGE)
    if len(images) > 1:
        return f"Slide set · {len(images)} images ({images[0]} …)"
    return images[0] if images else ""


def title(j: Job) -> str:
    """First line of the caption from the result or the yt-dlp info, else empty."""
    candidates = []
    if j.result:
        candidates.append(Path(j.result).with_suffix(".json"))
    if j.media:
        m = Path(j.media)
        candidates += sorted(m.glob("*.info.json")) if m.is_dir() else [m.with_suffix(".info.json")]
    for c in candidates:
        try:
            d = json.loads(c.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            continue
        meta = d.get("meta") if isinstance(d.get("meta"), dict) else {}
        text = meta.get("description") or d.get("description") or d.get("title") or meta.get("title") or ""
        text = text.strip() if isinstance(text, str) else ""
        if text:
            line = re.sub(r"\s+#\S+", "", text.splitlines()[0]).strip()
            return line[:110] + ("…" if len(line) > 110 else "")
    return ""


_HEADINGS = (
    ("running", "Running"),
    ("failed", "Failed"),
    ("pending", "Waiting"),
    ("done", "Done"),
    ("duplicate", "Duplicates"),
)


def status_markdown(q: Queue, name: str = "Queue") -> str:
    z = q.counts()
    total = sum(z.values())
    md = [
        f"## {name}",
        "",
        f"{z['done']} of {total} done, {z['running']} running, {z['pending']} waiting, "
        f"{z['failed']} failed, {z['duplicate']} duplicates.",
        "",
    ]

    def line(j: Job, with_result: bool = False) -> str:
        t = title(j)
        parts = [f"[{j.id}]", f"<{j.input}>"]
        if t:
            parts.append(f"– {t}")
        if with_result and j.result:
            parts.append(f"(`{Path(j.result).name}`)")
        return "- " + " ".join(parts)

    for state, heading in _HEADINGS:
        items = q.jobs(state)
        if not items:
            continue
        md += [f"### {heading} ({len(items)})", ""]
        if state == "done":
            items = list(reversed(items))  # newest first
        for j in items:
            md.append(line(j, with_result=state == "done"))
            if state == "failed" and j.error:
                md.append(f"  - {j.error}")
        md.append("")
    return "\n".join(md)


def write_status(q: Queue, file: Path, name: str = "Queue") -> None:
    now = time.strftime("%Y-%m-%d %H:%M")
    content = f"# {name}\n\nAs of: {now}\n\n" + status_markdown(q, name).split("\n", 2)[2]
    tmp = file.with_suffix(".tmp")
    tmp.write_text(content, "utf-8")
    tmp.replace(file)


# ---------------------------------------------------------------- worker


def _source_info(source: Path) -> dict:
    """The yt-dlp (or photo post) info next to a download, {} when there is none."""
    infos = sorted(source.glob("*.info.json")) if source.is_dir() else [source.with_suffix(".info.json")]
    for info in infos:
        if info.exists():
            try:
                d = json.loads(info.read_text("utf-8"))
            except Exception:  # noqa: BLE001
                return {}
            return d if isinstance(d, dict) else {}
    return {}


def _description(source: Path) -> str | None:
    return _source_info(source).get("description") or None


def _channel(info: dict) -> str | None:
    """Who posted it, as a handle where there is one (TikTok: uniqueId, YouTube: @handle)."""
    handle = info.get("uploader_id")
    if isinstance(handle, str) and handle.startswith("@"):  # YouTube: uploader is the display name
        return handle[1:].strip() or None
    for k in ("uploader", "channel", "uploader_id"):  # TikTok: uploader is the handle, uploader_id a number
        v = info.get(k)
        if isinstance(v, str) and v.strip() and not v.strip().isdigit():
            return v.strip().lstrip("@")
    return None


def _drop_media(media_root: Path, i: int) -> None:
    """Deletes the download of a finished job. Only unsaid's own media folder is touched."""
    if os.environ.get("UNSAID_KEEP_MEDIA") == "1":
        return
    folder = (media_root / str(i)).resolve()
    if folder.is_relative_to(media_root.resolve()) and folder.is_dir():
        shutil.rmtree(folder, ignore_errors=True)


def drop_upload(source: Path) -> None:
    """Deletes a file or slide set that was added in the web UI, and its upload folder once that is empty.

    Files anywhere else belong to the user and are never touched."""
    uploads, own = upload_dir().resolve(), source.resolve()
    if own == uploads or not own.is_relative_to(uploads):
        return
    if own.is_dir():
        shutil.rmtree(own, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):  # gone, or locked by another program
            own.unlink()
    if own.parent != uploads:
        with contextlib.suppress(OSError):  # not empty yet, or already gone
            own.parent.rmdir()


def work(q: Queue, out: Path, watch: bool = False, pause: float = 5.0, status_file: Path | None = None, **kw) -> int:
    """Processes pending jobs. Returns the number finished."""
    from .cli import summary, write_result
    from .core import SpeechNotRead, read

    media_root = home() / "media"
    out.mkdir(parents=True, exist_ok=True)
    for i in q.give_up():
        _drop_media(media_root, i)
        print(f"[{i}] given up: the worker was killed {MAX_ATTEMPTS} times while reading it", file=sys.stderr)
    if n := q.recover():
        print(f"{n} interrupted jobs reopened", file=sys.stderr)
    finished = 0
    while True:
        if status_file:
            write_status(q, status_file)
        j = q.next()
        if j is None:
            wait = q.next_in()  # a failed job may be waiting for its next attempt
            if wait is None and not watch:
                return finished
            time.sleep(pause if wait is None else min(pause, wait))
            continue
        print(f"[{j.id}] {j.input}", file=sys.stderr, flush=True)
        is_link = j.input.startswith(("http://", "https://"))
        source = None
        try:
            if is_link:
                if j.media and Path(j.media).exists():
                    q.claim_again(j.id)
                    source = Path(j.media)
                else:
                    claim = functools.partial(q.remember_key, j.id)
                    source, _key = download(j.input, media_root / str(j.id), claim=claim)
                q.update(j.id, media=str(source))
            else:
                source = Path(j.input)
                if not source.exists():
                    raise FileNotFoundError(source)
            # A failed speech recognition (often the model download) is a failed attempt. Only the last attempt
            # keeps the screen texts without it.
            r = read(source, need_speech=j.attempts < MAX_ATTEMPTS, **kw)
            info = _source_info(source)
            if text := info.get("description"):
                r.meta["description"] = text  # the caption is often the most complete source for tool lists
            if channel := _channel(info):
                r.meta["channel"] = channel
            if source.is_dir() and not is_link:
                r.meta["title"] = slides_name(source)  # the images may be gone afterwards
            name = write_result(out, source, r, source_url=j.input if is_link else None)
            q.update(j.id, state="done", result=str(out / f"{name}.md"), error=None)
            if is_link:
                _drop_media(media_root, j.id)  # the caption is kept in the result
                q.update(j.id, media=None)
            elif "transcript_error" not in r.meta and os.environ.get("UNSAID_KEEP_MEDIA") != "1":
                drop_upload(source)  # without its speech it is needed again (see read_again)
            finished += 1
            print(f"    done: {name}.md ({summary(r)})", file=sys.stderr)
        except Duplicate as ex:
            q.mark_duplicate(j.id, str(ex))
            _drop_media(media_root, j.id)
            print("    already queued (other link, same content), nothing downloaded", file=sys.stderr)
        except KeyboardInterrupt:
            if q.get(j.id).state == "running":
                q.update(j.id, state="pending", attempts=j.attempts - 1)  # stopped on purpose: does not count
            raise
        except UnsafeURL as ex:
            # Not worth retrying: the link itself is refused
            q.fail(j.id, f"Refused: {ex}")
            _drop_media(media_root, j.id)
            print(f"    refused: {ex}", file=sys.stderr)
        except PDFError as ex:
            # Broken, password-protected or too slow: the same file fails the same way again
            q.fail(j.id, f"PDF: {ex}")
            _drop_media(media_root, j.id)
            print(f"    PDF not read: {ex}", file=sys.stderr)
        except Exception as ex:  # noqa: BLE001
            if is_link and source is None and looks_offline(ex) and not online():
                q.offline(j.id, f"No network: {ex}")
                print(f"    no network, trying again in {OFFLINE_WAIT} s: {ex}", file=sys.stderr)
                continue
            speech = isinstance(ex, SpeechNotRead)
            error = f"Speech not read: {ex}" if speech else f"{type(ex).__name__}: {ex}"
            print(f"    error ({j.attempts}/{MAX_ATTEMPTS}): {ex}", file=sys.stderr)
            if j.attempts >= MAX_ATTEMPTS:
                q.fail(j.id, error)
                if q.get(j.id).state == "done":  # an older result stays (read_again), so the download can go
                    _drop_media(media_root, j.id)
            else:
                q.update(j.id, state="pending", error=error[:500])
                # Behind the others. A site or the model download may need a pause; otherwise there is nothing
                # to wait for with a local file
                q.postpone(j.id, RETRY_WAITS[j.attempts - 1] if is_link or speech else 0)


def _stop(_signum, _frame) -> None:
    raise KeyboardInterrupt


def main(argv: list[str] | None = None) -> int:
    from .cli import add_model_args

    ap = argparse.ArgumentParser(prog="unsaid-queue", description="Collect links and process them one after another.")
    sub = ap.add_subparsers(dest="command", required=True)
    p_add = sub.add_parser("add", help="add links or files; '-' reads text with links from stdin")
    p_add.add_argument("inputs", nargs="+")
    p_status = sub.add_parser("status", help="show the state of the queue")
    p_status.add_argument("--md", type=Path, help="write the overview as Markdown to this file")
    p_run = sub.add_parser("run", help="process pending jobs")
    p_run.add_argument("--out", type=Path, default=Path("unsaid-results"))
    p_run.add_argument("--watch", action="store_true", help="keep waiting for new jobs afterwards")
    add_model_args(p_run)
    p_run.add_argument("--status-file", type=Path, help="Markdown overview, updated after every job")
    sub.add_parser("retry", help="reopen failed jobs")
    a = ap.parse_args(argv)
    q = Queue()

    if a.command == "add":
        inputs: list[str] = []
        for x in a.inputs:
            if x == "-":
                inputs += links_in_text(sys.stdin.read())
            elif x.startswith(("http://", "https://")):
                inputs += links_in_text(x)
            else:
                inputs.append(x)
        new, old = q.add(inputs)
        print(f"{new} new, {old} already queued")
    elif a.command == "status" and a.md:
        write_status(q, a.md)
        print(f"Overview written to {a.md}")
    elif a.command == "status":
        z = q.counts()
        print(", ".join(f"{k}: {v}" for k, v in z.items()))
        for x in q.jobs("failed"):
            print(f"  failed [{x.id}] {x.input}: {x.error}")
        for x in q.jobs("running"):
            print(f"  running [{x.id}] {x.input}")
    elif a.command == "run":
        # docker stop sends SIGTERM: finish like Ctrl+C, so the current job goes back to pending
        signal.signal(signal.SIGTERM, _stop)
        try:
            n = work(q, a.out, watch=a.watch, status_file=a.status_file, model=a.model, language=a.language, fps=a.fps)
        except KeyboardInterrupt:
            print("stopped; the current job will be picked up again on the next run", file=sys.stderr)
            return 130
        if a.status_file:
            write_status(q, a.status_file)
        print(f"{n} done. {q.counts()}")
    elif a.command == "retry":
        print(f"{q.retry()} reopened")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
