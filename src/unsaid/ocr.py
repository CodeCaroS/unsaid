"""Texterkennung auf Einzelbildern mit RapidOCR (PP-OCR-Modelle über ONNX, läuft auf der CPU)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass
class Zeile:
    text: str
    score: float
    box: list[list[float]]  # vier Eckpunkte, Pixel im Originalbild

    @property
    def y(self) -> float:
        return sum(p[1] for p in self.box) / 4

    @property
    def x(self) -> float:
        return sum(p[0] for p in self.box) / 4


@lru_cache(maxsize=1)
def _engine():
    from rapidocr import RapidOCR

    return RapidOCR(params={"Global.log_level": "error"})


def lies_bild(bild: np.ndarray | str, min_score: float = 0.6) -> list[Zeile]:
    """OCR auf einem Bild (BGR-Array oder Pfad). Zeilen in Lesereihenfolge."""
    if isinstance(bild, str):
        bild = _lade(bild)
    # Rand ergänzen: Text, der bis an die Bildkante geht, verliert sonst den letzten Buchstaben
    bild = _rand(bild)
    r = _engine()(bild)
    if r.txts is None:
        return []
    zeilen = [
        Zeile(t.strip(), float(s), [[float(x) - _PAD, float(y) - _PAD] for x, y in b])
        for t, s, b in zip(r.txts, r.scores, r.boxes.tolist())
        if s >= min_score and t.strip()
    ]
    return lesereihenfolge(zeilen)


_PAD = 24


def _rand(bild: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.copyMakeBorder(bild, _PAD, _PAD, _PAD, _PAD, cv2.BORDER_REPLICATE)


def _lade(pfad: str) -> np.ndarray:
    import cv2

    # imdecode statt imread: kommt mit Umlauten im Pfad unter Windows klar
    daten = np.fromfile(pfad, dtype=np.uint8)
    bild = cv2.imdecode(daten, cv2.IMREAD_COLOR)
    if bild is None:
        # webp/heic ohne OpenCV-Support: über Pillow versuchen
        try:
            from PIL import Image

            bild = cv2.cvtColor(np.array(Image.open(pfad).convert("RGB")), cv2.COLOR_RGB2BGR)
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Bild nicht lesbar: {pfad}") from e
    return bild


def lesereihenfolge(zeilen: list[Zeile]) -> list[Zeile]:
    """Oben nach unten, innerhalb einer Höhe links nach rechts."""
    if not zeilen:
        return zeilen
    hoehe = np.median([abs(z.box[2][1] - z.box[0][1]) for z in zeilen]) or 20
    return sorted(zeilen, key=lambda z: (round(z.y / (hoehe * 0.7)), z.x))
