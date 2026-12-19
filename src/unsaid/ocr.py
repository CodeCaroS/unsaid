"""Text recognition on single images with RapidOCR (PP-OCR models via ONNX, runs on the CPU)."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np


@dataclass
class Line:
    text: str
    score: float
    box: list[list[float]]  # four corner points, pixels in the original image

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


def read_image(img: np.ndarray | str, min_score: float = 0.6) -> list[Line]:
    """OCR on one image (BGR array or path). Lines in reading order."""
    if isinstance(img, str):
        img = load_image(img)
    # Pad the border: text that runs up to the edge otherwise loses its last letter
    img = _pad(img)
    r = _engine()(img)
    if r.txts is None:
        return []
    lines = [
        Line(t.strip(), float(s), [[float(x) - _PAD, float(y) - _PAD] for x, y in b])
        for t, s, b in zip(r.txts, r.scores, r.boxes.tolist(), strict=True)
        if s >= min_score and t.strip()
    ]
    return reading_order(lines)


_PAD = 24


def _pad(img: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.copyMakeBorder(img, _PAD, _PAD, _PAD, _PAD, cv2.BORDER_REPLICATE)


def load_image(path: str) -> np.ndarray:
    import cv2

    # imdecode instead of imread: copes with non-ASCII paths on Windows
    data = np.fromfile(path, dtype=np.uint8)
    img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if img is None:
        # HEIC (iPhone photos) and other formats OpenCV cannot decode: try Pillow
        try:
            from PIL import Image
            from pillow_heif import register_heif_opener

            register_heif_opener()

            img = cv2.cvtColor(np.array(Image.open(path).convert("RGB")), cv2.COLOR_RGB2BGR)
        except Exception as e:
            raise ValueError(f"Cannot read image: {path}") from e
    return img


def reading_order(lines: list[Line]) -> list[Line]:
    """Top to bottom, left to right within the same height."""
    if not lines:
        return lines
    height = np.median([abs(z.box[2][1] - z.box[0][1]) for z in lines]) or 20
    return sorted(lines, key=lambda z: (round(z.y / (height * 0.7)), z.x))
