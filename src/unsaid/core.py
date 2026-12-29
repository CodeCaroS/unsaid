"""read(): one file or one photo-slide folder in, one result out."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from rapidfuzz import fuzz

from . import __version__

VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi"}
IMAGE = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
AUDIO = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac"}
PDF = {".pdf"}

SCHEMA = "unsaid/1"


@dataclass
class ScreenText:
    text: str
    start: float | None  # seconds; None for images
    end: float | None
    confidence: float
    y: float | None  # relative height in the frame (0 = top, 1 = bottom)
    image: str | None  # file name for images and slides
    kind: str  # "text" | "handle" | "hashtag" | "link"
    spoken: bool  # also appears in the transcript
    match: int  # 0-100, similarity to what is said in the same time window
    busy: bool = False  # from a text-heavy frame: a page or screen recording, not an overlay


@dataclass
class Result:
    schema: str
    source: str
    sha256: str
    kind: str  # "video" | "audio" | "image" | "slides" | "pdf"
    duration: float | None
    language: str | None
    transcript: str
    segments: list[dict]
    screen_texts: list[ScreenText]
    only_on_screen: list[str]  # text that is only shown: lists, names, links, numbers
    timeline: list[dict]
    meta: dict = field(default_factory=dict)
    # PDFs only: {"page": 1, "text": ..., "source": "text" | "ocr" | "empty"}, one per page read
    pages: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> Result:
        d = dict(d)
        d["screen_texts"] = [ScreenText(**s) for s in d["screen_texts"]]
        return cls(**d)


class SpeechNotRead(RuntimeError):
    """Speech recognition failed (model missing, no memory, broken audio track). Raised with need_speech only."""


@dataclass
class Settings:
    model: str = "large-v3-turbo"
    language: str | None = None  # None = detect
    fps: float = 1.0
    transcribe: bool = True
    ocr: bool = True
    cache: bool = True
    force: bool = False  # skip reading the cache, but still write the new result into it
    need_speech: bool = False  # raise SpeechNotRead instead of returning a result without the transcript

    def key(self) -> str:
        return f"{__version__}|{self.model}|{self.language}|{self.fps}|{self.transcribe}|{self.ocr}"


def cache_dir() -> Path:
    p = Path(os.environ.get("UNSAID_CACHE", Path.home() / ".cache" / "unsaid"))
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- entry points


def read(path: str | os.PathLike, **kw) -> Result:
    """Process a video, a sound file, an image, a PDF, or a folder of photo slides (images plus an optional audio file).

    Keyword arguments are the fields of Settings: model, language, fps, transcribe, ocr, cache, force, need_speech.
    """
    s = Settings(**kw)
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(p)

    if p.is_dir():
        images, audio, videos, pdfs = _scan_dir(p)
        if videos or pdfs:
            what = "videos" if videos else "PDFs"
            raise ValueError(f"{p} contains {what}, so it is not a slide set. Use read_all() for whole folders.")
        if not images:
            raise ValueError(f"{p} contains no images.")
        files = images + audio[:1]
        kind = "slides"
    else:
        ext = p.suffix.lower()
        if ext in VIDEO:
            kind = "video"
        elif ext in IMAGE:
            kind = "image"
        elif ext in PDF:
            kind = "pdf"
        elif ext in AUDIO:
            kind = "audio"
        else:
            raise ValueError(f"Unsupported file type: {p.name}")
        files = [p]

    sha = _hash(files)
    key = s.key()
    if kind == "pdf":
        from .pdf import max_pages

        key += f"|pages={max_pages()}"  # a raised page limit must not return the old, shorter result
    cache_file = cache_dir() / f"{sha[:20]}-{hashlib.sha256(key.encode()).hexdigest()[:8]}.json"
    if s.cache and not s.force and cache_file.exists():
        r = Result.from_dict(json.loads(cache_file.read_text("utf-8")))
        r.source = str(p)
        return r

    t0 = time.time()
    if kind == "video":
        r = _video(p, sha, s)
    elif kind == "image":
        r = _slides(p, [p], None, sha, s, kind="image")
    elif kind == "pdf":
        r = _pdf(p, sha, s)
    elif kind == "audio":
        r = _audio(p, sha, s)
    else:
        r = _slides(p, images, audio[0] if audio else None, sha, s, kind="slides")
    r.meta.update(seconds=round(time.time() - t0, 1), version=__version__, model=s.model, fps=s.fps)

    if s.cache and "transcript_error" not in r.meta:
        cache_file.write_text(json.dumps(r.to_dict(), ensure_ascii=False), "utf-8")
    return r


def read_all(folder: str | os.PathLike, **kw):
    """All media in a folder, recursively. Every subfolder that holds only images (and optionally audio)
    counts as one photo-slide set. Yields (path, Result | Exception)."""
    for target in find_media(Path(folder)):
        try:
            yield target, read(target, **kw)
        except Exception as ex:  # noqa: BLE001
            yield target, ex


def find_media(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    targets = []
    for d, subdirs, _names in os.walk(root):
        subdirs[:] = sorted(u for u in subdirs if not u.startswith("."))
        dp = Path(d)
        images, audio, videos, pdfs = _scan_dir(dp)
        targets += videos + pdfs  # one result each
        if images and not videos and not pdfs and (dp != root or audio):
            targets.append(dp)  # a subfolder of images, or images plus a sound track = one slide set
        elif images:
            targets += images  # loose images next to videos or PDFs, or in the root folder: one by one
        if dp not in targets[-1:]:
            targets += audio  # not the sound of a slide set: a recording of its own
    return targets


# ---------------------------------------------------------------- media kinds


def _video(p: Path, sha: str, s: Settings) -> Result:
    from . import video

    segs, language, error = _transcript(p, s)

    texts, frames_read = video.read_video(str(p), fps=s.fps) if s.ocr else ([], 0)
    screen = [_screen(x.text, x.start, x.end, x.confidence, x.y, None, segs, x.busy) for x in texts]
    r = _build(p, sha, "video", video.duration(str(p)), language, segs, screen)
    r.meta["frames_read"] = frames_read
    if error:
        r.meta["transcript_error"] = error
    return r


def _audio(p: Path, sha: str, s: Settings) -> Result:
    """A voice memo or podcast: only a transcript."""
    from .speech import audio_length, has_audio

    if not s.transcribe:
        raise ValueError(f"{p.name} is only sound, and speech recognition is turned off")
    if not has_audio(str(p)):
        raise ValueError(f"No sound found in {p.name}")
    segs, language, error = _transcript(p, s)
    r = _build(p, sha, "audio", audio_length(str(p)), language, segs, [])
    if error:
        r.meta["transcript_error"] = error
    return r


def _pdf(p: Path, sha: str, s: Settings) -> Result:
    """Text layer per page; pages that are only a picture go through OCR (when OCR is on).

    A PDF has no speech, so nothing is "only on screen": the text is in `pages`, one entry per page."""
    from .pdf import read_pdf

    doc = read_pdf(p, ocr=s.ocr)
    r = _build(p, sha, "pdf", None, None, [], [])
    r.pages = [{"page": x.number, "text": x.text, "source": x.source} for x in doc.pages]
    r.meta.update(page_count=doc.page_count, pages_ocr=sum(x.source == "ocr" for x in doc.pages))
    r.meta["chars"] = sum(len(x.text) for x in doc.pages)
    for k in ("skipped", "needs_ocr", "chars_cut"):
        if getattr(doc, k):
            r.meta["pages_skipped" if k == "skipped" else k] = getattr(doc, k)
    if doc.title:
        r.meta["title"] = doc.title
    return r


def _transcript(p: Path, s: Settings):
    """If transcription fails (model missing, broken audio track), the OCR result is still kept."""
    if not s.transcribe:
        return [], None, None
    from .speech import transcribe

    try:
        segments, language = transcribe(str(p), s.model, s.language)
    except Exception as ex:
        if s.need_speech:
            raise SpeechNotRead(f"{type(ex).__name__}: {ex}") from ex
        return [], None, f"{type(ex).__name__}: {ex}"
    return [asdict(x) for x in segments], language, None


def _slides(p: Path, images: list[Path], audio: Path | None, sha: str, s: Settings, kind: str) -> Result:
    from .ocr import load_image, read_image

    segs, language, error = _transcript(audio, s) if audio else ([], None, None)

    screen = []
    if s.ocr:
        for img_path in images:
            img = load_image(str(img_path))
            h = img.shape[0]
            for line in read_image(img):
                screen.append(
                    _screen(line.text, None, None, round(line.score, 3), round(line.y / h, 3), img_path.name, segs)
                )
    r = _build(p, sha, kind, None, language, segs, screen)
    if error:
        r.meta["transcript_error"] = error
    return r


# ---------------------------------------------------------------- matching screen text against speech


_HANDLE = re.compile(r"^@[\w.]{2,}$")
_TAG = re.compile(r"^(#\w+\s*)+$")
_LINK = re.compile(r"(https?://|www\.|\b[\w-]+\.(de|com|org|net|io|app|shop|at|ch|co|uk|dev|ai)\b)", re.IGNORECASE)


def _kind(text: str) -> str:
    t = text.strip()
    if _HANDLE.match(t):
        return "handle"
    if _TAG.match(t):
        return "hashtag"
    if _LINK.search(t):
        return "link"
    return "text"


_WORD = re.compile(r"[^\W\d_]+")
_RUN = re.compile(r"(\w)\1\1", re.IGNORECASE)
_VOWEL = re.compile(r"[aeiouyäöüàáâèéêìíîòóôùúû]", re.IGNORECASE)


def _noise_word(w: str) -> bool:
    if len(w) < 4:
        return False
    if _RUN.search(w):  # WWWWW, Vwwwrinn: waveforms and level meters read as letters
        return True
    if len(set(w.lower())) <= len(w) * 0.3:  # very few different letters
        return True
    return len(w) >= 5 and not w.isupper() and not _VOWEL.search(w)  # Wrrnkt; all-caps HTTPS stays


def is_noise(text: str) -> bool:
    """A line OCR made up from a picture (waveform, meter), not text. Lines with digits always stay (9 dB)."""
    if any(c.isdigit() for c in text):
        return False
    words = _WORD.findall(text)
    return bool(words) and all(_noise_word(w) for w in words)


def _norm(t: str) -> str:
    t = re.sub(r"[^\w ]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def spoken_similarity(text: str, segs: list[dict], start: float | None, end: float | None) -> int:
    """How well does a piece of screen text appear in the speech? For videos only within ±2 s,
    for slides across the whole transcript."""
    if not segs:
        return 0
    window = segs if start is None else [x for x in segs if x["end"] >= start - 2 and x["start"] <= end + 2]
    said = _norm(" ".join(x["text"] for x in window))
    n = _norm(text)
    if not said or not n:
        return 0
    if len(n) < 6:
        return 100 if re.search(rf"\b{re.escape(n)}\b", said) else 0
    return round(fuzz.partial_ratio(n, said))


def _screen(text, start, end, conf, y, image, segs, busy=False) -> ScreenText:
    m = spoken_similarity(text, segs, start, end)
    return ScreenText(text, start, end, conf, y, image, _kind(text), m >= 80, m, busy)


def _is_overlay(s: ScreenText, silent: bool = False) -> bool:
    """Deliberately overlaid text: not taken from a page shown on screen, and on videos visible for
    at least 2 s. Counters ticking up and lines scrolling past drop out this way.

    Exception for silent videos: a video without speech (music only, text cards) carries its content
    in the picture, even when the picture is full of text. Then shown pages count too."""
    if s.busy and not silent:
        return False
    if s.start is None:
        return True
    return (s.end - s.start) >= 2


def _noise(s: ScreenText) -> bool:
    return s.kind == "text" and is_noise(s.text)


def _build(p, sha, kind, duration, language, segs, screen) -> Result:
    # Below 20 spoken words, the screen is the actual content
    silent = sum(len(x["text"].split()) for x in segs) < 20
    only = []
    seen = set()
    for s in screen:
        n = _norm(s.text)
        if not s.spoken and s.kind != "handle" and _is_overlay(s, silent) and n not in seen and not _noise(s):
            seen.add(n)
            only.append(s.text)

    timeline = [{"t": x["start"], "source": "speech", "text": x["text"]} for x in segs]
    timeline += [
        {"t": s.start, "source": "screen", "text": s.text}
        for s in screen
        if s.start is not None and not s.spoken and _is_overlay(s, silent) and not _noise(s)
    ]
    timeline.sort(key=lambda z: z["t"])

    return Result(
        schema=SCHEMA,
        source=str(p),
        sha256=sha,
        kind=kind,
        duration=duration,
        language=language,
        transcript=" ".join(x["text"] for x in segs),
        segments=segs,
        screen_texts=screen,
        only_on_screen=only,
        timeline=timeline,
    )


# ---------------------------------------------------------------- helpers


def _scan_dir(d: Path):
    images, audio, videos, pdfs = [], [], [], []
    for f in sorted(d.iterdir(), key=lambda x: _natural(x.name)):
        if not f.is_file() or f.name.startswith("."):
            continue
        ext = f.suffix.lower()
        for group, exts in ((images, IMAGE), (audio, AUDIO), (videos, VIDEO), (pdfs, PDF)):
            if ext in exts:
                group.append(f)
    if images:
        # photo posts ship their background music as an audio-only "sound.mp4": it is the track, not a video
        music = [v for v in videos if v.stem.lower() == "sound"]
        if music and len(videos) == len(music):
            audio, videos = audio + music, []
    return images, audio, videos, pdfs


def _natural(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _hash(files: list[Path]) -> str:
    h = hashlib.sha256()
    for f in files:
        h.update(f.name.encode() if len(files) > 1 else b"")
        with f.open("rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()
