"""The official TikTok data archive ("Download your data"): the favorited videos in it.

TikTok lists "Favourite Videos" (Date, Video landing page link) under the full archive, not under
"Activity" alone. The archive comes as a ZIP with `user_data_tiktok.json` (JSON format) or a folder of
text files such as `Activity/Favorite Videos.txt` (TXT format). Key names have changed between
versions ("Favorite Videos" / "Favourite Videos", "FavoriteVideoList", "Link" / "VideoLink"), so the
parser looks for them by shape instead of by a fixed path.
"""

from __future__ import annotations

import json
import re
import zipfile
import zlib
from pathlib import Path
from urllib.parse import urlsplit

from . import Entry, Parsed

MAX_MEMBER = 300 * 1024 * 1024  # largest file read from the archive (the JSON with watch history can be big)
MAX_MEMBERS = 20_000
_TIKTOK_HOSTS = ("tiktok.com", "tiktokv.com")
_POST_ID = re.compile(r"/(video|photo|v)/(\d{8,25})(?:[/.?#]|$)")
_SHORT_HOSTS = ("vm.tiktok.com", "vt.tiktok.com")
_URL = re.compile(r"https?://[^\s<>\"')\]]+")
_LINK_KEYS = ("link", "videolink", "videolandingpagelink", "url")
_DATE_KEYS = ("date", "favoritedate", "favouritedate")


class NotAnArchive(ValueError):
    """The file is not a TikTok data archive or has no favorites in it."""


def _flat(key: str) -> str:
    return re.sub(r"[^a-z]", "", key.lower())


def _is_favorites_key(key: str) -> bool:
    k = _flat(key).replace("favourite", "favorite")
    return "favorite" in k and "video" in k


def normalize(link: str, date: str | None = None) -> Entry | None:
    """A TikTok link as an Entry, or None if it is no link to a TikTok post."""
    link = link.strip().rstrip(".,;:!?")
    parts = urlsplit(link)
    if parts.scheme not in ("http", "https") or parts.username or parts.password:
        return None
    host = (parts.hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in _TIKTOK_HOSTS):
        return None
    date = (date or "").strip()[:40] or None
    if m := _POST_ID.search(parts.path + "/"):
        kind, pid = m.groups()
        if kind == "photo":
            # The queue reads photo posts from their page (jobs._download_photos), which needs the /photo/ link
            user = re.search(r"/@([\w.-]+)/", parts.path)
            url = f"https://www.tiktok.com/@{user.group(1) if user else '_'}/photo/{pid}"
            creator = user.group(1) if user else None
            return Entry(url, f"tiktok:{pid}", external_id=pid, post_type="photo", favorited_at=date, creator=creator)
        # yt-dlp reads tiktok.com/@/video/<id> without a user name; tiktokv.com/share links become this too
        user = re.search(r"/@([\w.-]+)/", parts.path)
        name = user.group(1) if user else ""
        url = f"https://www.tiktok.com/@{name}/video/{pid}"
        return Entry(url, f"tiktok:{pid}", external_id=pid, favorited_at=date, creator=name or None)
    if host in _SHORT_HOSTS and re.fullmatch(r"/[\w-]{4,20}/?", parts.path):
        url = f"https://{host}{parts.path.rstrip('/')}/"
        return Entry(url, f"tiktok-short:{url}", favorited_at=date)
    return None


def _walk(node, found: list[tuple[str, str | None]], inside: bool = False) -> None:
    if isinstance(node, dict):
        if inside:
            flat = {_flat(k): v for k, v in node.items()}
            link = next((flat[k] for k in _LINK_KEYS if isinstance(flat.get(k), str)), None)
            if link:
                date = next((flat[k] for k in _DATE_KEYS if isinstance(flat.get(k), str)), None)
                found.append((link, date))
                return
        for k, v in node.items():
            _walk(v, found, inside or _is_favorites_key(str(k)))
    elif isinstance(node, list):
        for item in node:
            _walk(item, found, inside)


_KEY = re.compile(rb'"([^"\\]{0,60}[Ff]avou?rite[^"\\]{0,60})"\s*:\s*')
_SECTION = 64 * 1024 * 1024  # most text decoded for one favorites list


def from_json(data: bytes | str) -> list[tuple[str, str | None]]:
    """Only the favorites sections are decoded, not the whole file: the archive's JSON also holds the
    watch history and can be hundreds of MB, more than the web container's memory as Python objects."""
    raw = data.encode("utf-8") if isinstance(data, str) else data
    found: list[tuple[str, str | None]] = []
    decoder = json.JSONDecoder()
    done_until = 0
    for m in _KEY.finditer(raw):
        if m.start() < done_until or not _is_favorites_key(m.group(1).decode("utf-8", "replace")):
            continue  # inside a section already read (FavoriteVideoList in Favorite Videos)
        window = raw[m.end() : m.end() + _SECTION].decode("utf-8", "ignore")
        try:
            value, used = decoder.raw_decode(window)
        except ValueError:
            continue
        _walk(value, found, inside=True)
        done_until = m.end() + len(window[:used].encode("utf-8"))
    if not found and raw.lstrip()[:1] not in (b"{", b"["):
        raise ValueError("not JSON")  # say so instead of "no favorites"
    return found


def from_txt(text: str) -> list[tuple[str, str | None]]:
    """The TXT export: blocks of "Date: …" and "Link: …" lines. Other text: every link in it."""
    found: list[tuple[str, str | None]] = []
    date: str | None = None
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        k = _flat(key) if sep else ""
        if k in _DATE_KEYS:
            date = value.strip()
        elif k in _LINK_KEYS and _URL.search(value):
            found.append((_URL.search(value).group(0), date))
            date = None
    if not found:
        found = [(u, None) for u in _URL.findall(text)]
    return found


def _read_zip(path: Path) -> list[tuple[str, str | None]]:
    with zipfile.ZipFile(path) as z:
        members = [i for i in z.infolist() if not i.is_dir()]
        if len(members) > MAX_MEMBERS:
            raise NotAnArchive("the ZIP has too many files for a TikTok archive")
        jsons = [i for i in members if i.filename.lower().endswith(".json")]
        txts = [i for i in members if i.filename.lower().endswith(".txt") and _is_favorites_key(Path(i.filename).stem)]
        found: list[tuple[str, str | None]] = []
        for info in jsons or txts:
            if info.file_size > MAX_MEMBER:
                raise NotAnArchive(f"{Path(info.filename).name} is larger than {MAX_MEMBER // 2**20} MB")
            with z.open(info) as f:
                data = f.read(MAX_MEMBER + 1)  # file_size can lie; never read more than the limit
            if len(data) > MAX_MEMBER:
                raise NotAnArchive(f"{Path(info.filename).name} is larger than {MAX_MEMBER // 2**20} MB")
            if info in jsons:
                try:
                    found += from_json(data.removeprefix(b"\xef\xbb\xbf"))
                except ValueError:
                    continue
            else:
                found += from_txt(data.decode("utf-8-sig", "replace"))
        return found


def parse(path: Path, name: str = "") -> Parsed:
    """Reads a TikTok archive: a ZIP, its JSON file or its "Favorite Videos.txt". Raises NotAnArchive."""
    name = (name or path.name).lower()
    if zipfile.is_zipfile(path):
        try:
            found = _read_zip(path)
        except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError, RuntimeError) as ex:
            # damaged, encrypted or with a compression Python cannot read
            raise NotAnArchive(f"the ZIP could not be read ({ex})") from ex
    else:
        if path.stat().st_size > MAX_MEMBER:
            raise NotAnArchive(f"the file is larger than {MAX_MEMBER // 2**20} MB")
        data = path.read_bytes().removeprefix(b"\xef\xbb\xbf")
        if name.endswith(".json") or data.lstrip().startswith((b"{", b"[")):
            try:
                found = from_json(data)
            except (ValueError, RecursionError) as ex:
                raise NotAnArchive("the JSON file could not be read") from ex
        else:
            found = from_txt(data.decode("utf-8", "replace"))
    if not found:
        raise NotAnArchive("no favorite videos found; export your data from TikTok as JSON or TXT")
    entries = [e for link, date in found if (e := normalize(link, date))]
    return Parsed(entries, skipped=len(found) - len(entries))
