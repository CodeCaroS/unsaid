"""Bildschirmtext aus Videos: Frames abtasten, nur bei Veränderung lesen, gleiche Zeilen über die Zeit zusammenführen."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz

from .ocr import Zeile, lies_bild


@dataclass
class Einblendung:
    """Eine Textzeile, die von start bis end im Bild steht."""

    start: float
    end: float
    text: str
    confidence: float
    y: float  # relative Höhe im Bild, 0 = oben
    frames: int = 1
    busy: bool = False  # stammt aus einem textvollen Frame (Bildschirmaufnahme, Screenshot, Scrollen)
    _box: tuple = field(default=(0, 0, 0, 0), repr=False)
    _varianten: list[tuple[str, float]] = field(default_factory=list, repr=False)


def normalisiere(t: str) -> str:
    t = t.lower()
    t = re.sub(r"[^\wäöüß@#.:/ -]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def frames(pfad: str, fps: float):
    """Liefert (zeit, bild) im Abstand 1/fps."""
    import cv2

    cap = cv2.VideoCapture(pfad)
    if not cap.isOpened():
        raise ValueError(f"Video nicht lesbar: {pfad}")
    quelle_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    schritt = max(1, round(quelle_fps / fps))
    i = 0
    try:
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % schritt == 0:
                ok, bild = cap.retrieve()
                if ok:
                    yield i / quelle_fps, bild
            i += 1
    finally:
        cap.release()


def dauer(pfad: str) -> float | None:
    import cv2

    cap = cv2.VideoCapture(pfad)
    n, f = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return round(n / f, 2) if n and f else None


def _daumen(bild: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.cvtColor(bild, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (90, 160), interpolation=cv2.INTER_AREA).astype(np.int16)


def _veraenderung(a: np.ndarray, b: np.ndarray) -> float:
    """Stärkste Veränderung in einem 10x10-Pixel-Block des Daumennagels. Eine neue Textzeile
    ändert nur einen schmalen Streifen, deshalb zählt der Block mit der größten Abweichung,
    nicht der Durchschnitt über das ganze Bild."""
    d = np.abs(a - b)
    return float(d.reshape(16, 10, 9, 10).mean(axis=(1, 3)).max())


def lies_video(pfad: str, fps: float = 1.0, schwelle: float = 12.0) -> tuple[list[Einblendung], int]:
    """OCR über das Video. Gibt (Einblendungen, Anzahl gelesener Frames) zurück.

    Frames, die sich kaum vom zuletzt gelesenen unterscheiden (Standbild, Folie,
    Bildschirmaufnahme), werden übersprungen und verlängern nur die offenen Zeilen.
    """
    schritt = 1 / fps
    offen: list[Einblendung] = []
    fertig: list[Einblendung] = []
    letzter = None
    gelesen = 0
    t = 0.0

    for t, bild in frames(pfad, fps):
        d = _daumen(bild)
        if letzter is not None and _veraenderung(d, letzter) < schwelle:
            for e in offen:
                e.end = t + schritt
            continue
        letzter = d
        gelesen += 1
        h = bild.shape[0]
        zeilen = lies_bild(bild)
        offen, neu_fertig = _verfolge(offen, zeilen, t, schritt, h)
        if len(zeilen) >= VOLL:
            for e in offen:
                if e.start == t:
                    e.busy = True
        fertig += neu_fertig

    fertig += offen
    for e in fertig:
        e.text = _beste_variante(e)
    return _filter(fertig, fps), gelesen


# Ab so vielen Zeilen in einem Frame ist es kein Overlay mehr, sondern eine gezeigte Seite
VOLL = 10


def _verfolge(offen, zeilen: list[Zeile], t, schritt, h):
    weiter, benutzt = [], set()
    for z in zeilen:
        n = normalisiere(z.text)
        treffer = None
        box = _rechteck(z.box)
        for i, e in enumerate(offen):
            if i in benutzt:
                continue
            if fuzz.ratio(n, normalisiere(e.text)) >= 85:
                treffer = i
                break
            # Gleiche Stelle im Bild, aber eine der Lesarten ist unsicher: vermutlich dieselbe
            # Zeile, nur vor unruhigem Hintergrund falsch gelesen. Zwei sichere, verschiedene
            # Lesarten an derselben Stelle sind dagegen ein Textwechsel (Tipp 1 -> Tipp 2).
            if _iou(box, e._box) >= 0.5 and min(z.score, e.confidence) < 0.85:
                treffer = i
                break
        if treffer is not None:
            e = offen[treffer]
            benutzt.add(treffer)
            e.end = t + schritt
            e.frames += 1
            e.confidence = max(e.confidence, z.score)
            e._box = box
            e._varianten.append((z.text, z.score))
            weiter.append(e)
        else:
            weiter.append(
                Einblendung(t, t + schritt, z.text, z.score, round(z.y / h, 3), _box=box, _varianten=[(z.text, z.score)])
            )
    beendet = [e for i, e in enumerate(offen) if i not in benutzt]
    return weiter, beendet


def _beste_variante(e: Einblendung) -> str:
    # Die sicherste Lesart gewinnt (auf 0,05 gerundet), bei Gleichstand die häufigste
    zaehler: dict[str, list[float]] = {}
    for text, s in e._varianten:
        zaehler.setdefault(text, []).append(s)
    return max(zaehler.items(), key=lambda kv: (round(max(kv[1]) * 20), len(kv[1])))[0]


def _rechteck(box) -> tuple:
    xs, ys = [p[0] for p in box], [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _iou(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    schnitt = max(0, x1 - x0) * max(0, y1 - y0)
    flaeche = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - schnitt
    return schnitt / flaeche if flaeche > 0 else 0.0


# Wasserzeichen heruntergeladener Clips, kein Inhalt
_RAUSCHEN = re.compile(r"^(tik ?tok|douyin|capcut|instagram|reels?)$", re.IGNORECASE)


def _filter(es: list[Einblendung], fps: float) -> list[Einblendung]:
    out = []
    for e in es:
        n = normalisiere(e.text)
        if len(n) < 3 or _RAUSCHEN.match(n):
            continue
        # Ein einzelner unsicherer Frame ist meist Bewegungsunschärfe
        if e.frames == 1 and fps >= 1 and e.confidence < 0.85:
            continue
        e.start, e.end = round(e.start, 2), round(e.end, 2)
        e.confidence = round(e.confidence, 3)
        out.append(e)
    out = _ohne_bruchstuecke(out)
    return sorted(out, key=lambda e: (e.start, e.y))


def _ohne_bruchstuecke(es: list[Einblendung]) -> list[Einblendung]:
    """Beim Scrollen schneidet der Bildrand Zeilen an ("kenized assets are"). Eine Zeile, die
    fast vollständig in einer längeren Zeile aus demselben Zeitraum steckt, fliegt raus."""
    norm = [normalisiere(e.text) for e in es]
    raus = set()
    for i, a in enumerate(es):
        for j, b in enumerate(es):
            if i == j or j in raus or len(norm[j]) <= len(norm[i]):
                continue
            if b.start - 3 <= a.start <= b.end + 3 and fuzz.partial_ratio(norm[i], norm[j]) >= 88:
                raus.add(i)
                break
    return [e for i, e in enumerate(es) if i not in raus]
