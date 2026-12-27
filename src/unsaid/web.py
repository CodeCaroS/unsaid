"""Small web UI for the queue: drop in links, upload files, read the results.

    unsaid-web --host 127.0.0.1 --port 8080

The UI does not process anything itself. A second process, `unsaid-queue run --watch`, reads the
same SQLite file and does the work (in the Docker setup it is its own container).

Settings (environment variables):
    UNSAID_PASSWORD     when set, the UI asks for it (HTTP Basic auth, any user name)
    UNSAID_WEB_HOSTS    host names the UI answers to, comma-separated (default: localhost,127.0.0.1,[::1]);
                        "*" turns the check off. Protects against DNS rebinding.
    UNSAID_OUTPUT       folder with the results (default: $UNSAID_HOME/results)
    UNSAID_INBOX_TOKEN  turns on POST /api/inbox for a phone's share sheet (see inbox.py); off when empty
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import secrets
import shutil
import sys
import tempfile
import time
import zipfile
from collections.abc import Iterator
from functools import cache, lru_cache
from importlib import resources
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool
from starlette.middleware.gzip import GZipMiddleware

from . import __version__, inbox
from . import favorites as fav
from .core import AUDIO, IMAGE, PDF, VIDEO
from .importers import tiktok_export
from .jobs import STATES, Job, Queue, home, links_in_text, title
from .net import UnsafeURL, check_url
from .pdf import looks_like_pdf

ALLOWED_TYPES = VIDEO | IMAGE | AUDIO | PDF
MAX_FILE = 1024 * 1024 * 1024  # 1 GB per file
MAX_FILES = 200  # per upload
MAX_LINKS = 1000  # per submission
MAX_ARCHIVE = 300 * 1024 * 1024  # a TikTok data archive (without videos it is far smaller)
MAX_BODY = 2 * 1024 * 1024  # every other request: links as text, lists of ids
UPLOADS = ("/api/files", "/api/favorites/import")
DISK_RESERVE = 512 * 1024 * 1024  # stays free, so the queue's database can always be written
ETA_JOBS = 200  # the time left is estimated from this many finished jobs
MIN_PASSWORD = 15  # NIST SP 800-63B-4, for a password that is the only factor
BROWSER_COOKIE = "unsaid-browser"


def output_dir() -> Path:
    p = Path(os.environ.get("UNSAID_OUTPUT", home() / "results"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def upload_dir() -> Path:
    p = home() / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


def temp_dir() -> Path:
    """Uploads while they arrive and ZIPs while they are built. Not /tmp: in Docker that is memory, and small."""
    p = home() / "tmp"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _clear_old_temp_files() -> None:
    """What a killed process left behind. Newer files may belong to another running unsaid-web."""
    for p in temp_dir().iterdir():
        if p.is_file() and time.time() - p.stat().st_mtime > 24 * 3600:
            p.unlink(missing_ok=True)


_info_cache: dict[tuple, dict] = {}


_TAG = re.compile(r"(?<![\w&])#(\w[\w.-]*\w|\w)", re.UNICODE)


def tags_in(text: str) -> list[str]:
    """Hashtags of a caption, lower case, each once, in order."""
    seen: dict[str, None] = {}
    for t in _TAG.findall(text or ""):
        seen.setdefault(t.lower(), None)
    return list(seen)


def channel_of(meta: dict, url: str | None) -> str:
    """The channel a result came from: saved by the worker, else the @name in the link, else the site."""
    if isinstance(meta.get("channel"), str) and meta["channel"].strip():
        return meta["channel"].strip()
    if url:
        if m := re.search(r"/@([\w.-]+)", url):
            return m.group(1)
        host = re.sub(r"^www\.", "", url.split("://", 1)[-1].split("/", 1)[0].lower())
        return host or "Own files"
    return "Own files"


def _read(j: Job) -> dict:
    """What the library and the queue need from a finished job's result JSON."""
    channel = channel_of({}, _url(j))
    empty = {
        "finds": [],
        "seconds": None,
        "channel": channel,
        "tags": [],
        "kind": None,
        "duration": None,
        "pages": None,
        "speech_error": None,
    }
    if not j.result:
        return empty
    try:
        d = json.loads(Path(j.result).with_suffix(".json").read_text("utf-8"))
    except (OSError, ValueError):
        return empty
    first: dict[str, dict] = {}
    for s in d.get("screen_texts", []):
        first.setdefault(s.get("text"), s)
    finds = [
        {"text": t, "kind": first.get(t, {}).get("kind", "text"), "t": first.get(t, {}).get("start")}
        for t in d.get("only_on_screen", [])
    ]
    meta = d.get("meta", {}) if isinstance(d.get("meta"), dict) else {}
    seconds = meta.get("seconds")
    duration = d.get("duration")
    return {
        "finds": finds,
        "seconds": seconds if isinstance(seconds, int | float) else None,
        "channel": channel_of(meta, meta.get("url") or _url(j)),
        "tags": tags_in(meta.get("description") or ""),
        "kind": d.get("kind"),
        "duration": duration if isinstance(duration, int | float) else None,
        "pages": meta.get("page_count") if isinstance(meta.get("page_count"), int) else None,
        # Speech recognition failed: the finds are texts on screen, and nobody knows whether they were said
        "speech_error": str(meta["transcript_error"]) if meta.get("transcript_error") else None,
    }


def _url(j: Job) -> str | None:
    return j.input if j.input.startswith(("http://", "https://")) else None


def _estimate(q: Queue, counts: dict[str, int]) -> int | None:
    """Seconds until the queue is empty, from the real processing times of the last finished jobs (None if unknown)."""
    left = counts["pending"] + counts["running"]
    times = [t for j in q.latest_done(ETA_JOBS) if (t := _info(j)["seconds"])] if left else []
    if not times:
        return None
    return round(sum(times) / len(times) * left)


def _info_key(j: Job) -> tuple:
    return (j.id, j.state, j.media, j.result)


def _info(j: Job) -> dict:
    """Title and finds of a job, read from disk once per state."""
    k = _info_key(j)
    if k not in _info_cache:
        if len(_info_cache) > 10_000:
            _info_cache.clear()
        _info_cache[k] = {"title": title(j), **_read(j), "thumb": _has_file(j, ".jpg")}
    return _info_cache[k]


def _safe_name(name: str) -> str:
    stem = Path((name or "file").replace("\\", "/")).name
    stem = re.sub(r"[^\w.\- ]", "_", stem).strip(" .") or "file"
    return stem[:120]


def _display(entry: str) -> str:
    """Links as they are; local paths only by name, slide folders as a short summary."""
    if entry.startswith(("http://", "https://")):
        return entry
    p = Path(entry)
    if p.is_dir():
        images = sorted(f.name for f in p.iterdir() if f.suffix.lower() in IMAGE)
        if images:
            return f"Slide set · {len(images)} images ({images[0]} …)" if len(images) > 1 else images[0]
    return p.name


def _delete_job_files(j: Job) -> None:
    """Removes what unsaid itself stored for a job: its upload and its download. Results stay."""
    uploads, media = upload_dir().resolve(), (home() / "media" / str(j.id)).resolve()
    own = Path(j.input).resolve() if not j.input.startswith(("http://", "https://")) else None
    for p in (own, media):
        if p is None or not p.exists():
            continue
        if p == media or p.is_relative_to(uploads):
            if p.is_dir():
                shutil.rmtree(p, ignore_errors=True)
            else:
                p.unlink(missing_ok=True)
    if own and own.parent != uploads and own.parent.is_relative_to(uploads) and not any(own.parent.iterdir()):
        own.parent.rmdir()  # the upload folder is empty now


def _result_file(j: Job, ext: str) -> Path:
    if not j.result:
        raise HTTPException(404, "No result yet")
    p = Path(j.result).with_suffix(ext).resolve()
    if not p.is_relative_to(output_dir().resolve()) or not p.is_file():
        raise HTTPException(404, "Result file not found")
    return p


def _has_file(j: Job, ext: str) -> bool:
    try:
        _result_file(j, ext)
    except HTTPException:
        return False
    return True


def _escape(s: str) -> str:
    return (
        s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")
    )


_ESCAPED = re.compile(r"^(\s*)(?:\\(#{1,6}|[>*+-])|(\d+)\\([.)]))")


def _unescape(line: str) -> str:
    """Undoes output.plain(): the escaped marker at the start of a line is shown as written."""
    return _ESCAPED.sub(lambda m: m.group(1) + (m.group(2) or f"{m.group(3)}{m.group(4)}"), line)


_LINK_RE = re.compile(r"(https?://[^\s<>&]+)")


def _inline(text: str) -> str:
    t = _escape(text)
    t = re.sub(r"`([^`]+)`", r"<code>\1</code>", t)
    t = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", t)
    return _LINK_RE.sub(r'<a href="\1" rel="noopener noreferrer" target="_blank">\1</a>', t)


_HASHTAG_HTML = re.compile(r"(?<![^\s(>])#(\w[\w.-]*\w|\w)")  # after a space, "(" or a tag: never in a URL


_HTML_LINK = re.compile(r"(<a [^>]*>.*?</a>)")


def _hashtag_links(html: str) -> str:
    """Links #tags to the library filter, but only in plain text: never inside a link already made (a URL
    with "(#x" in it would otherwise get a second link written into its href)."""
    parts = _HTML_LINK.split(html)
    for n in range(0, len(parts), 2):  # even parts are text, odd parts are links
        parts[n] = _HASHTAG_HTML.sub(
            lambda m: f'<a class="hashtag" href="/?tag={m.group(1).lower()}">#{m.group(1)}</a>', parts[n]
        )
    return "".join(parts)


def _short_url(url: str) -> str:
    rest = re.sub(r"^https?://(www\.)?", "", url)
    return rest if len(rest) <= 48 else rest[:45] + "…"


def render_markdown(md: str, title: str = "") -> str:
    """The small Markdown subset that to_markdown() writes. Every line is escaped before formatting.

    With a title (the caption's first line), the file name moves below it as small print."""
    html: list[str] = []
    section, in_list, in_page = "", False, False
    for line in md.splitlines():
        if in_page and (not line.strip() or line.startswith(("#", "> "))):
            html.append("</p>")
            in_page = False
        if line.startswith("# ") and title and not html:
            html.append(f'<h1>{_escape(title)}</h1><p class="file quiet">{_escape(line[2:])}</p>')
            continue
        if line.startswith("Source: http") and " " not in line[8:].strip() and not section:
            url = line[8:].strip()
            html.append(
                f'<p class="source"><a href="{_escape(url)}" rel="noopener noreferrer" target="_blank">'
                f'Open original</a> <span class="quiet">{_escape(_short_url(url))}</span></p>'
            )
            continue
        if line.startswith("- "):
            if not in_list:
                html.append('<ul class="only">' if section == "only on screen" else "<ul>")
                in_list = True
            item = _inline(line[2:])
            only = section == "only on screen"
            html.append(f'<li><mark class="jn-mark">{item}</mark></li>' if only else f"<li>{item}</li>")
            continue
        if in_list:
            html.append("</ul>")
            in_list = False
        if line.startswith("## "):
            section = line[3:].strip().lower()
            html.append(f"<h2>{_inline(line[3:])}</h2>")
        elif line.startswith("### "):
            html.append(f"<h3>{_inline(line[4:])}</h3>")  # a PDF page; never changes the section
        elif line.strip() and section == "pages" and not line.startswith("> "):
            # A PDF breaks lines where the page did: keep them, but as one paragraph
            text = _inline(_unescape(line))
            html.append(f"<br>{text}" if in_page else f"<p>{text}")
            in_page = True
        elif line.startswith("# "):
            html.append(f"<h1>{_inline(line[2:])}</h1>")
        elif line.startswith("> "):
            html.append(f'<p class="err">{_inline(line[2:])}</p>')
        elif line.strip() and section == "description":
            text = _hashtag_links(_inline(_unescape(line)))
            html.append(f"<p>{text}</p>")
        elif line.strip():
            html.append(f"<p>{_inline(_unescape(line))}</p>")
    if in_list:
        html.append("</ul>")
    if in_page:
        html.append("</p>")
    return "\n".join(html)


# A fixed shape, so a path can never leave the vendored folder or name another kind of file
_JOINERY_FILE = re.compile(r"(?:css(?:/components)?/[a-z0-9-]+\.(css)|behaviors/[a-z0-9-]+\.js)")


@cache  # only names from the package, and they never change while it runs
def _asset(name: str) -> str:
    return resources.files("unsaid").joinpath("static", name).read_text("utf-8")


_CSS_IMPORT = re.compile(r'^@import "\./([a-z0-9/-]+\.css)";$', re.MULTILINE)


@lru_cache(maxsize=1)
def _joinery_css() -> str:
    """joinery.css only imports about 50 small files. Sent as one, the page needs one request instead of 50."""
    return _CSS_IMPORT.sub(lambda m: _asset(f"joinery/css/{m.group(1)}"), _asset("joinery/css/joinery.css"))


def _etag(content: bytes) -> str:
    return f'W/"{hashlib.sha256(content).hexdigest()[:32]}"'  # weak: the same content, compressed or not


def _revalidated(request: Request, response: Response, etag: str) -> Response:
    """Lets the browser keep a response, but ask each time whether it is still current: 304 without a body if so."""
    headers = {"ETag": etag, "Cache-Control": "private, no-cache"}
    known = [t.strip().removeprefix("W/") for t in request.headers.get("if-none-match", "").split(",")]
    if etag.removeprefix("W/") in known:
        return Response(status_code=304, headers=headers)
    response.headers.update(headers)
    return response


def _static(request: Request, body: str, media_type: str) -> Response:
    response = Response(body, media_type=media_type)
    return _revalidated(request, response, _etag(response.body))


class Links(BaseModel):
    text: str = Field(max_length=200_000)


class FavoriteIds(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=5000)


FAVORITE_FILTERS = ("", "latest", *fav.STATUSES)


def _favorite_items(q: Queue, store: fav.Favorites) -> list[dict]:
    """Every favorite with its queue status, and channel and title from the library once processed."""
    jobs_by_key = store.jobs_by_key()
    latest = store.imports(1)
    latest_id = latest[0].id if latest else None
    done = {j.id: j for j in q.jobs("done")}  # one query, not one per favorite
    items = []
    for f in store.all():
        status, job_id = fav.status_of(f, jobs_by_key)
        creator, title_ = f.creator, f.caption
        if status == "processed" and (j := done.get(job_id)):
            info = _info(j)
            creator = creator or info["channel"]
            title_ = title_ or info["title"]
        if not creator and (m := re.search(r"/@([\w.-]+)/", f.url)) and m.group(1) != "_":
            creator = m.group(1)
        items.append(
            {
                **fav.as_dict(f),
                "creator": creator,
                "caption": title_,
                "status": status,
                "job": job_id,
                "latest": f.import_id == latest_id,
            }
        )
    return items


def _filter_favorites(items: list[dict], text: str, status: str) -> list[dict]:
    if status == "latest":
        items = [x for x in items if x["latest"]]
    elif status:
        items = [x for x in items if x["status"] == status]
    words = text.lower().split()
    if words:
        hay = lambda x: " ".join(str(x.get(k) or "") for k in ("url", "creator", "caption", "favorited_at")).lower()  # noqa: E731
        items = [x for x in items if all(w in hay(x) for w in words)]
    return items


# ---------------------------------------------------------------- protection

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
        "connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'; "
        "require-trusted-types-for 'script'; trusted-types 'none'"  # text can never become HTML in a script
    ),
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


def _allowed_hosts() -> list[str] | None:
    raw = os.environ.get("UNSAID_WEB_HOSTS", "localhost,127.0.0.1,[::1]")
    hosts = [h.strip().lower() for h in raw.split(",") if h.strip()]
    return None if "*" in hosts else hosts


def _host_only(host: str) -> str:
    host = host.lower()
    if host.startswith("["):
        return host.split("]")[0] + "]"
    return host.rsplit(":", 1)[0] if host.count(":") == 1 else host


def _check_auth(request: Request, password: str) -> bool:
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("basic "):
        return False
    try:
        _user, _, given = base64.b64decode(header[6:]).decode("utf-8").partition(":")
    except Exception:  # noqa: BLE001
        return False
    return secrets.compare_digest(given.encode(), password.encode())


def _setup_warnings(password: str | None, hosts: list[str] | None) -> list[str]:
    """Settings that open the UI wider than its protection allows."""
    found = []
    if not password and (hosts is None or set(hosts) - {"localhost", "127.0.0.1", "[::1]"}):
        found.append("UNSAID_WEB_HOSTS allows other host names, but there is no UNSAID_PASSWORD: set one")
    if password and len(password) < MIN_PASSWORD:
        found.append(f"UNSAID_PASSWORD is shorter than {MIN_PASSWORD} characters: use a few random words")
    return found


def _too_large(request: Request) -> Response | None:
    """Refuses a body by its declared size, before anything of it is read. The server cuts a longer body off."""
    if "transfer-encoding" in request.headers:
        return JSONResponse({"detail": "Send the request with a Content-Length"}, status_code=411)
    try:
        size = int(request.headers.get("content-length") or 0)
    except ValueError:
        return JSONResponse({"detail": "Bad Content-Length"}, status_code=400)
    path = request.url.path
    if path not in UPLOADS:
        return JSONResponse({"detail": "Too large"}, status_code=413) if size > MAX_BODY else None
    if path == "/api/favorites/import" and size > MAX_ARCHIVE + MAX_BODY:
        return JSONResponse({"detail": "The archive is larger than 300 MB"}, status_code=413)
    # An upload is on the disk twice for a moment: as it arrives, and in its folder
    if size > MAX_BODY and size * 2 + DISK_RESERVE > shutil.disk_usage(temp_dir()).free:
        return JSONResponse({"detail": "Not enough free disk space for this upload"}, status_code=507)
    return None


def _inbox_error(status: int, text: str) -> JSONResponse:
    """Errors of the inbox carry `message` too, so the phone's notification shows why a share failed."""
    return JSONResponse({"detail": text, "message": f"unsaid: {text}"}, status_code=status)


def app() -> FastAPI:
    api = FastAPI(title="unsaid", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    password = os.environ.get("UNSAID_PASSWORD") or None
    hosts = _allowed_hosts()
    inbox_token = inbox.token()
    inbox_failures = inbox.RateLimit(20, 600)  # wrong tokens: then the inbox pauses for a while
    inbox_shares = inbox.RateLimit(30, 60)
    wrong_passwords = inbox.RateLimit(10, 60)
    # Given to a browser once it sent the right password. It does not replace the password; it only keeps
    # that browser signed in while someone else guesses and the limit refuses everybody new.
    known_browser = secrets.token_urlsafe(32)
    for w in _setup_warnings(password, hosts):
        print(f"unsaid: {w}", file=sys.stderr)

    def _is_known(request: Request) -> bool:
        return secrets.compare_digest(request.cookies.get(BROWSER_COOKIE, "").encode(), known_browser.encode())

    def _password_gate(request: Request) -> Response | None:
        challenge = {"WWW-Authenticate": 'Basic realm="unsaid", charset="UTF-8"'}
        if not request.headers.get("authorization"):
            return Response("Password required", status_code=401, headers=challenge)
        if wrong_passwords.full() and not _is_known(request):
            # Also for the right password: otherwise the answer would still tell a guesser when it is right
            text = "Too many wrong passwords, try again in a minute"
            return Response(text, status_code=429, headers={"Retry-After": "60"})
        if not _check_auth(request, password):
            wrong_passwords.hit()
            return Response("Password required", status_code=401, headers=challenge)
        request.state.signed_in = True
        return None

    def _inbox_gate(request: Request) -> Response | None:
        """The inbox's own door: its token stands in for the password and the page header."""
        if inbox_token is None:
            return _inbox_error(404, "Not Found")
        if request.method != "POST":
            return _inbox_error(405, "Method Not Allowed")
        header = request.headers.get("authorization", "")
        if not header:
            # Not counted: any website can send this (a simple cross-site POST), and it must not pause the inbox.
            # A website cannot add an Authorization header without a CORS preflight, which unsaid never answers.
            return _inbox_error(401, "Missing token")
        if inbox_failures.full():
            return _inbox_error(429, "Too many wrong tokens, try again in 10 minutes")
        if not inbox.token_ok(header, inbox_token):
            inbox_failures.hit()
            return _inbox_error(401, "Wrong token")
        if not inbox_shares.hit():
            return _inbox_error(429, "More than 30 shares in a minute, try again shortly")
        return None

    api.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)

    def _refusal(request: Request) -> Response | None:
        """Every check before a request reaches its route. None lets it through."""
        # 1. Only answer to known host names (blocks DNS rebinding from other websites)
        if hosts is not None and _host_only(request.headers.get("host", "")) not in hosts:
            return JSONResponse({"detail": "Unknown host. Set UNSAID_WEB_HOSTS to allow it."}, status_code=421)
        if request.url.path in ("/api/inbox", "/api/inbox/"):
            return _inbox_gate(request)
        # 2. Optional password
        if password and request.url.path != "/health" and (refused := _password_gate(request)):
            return refused
        # 3. Changes only from this page: other websites cannot send the custom header without CORS,
        #    and unsaid never answers CORS requests
        #    (the inbox needs its token instead, which other websites cannot send either)
        if request.method not in ("GET", "HEAD"):
            origin = request.headers.get("origin")
            if request.headers.get("x-unsaid") != "1" or (
                origin and _host_only(origin.split("://", 1)[-1]) != _host_only(request.headers.get("host", ""))
            ):
                return JSONResponse({"detail": "Cross-site request refused"}, status_code=403)
            # 4. Nothing larger than its route takes
            return _too_large(request)
        return None

    @api.middleware("http")
    async def guard(request: Request, call_next):
        refused = _refusal(request)
        response = refused or await call_next(request)
        for k, v in SECURITY_HEADERS.items():
            response.headers.setdefault(k, v)
        if refused or request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        # Only after the gate: on a path without it, the cookie would tell a guesser when the password is right
        if getattr(request.state, "signed_in", False) and not _is_known(request):
            https = request.url.scheme == "https"
            response.set_cookie(BROWSER_COOKIE, known_browser, httponly=True, samesite="strict", secure=https)
        return response

    def queue() -> Iterator[Queue]:
        with Queue() as q:  # one connection per request, closed afterwards
            yield q

    def job(i: int, q: Queue = Depends(queue)) -> Job:
        j = q.get(i)
        if j is None:
            raise HTTPException(404, "Job not found")
        return j

    @api.get("/", response_class=HTMLResponse)
    def start(request: Request):
        return _static(request, _asset("index.html"), "text/html; charset=utf-8")

    @api.get("/library")
    @api.get("/found")
    def old_pages(request: Request):
        """Queue and library are one page now; old bookmarks (with their filters) land there."""
        query = request.url.query
        return RedirectResponse("/" + (f"?{query}" if query else ""), status_code=301)

    @api.get("/favorites", response_class=HTMLResponse)
    def favorites_page(request: Request):
        return _static(request, _asset("favorites.html"), "text/html; charset=utf-8")

    @api.get("/{name}.js")
    def script(name: str, request: Request):
        if name not in ("app", "library", "result", "ui", "favorites"):
            raise HTTPException(404)
        return _static(request, _asset(f"{name}.js"), "text/javascript; charset=utf-8")

    @api.get("/joinery/{path:path}")
    def joinery(path: str, request: Request):
        """The vendored joinery core (scripts/vendor-joinery.sh): its CSS and behaviors, nothing else."""
        m = _JOINERY_FILE.fullmatch(path)
        if not m:
            raise HTTPException(404)
        try:
            body = _joinery_css() if path == "css/joinery.css" else _asset(f"joinery/{path}")
        except FileNotFoundError:
            raise HTTPException(404) from None
        media = "text/css" if m.group(1) else "text/javascript"
        return _static(request, body, f"{media}; charset=utf-8")

    @api.get("/app.css")
    def app_css(request: Request):
        return _static(request, _asset("app.css"), "text/css; charset=utf-8")

    @api.get("/logo.svg")
    def logo(request: Request):
        return _static(request, _asset("logo.svg"), "image/svg+xml")

    @api.get("/api/status")
    def status(q: Queue = Depends(queue)):
        """What the page asks for every few seconds: the counts, and every job that is not finished.
        The finished ones are in /api/library."""
        counts = q.counts()
        items = [
            {
                "id": j.id,
                "input": _display(j.input),
                "state": j.state,
                "attempts": j.attempts,
                "error": j.error,
                "title": _info(j)["title"],
                "again": bool(j.result),
            }
            for j in q.unfinished()
        ]
        return {"counts": counts, "jobs": items, "eta": _estimate(q, counts), "version": __version__}

    @api.get("/api/library")
    def library(request: Request, q: Queue = Depends(queue)):
        """Every finished job with what the grid shows and filters by, newest first."""
        items = []
        for j in reversed(q.jobs("done")):
            info = _info(j)
            items.append(
                {
                    "id": j.id,
                    "title": info["title"] or _display(j.input),
                    "url": _url(j),
                    "channel": info["channel"],
                    "tags": info["tags"],
                    "kind": info["kind"],
                    "duration": info["duration"],
                    "pages": info["pages"],
                    "finds": info["finds"],
                    "thumb": info["thumb"],
                    "speech_error": info["speech_error"],
                    "error": j.error,  # why reading it again failed
                }
            )
        response = JSONResponse({"items": items})
        return _revalidated(request, response, _etag(response.body))

    @api.post("/api/links")
    def add_links(body: Links, q: Queue = Depends(queue)):
        found = links_in_text(body.text)
        if not found:
            raise HTTPException(400, "No links found in the text")
        if len(found) > MAX_LINKS:
            raise HTTPException(413, f"At most {MAX_LINKS} links at once")
        new, old = q.add(found)
        return {"new": new, "already_queued": old}

    @api.post("/api/inbox", status_code=202)
    @api.post("/api/inbox/", status_code=202, include_in_schema=False)
    async def inbox_add(request: Request):
        """A link shared from the phone (token checked in guard): checked like a download, then queued."""
        try:
            declared = int(request.headers.get("content-length") or 0)
        except ValueError:
            return _inbox_error(400, "Bad Content-Length")
        if declared > inbox.MAX_BODY:
            return _inbox_error(413, "Too large: send only the link")
        body = b""
        async for chunk in request.stream():
            body += chunk
            if len(body) > inbox.MAX_BODY:
                return _inbox_error(413, "Too large: send only the link")
        found = inbox.links_from(body, request.headers.get("content-type", ""))
        if not found:
            return _inbox_error(400, "No link found in what was shared")
        if len(found) > inbox.MAX_LINKS:
            return _inbox_error(413, f"At most {inbox.MAX_LINKS} links at once")
        for url in found:
            try:
                await run_in_threadpool(check_url, url)
            except UnsafeURL as ex:
                if str(ex).startswith("cannot resolve"):
                    continue  # DNS is down for a moment: queue it, the worker checks again before downloading
                return _inbox_error(400, f"Refused: {ex}")
        with Queue() as q:
            new, old = q.add(found)
        if new:
            message = "Added to the unsaid queue" if new == 1 else f"Added {new} links to the unsaid queue"
        else:
            message = "Already in the unsaid queue"
        return {"new": new, "already_queued": old, "message": message}

    @api.post("/api/files")
    async def upload(files: list[UploadFile] = File(...), as_slides: bool = False, q: Queue = Depends(queue)):
        if len(files) > MAX_FILES:
            raise HTTPException(413, f"At most {MAX_FILES} files at once")
        suffixes = [Path(_safe_name(f.filename or "")).suffix.lower() for f in files]
        for f, ext in zip(files, suffixes, strict=True):
            if ext not in ALLOWED_TYPES:
                raise HTTPException(415, f"{_safe_name(f.filename or '')}: only images, videos, audio or PDFs")
        if as_slides and (any(e in VIDEO | PDF for e in suffixes) or not any(e in IMAGE for e in suffixes)):
            raise HTTPException(400, "A slide set is images plus at most one audio file, without videos or PDFs")
        if as_slides and sum(e in AUDIO for e in suffixes) > 1:
            raise HTTPException(400, "A slide set can have only one audio file")
        folder = upload_dir() / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(4)}"
        folder.mkdir(parents=True)
        saved: list[Path] = []
        try:
            for f in files:
                name = _safe_name(f.filename or "")
                target = folder / name
                n = 1
                while target.exists():  # two files with the same name
                    target = folder / f"{Path(name).stem}-{n}{Path(name).suffix}"
                    n += 1
                size = 0
                with target.open("xb") as out:
                    while chunk := await f.read(1024 * 1024):
                        if size == 0 and target.suffix.lower() in PDF and not looks_like_pdf(chunk):
                            raise HTTPException(415, f"{name}: not a PDF, only named like one")
                        size += len(chunk)
                        if size > MAX_FILE:
                            raise HTTPException(413, f"{name}: larger than 1 GB")
                        out.write(chunk)
                saved.append(target)
        except BaseException:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        # Several images (plus sound) as one set: the folder is then the job
        entries = [str(folder)] if as_slides else [str(p) for p in saved]
        new, old = q.add(entries)
        return {"new": new, "already_queued": old}

    # ------------------------------------------------------------ favorites

    def store(q: Queue = Depends(queue)) -> fav.Favorites:
        return fav.Favorites(q.con)

    @api.get("/api/favorites")
    def favorites(text: str = "", status: str = "", q: Queue = Depends(queue)):
        if status not in FAVORITE_FILTERS:
            raise HTTPException(400, "Unknown filter")
        s = fav.Favorites(q.con)
        items = _favorite_items(q, s)
        counts = {k: sum(x["status"] == k for x in items) for k in fav.STATUSES}
        counts |= {"total": len(items), "latest": sum(x["latest"] for x in items)}
        imports = [vars(r) for r in s.imports(5)]
        return {"counts": counts, "items": _filter_favorites(items, text, status), "imports": imports}

    @api.get("/api/favorites/export.{fmt}")
    def favorites_export(fmt: str, text: str = "", status: str = "", q: Queue = Depends(queue)):
        writers = {
            "txt": (fav.to_txt, "text/plain"),
            "csv": (fav.to_csv, "text/csv"),
            "json": (fav.to_json, "application/json"),
        }
        if fmt not in writers or status not in FAVORITE_FILTERS:
            raise HTTPException(404)
        items = _favorite_items(q, fav.Favorites(q.con))
        write, media = writers[fmt]
        name = f"unsaid-favorites-{time.strftime('%Y-%m-%d')}.{fmt}"
        return Response(
            write(_filter_favorites(items, text, status)),
            media_type=f"{media}; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @api.post("/api/favorites/import")
    async def favorites_import(file: UploadFile = File(...), s: fav.Favorites = Depends(store)):
        name = _safe_name(file.filename or "")
        fd, tmp = tempfile.mkstemp(suffix=Path(name).suffix[:10], dir=temp_dir())
        try:
            size = 0
            with os.fdopen(fd, "wb") as out:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_ARCHIVE:
                        raise HTTPException(413, "The archive is larger than 300 MB")
                    out.write(chunk)
            try:
                parsed = await run_in_threadpool(tiktok_export.parse, Path(tmp), name)  # big archives take a while
            except (tiktok_export.NotAnArchive, zipfile.BadZipFile, UnicodeError, RecursionError) as ex:
                raise HTTPException(400, str(ex) or "Not a TikTok data archive") from None
        finally:
            Path(tmp).unlink(missing_ok=True)
        report = await run_in_threadpool(s.add, parsed.entries, f"TikTok archive: {name}", parsed.skipped)
        return vars(report)

    @api.post("/api/favorites/queue")
    def favorites_queue(body: FavoriteIds, q: Queue = Depends(queue)):
        """Hands the selected favorites to the queue. Already queued or processed ones are left alone."""
        s = fav.Favorites(q.con)
        jobs_by_key = s.jobs_by_key()
        chosen = s.get(body.ids)
        fresh, again = [], 0
        for f in chosen:
            status, job_id = fav.status_of(f, jobs_by_key)
            if status not in fav.QUEUEABLE:
                continue
            if job_id is not None:  # failed before, or a duplicate of a job that is gone: the same job again
                again += q.reopen(job_id)
            else:
                fresh.append(f.url)
        new, _old = q.add(fresh) if fresh else (0, 0)
        return {"new": new + again, "already_queued": len(chosen) - new - again}

    @api.delete("/api/favorites/{i:int}")
    def favorites_remove(i: int, s: fav.Favorites = Depends(store)):
        if not s.remove(i):
            raise HTTPException(404, "Favorite not found")
        return {"ok": True}

    @api.post("/api/retry")
    def retry(q: Queue = Depends(queue)):
        return {"reopened": q.retry()}

    @api.post("/api/jobs/{i:int}/again")
    def again(i: int, q: Queue = Depends(queue)):
        """Reads a finished video once more whose speech could not be read. The old result stays until then."""
        j = q.get(i)
        if j is None or j.state != "done" or not _info(j)["speech_error"] or not q.read_again(i):
            raise HTTPException(409, "Only finished videos whose speech was not read can be read again")
        _info_cache.pop(_info_key(j), None)  # the new result has the same name
        return {"ok": True}

    @api.delete("/api/jobs/{i:int}")
    def remove(i: int, q: Queue = Depends(queue)):
        j = q.get(i)
        if j and q.cancel_again(i):  # only the second reading is taken back, not the result
            return {"ok": True}
        if j is None or not q.remove(i):
            raise HTTPException(409, "Running right now or does not exist")
        _delete_job_files(j)
        return {"ok": True}

    @api.get("/results/{i:int}", response_class=HTMLResponse)
    def result(j: Job = Depends(job)):
        md = _result_file(j, ".md").read_text("utf-8")
        if _info(j)["speech_error"]:  # results written before 27 December 2026 still have the other heading
            md = md.replace("\n## Only on screen\n", "\n## On screen\n", 1).replace(
                "\n> No transcript: ", "\n> Speech not read: "
            )
        page = _asset("result.html")
        return page.replace("__ID__", str(j.id)).replace("__MD__", render_markdown(md, _info(j)["title"]))

    @api.get("/results/{i:int}.md")
    def result_md(j: Job = Depends(job)):
        p = _result_file(j, ".md")
        return FileResponse(p, media_type="text/markdown; charset=utf-8", filename=p.name)

    @api.get("/results/{i:int}.json")
    def result_json(j: Job = Depends(job)):
        p = _result_file(j, ".json")
        return FileResponse(p, media_type="application/json", filename=p.name)

    @api.get("/results/{i:int}.jpg")
    def result_jpg(request: Request, j: Job = Depends(job)):
        p = _result_file(j, ".jpg")
        s = p.stat()
        return _revalidated(request, FileResponse(p, media_type="image/jpeg"), f'W/"{s.st_mtime_ns:x}-{s.st_size:x}"')

    @api.get("/export.zip")
    def export():
        fd, tmp = tempfile.mkstemp(suffix=".zip", dir=temp_dir())
        os.close(fd)
        root = output_dir()
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(root.iterdir()):
                if p.is_file() and not p.is_symlink() and p.suffix in {".md", ".json", ".jsonl"}:
                    z.write(p, p.name)
        name = f"unsaid-results-{time.strftime('%Y-%m-%d')}.zip"
        return FileResponse(tmp, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, tmp))

    @api.get("/health")
    def health(q: Queue = Depends(queue)):
        q.counts()
        return {"ok": True, "states": list(STATES)}

    return api


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="unsaid-web", description="Web UI for the unsaid queue")
    ap.add_argument("--host", default="127.0.0.1", help="address to listen on (default: 127.0.0.1)")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args(argv)
    import uvicorn

    try:
        _clear_old_temp_files()
    except OSError as ex:
        print(f"unsaid: cannot write to the data folder {home()} ({ex.strerror}); see UNSAID_HOME", file=sys.stderr)
        return 1
    tempfile.tempdir = str(temp_dir())  # the form parser writes uploads here while they arrive
    uvicorn.run(app(), host=a.host, port=a.port, log_level="info", server_header=False, proxy_headers=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
