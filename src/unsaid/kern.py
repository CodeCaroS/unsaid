"""read(): eine Datei oder ein Fotoslide-Ordner rein, ein Ergebnis raus."""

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
BILD = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic"}
AUDIO = {".mp3", ".m4a", ".aac", ".wav", ".ogg", ".opus", ".flac"}

SCHEMA = "unsaid/1"


@dataclass
class ScreenText:
    text: str
    start: float | None  # Sekunden; bei Bildern None
    end: float | None
    confidence: float
    y: float | None  # relative Höhe im Bild (0 oben, 1 unten)
    image: str | None  # Dateiname bei Bildern/Slides
    kind: str  # "text" | "handle" | "hashtag" | "link"
    spoken: bool  # steht so auch im Transkript
    match: int  # 0-100, Ähnlichkeit zum Gesprochenen im selben Zeitfenster
    busy: bool = False  # aus einem textvollen Frame: gezeigte Seite/Bildschirmaufnahme, kein Overlay


@dataclass
class Result:
    schema: str
    source: str
    sha256: str
    kind: str  # "video" | "image" | "slides"
    duration: float | None
    language: str | None
    transcript: str
    segments: list[dict]
    screen_texts: list[ScreenText]
    only_on_screen: list[str]  # Text, der nur zu sehen ist: Listen, Namen, Links, Zahlen
    timeline: list[dict]
    meta: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "Result":
        d = dict(d)
        d["screen_texts"] = [ScreenText(**s) for s in d["screen_texts"]]
        return cls(**d)


@dataclass
class Einstellungen:
    modell: str = "large-v3-turbo"
    sprache: str | None = None  # None = automatisch
    fps: float = 1.0
    transkript: bool = True
    ocr: bool = True
    cache: bool = True
    neu: bool = False  # Cache nicht lesen, Ergebnis aber neu hineinschreiben

    def schluessel(self) -> str:
        return f"{__version__}|{self.modell}|{self.sprache}|{self.fps}|{self.transkript}|{self.ocr}"


def cache_ordner() -> Path:
    p = Path(os.environ.get("UNSAID_CACHE", Path.home() / ".cache" / "unsaid"))
    p.mkdir(parents=True, exist_ok=True)
    return p


# ---------------------------------------------------------------- Einstieg


def read(pfad: str | os.PathLike, **kw) -> Result:
    """Eine Videodatei, ein Bild oder einen Ordner mit Fotoslides (Bilder + optional eine Audiodatei) auswerten.

    Schlüsselwörter wie Einstellungen: modell, sprache, fps, transkript, ocr, cache, neu.
    """
    e = Einstellungen(**kw)
    p = Path(pfad)
    if not p.exists():
        raise FileNotFoundError(p)

    if p.is_dir():
        bilder, audio, videos = _ordner(p)
        if videos:
            raise ValueError(f"{p} enthält Videos. Für ganze Ordner read_all() nehmen.")
        if not bilder:
            raise ValueError(f"{p} enthält keine Bilder.")
        dateien = bilder + audio[:1]
        art = "slides"
    else:
        endung = p.suffix.lower()
        if endung in VIDEO:
            art = "video"
        elif endung in BILD:
            art = "image"
        else:
            raise ValueError(f"Dateityp nicht unterstützt: {p.name}")
        dateien = [p]

    sha = _hash(dateien)
    cache_datei = cache_ordner() / f"{sha[:20]}-{hashlib.sha1(e.schluessel().encode()).hexdigest()[:8]}.json"
    if e.cache and not e.neu and cache_datei.exists():
        r = Result.from_dict(json.loads(cache_datei.read_text("utf-8")))
        r.source = str(p)
        return r

    t0 = time.time()
    if art == "video":
        r = _video(p, sha, e)
    elif art == "image":
        r = _slides(p, [p], None, sha, e, art="image")
    else:
        r = _slides(p, bilder, audio[0] if audio else None, sha, e, art="slides")
    r.meta.update(seconds=round(time.time() - t0, 1), version=__version__, model=e.modell, fps=e.fps)

    if e.cache and "transcript_error" not in r.meta:
        cache_datei.write_text(json.dumps(r.to_dict(), ensure_ascii=False), "utf-8")
    return r


def read_all(ordner: str | os.PathLike, **kw):
    """Alle Medien in einem Ordner, rekursiv. Jeder Unterordner, der nur Bilder (und ggf. Audio) hat,
    zählt als eine Fotoslide-Folge. Liefert (pfad, Result | Exception) als Generator."""
    for ziel in finde_medien(Path(ordner)):
        try:
            yield ziel, read(ziel, **kw)
        except Exception as ex:  # noqa: BLE001
            yield ziel, ex


def finde_medien(wurzel: Path) -> list[Path]:
    if wurzel.is_file():
        return [wurzel]
    ziele = []
    for d, unter, namen in os.walk(wurzel):
        unter[:] = sorted(u for u in unter if not u.startswith("."))
        dp = Path(d)
        bilder, audio, videos = _ordner(dp)
        ziele += videos
        if bilder and dp != wurzel:
            ziele.append(dp)  # Unterordner mit Bildern = eine Slide-Folge
        elif bilder and audio and not videos:
            ziele.append(dp)  # Bilder plus Tonspur = eine Slide-Folge
        elif bilder:
            ziele += bilder  # lose Bilder im Wurzelordner einzeln
    return ziele


# ---------------------------------------------------------------- Arten


def _video(p: Path, sha: str, e: Einstellungen) -> Result:
    from . import video
    from .sprache import transkribiere

    segs, sprache, fehler = _transkript(p, e)

    texte, gelesen = video.lies_video(str(p), fps=e.fps) if e.ocr else ([], 0)
    screen = [
        _screen(x.text, x.start, x.end, x.confidence, x.y, None, segs, x.busy) for x in texte
    ]
    r = _baue(p, sha, "video", video.dauer(str(p)), sprache, segs, screen)
    r.meta["frames_read"] = gelesen
    if fehler:
        r.meta["transcript_error"] = fehler
    return r


def _transkript(p: Path, e: Einstellungen):
    """Scheitert die Transkription (Modell fehlt, kaputte Tonspur), bleibt die OCR trotzdem erhalten."""
    if not e.transkript:
        return [], None, None
    from .sprache import transkribiere

    try:
        segmente, sprache = transkribiere(str(p), e.modell, e.sprache)
    except Exception as ex:  # noqa: BLE001
        return [], None, f"{type(ex).__name__}: {ex}"
    return [asdict(s) for s in segmente], sprache, None


def _slides(p: Path, bilder: list[Path], audio: Path | None, sha: str, e: Einstellungen, art: str) -> Result:
    from .ocr import lies_bild

    segs, sprache, fehler = _transkript(audio, e) if audio else ([], None, None)

    screen = []
    if e.ocr:
        for b in bilder:
            import cv2  # noqa: F401  (OpenCV früh laden, damit Fehler klar sind)
            from .ocr import _lade

            bild = _lade(str(b))
            h = bild.shape[0]
            for z in lies_bild(bild):
                screen.append(_screen(z.text, None, None, round(z.score, 3), round(z.y / h, 3), b.name, segs))
    r = _baue(p, sha, art, None, sprache, segs, screen)
    if fehler:
        r.meta["transcript_error"] = fehler
    return r


# ---------------------------------------------------------------- Abgleich


_HANDLE = re.compile(r"^@[\w.]{2,}$")
_TAG = re.compile(r"^(#\w+\s*)+$")
_LINK = re.compile(r"(https?://|www\.|\b[\w-]+\.(de|com|org|net|io|app|shop|at|ch)\b)", re.IGNORECASE)


def _art(text: str) -> str:
    t = text.strip()
    if _HANDLE.match(t):
        return "handle"
    if _TAG.match(t):
        return "hashtag"
    if _LINK.search(t):
        return "link"
    return "text"


def _norm(t: str) -> str:
    t = re.sub(r"[^\wäöüß ]", " ", t.lower())
    return re.sub(r"\s+", " ", t).strip()


def gesprochen_aehnlichkeit(text: str, segs: list[dict], start: float | None, end: float | None) -> int:
    """Wie gut taucht ein Bildschirmtext im Gesprochenen auf? Bei Videos nur im Zeitfenster ±2 s,
    bei Slides im ganzen Transkript."""
    if not segs:
        return 0
    if start is None:
        fenster = segs
    else:
        fenster = [s for s in segs if s["end"] >= start - 2 and s["start"] <= end + 2]
    gesagt = _norm(" ".join(s["text"] for s in fenster))
    n = _norm(text)
    if not gesagt or not n:
        return 0
    if len(n) < 6:
        return 100 if re.search(rf"\b{re.escape(n)}\b", gesagt) else 0
    return round(fuzz.partial_ratio(n, gesagt))


def _screen(text, start, end, conf, y, image, segs, busy=False) -> ScreenText:
    m = gesprochen_aehnlichkeit(text, segs, start, end)
    return ScreenText(text, start, end, conf, y, image, _art(text), m >= 80, m, busy)


def _ist_overlay(s: ScreenText, stumm: bool = False) -> bool:
    """Bewusst eingeblendeter Text: nicht aus einer gezeigten Seite und bei Videos mindestens
    2 s stehend. Hochzählende Zahlen und vorbeiscrollende Zeilen fallen so heraus.

    Ausnahme stumm: Ein Video ohne Sprache (nur Musik, Text-Karten) hat seinen Inhalt im Bild,
    auch wenn das Bild voller Text ist. Dann zählt auch die gezeigte Seite."""
    if s.busy and not stumm:
        return False
    if s.start is None:
        return True
    return (s.end - s.start) >= 2


def _baue(p, sha, art, dauer, sprache, segs, screen) -> Result:
    # Unter 20 gesprochenen Wörtern ist der Bildschirm der eigentliche Inhalt
    stumm = sum(len(x["text"].split()) for x in segs) < 20
    nur = []
    gesehen = set()
    for s in screen:
        n = _norm(s.text)
        if not s.spoken and s.kind != "handle" and _ist_overlay(s, stumm) and n not in gesehen:
            gesehen.add(n)
            nur.append(s.text)

    zeit = [{"t": s["start"], "source": "speech", "text": s["text"]} for s in segs]
    zeit += [
        {"t": s.start, "source": "screen", "text": s.text}
        for s in screen
        if s.start is not None and not s.spoken and _ist_overlay(s, stumm)
    ]
    zeit.sort(key=lambda z: z["t"])

    return Result(
        schema=SCHEMA,
        source=str(p),
        sha256=sha,
        kind=art,
        duration=dauer,
        language=sprache,
        transcript=" ".join(s["text"] for s in segs),
        segments=segs,
        screen_texts=screen,
        only_on_screen=nur,
        timeline=zeit,
    )


# ---------------------------------------------------------------- Hilfen


def _ordner(d: Path):
    bilder, audio, videos = [], [], []
    for f in sorted(d.iterdir(), key=lambda x: _natuerlich(x.name)):
        if not f.is_file() or f.name.startswith("."):
            continue
        s = f.suffix.lower()
        (bilder if s in BILD else audio if s in AUDIO else videos if s in VIDEO else []).append(f)
    return bilder, audio, videos


def _natuerlich(name: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", name)]


def _hash(dateien: list[Path]) -> str:
    h = hashlib.sha256()
    for f in dateien:
        h.update(f.name.encode() if len(dateien) > 1 else b"")
        with open(f, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()
