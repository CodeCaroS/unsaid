"""Text recognition on single images with RapidOCR (PP-OCR models via ONNX, runs on the CPU)."""

from __future__ import annotations

import os
import re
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

    params = {"Global.log_level": "error"}
    threads = os.environ.get("UNSAID_OCR_THREADS", "")
    if threads.isdigit() and int(threads) > 0:  # set for the PDF reader process; default: all cores
        params["EngineConfig.onnxruntime.intra_op_num_threads"] = int(threads)
    return RapidOCR(params=params)


def read_image(img: np.ndarray | str, min_score: float = 0.6, merge: bool = True) -> list[Line]:
    """OCR on one image (BGR array or path). Lines in reading order, wrapped lines joined unless merge=False."""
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
    lines = reading_order(lines)
    return merge_wrapped(lines) if merge else lines


_PAD = 24


def _pad(img: np.ndarray) -> np.ndarray:
    import cv2

    return cv2.copyMakeBorder(img, _PAD, _PAD, _PAD, _PAD, cv2.BORDER_REPLICATE)


def load_image(path: str) -> np.ndarray:
    import cv2

    # imdecode instead of imread: copes with non-ASCII paths on Windows
    data = np.fromfile(path, dtype=np.uint8)
    try:
        img = cv2.imdecode(data, cv2.IMREAD_COLOR)
    except cv2.error as e:  # what it cannot decode is None; this is the pixel limit
        raise ValueError(f"Cannot read image, it is too large: {path}") from e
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


# ---------------------------------------------------------------- wrapped lines

# Words that do not end a caption line on their own: when a line stops on one of them, the text
# continues below ("The 3 best tools for" / "students").
_OPEN_END = {
    "a", "an", "and", "the", "of", "for", "to", "in", "on", "with", "or", "your", "my", "is", "are", "at", "by",
    "der", "die", "das", "den", "dem", "des", "ein", "eine", "einen", "und", "oder", "für", "mit", "von", "zu",
    "zum", "zur", "im", "auf", "am", "bei", "dein", "deine", "ist", "sind", "nicht", "wie", "was",
}  # fmt: skip
# Starts of a new item, never a continuation: "2.", "-", "•", "→", an emoji or a symbol
_NEW_ITEM = re.compile(r"^(\d+[.):]|[-–•·*→>]|[^\w\s\"'(„“])")


def _rect(line: Line) -> tuple[float, float, float, float]:
    xs, ys = [p[0] for p in line.box], [p[1] for p in line.box]
    return min(xs), min(ys), max(xs), max(ys)


def _continues(upper: Line, lower: Line) -> bool:
    """Is `lower` the rest of `upper`, wrapped onto the next line?"""
    ux0, uy0, ux1, uy1 = _rect(upper)
    lx0, ly0, lx1, ly1 = _rect(lower)
    uh, lh = uy1 - uy0, ly1 - ly0
    if uh <= 0 or lh <= 0 or not 0.7 <= lh / uh <= 1.4:
        return False  # different font size: a heading and its text, not one line
    if not -0.3 * uh <= ly0 - uy1 <= 0.8 * uh:
        return False  # not directly below
    width = max(ux1, lx1) - min(ux0, lx0)
    aligned = (
        abs(ux0 - lx0) < 0.08 * width  # left-aligned
        or abs((ux0 + ux1) / 2 - (lx0 + lx1) / 2) < 0.08 * width  # centred, the usual caption style
    )
    if not aligned:
        return False
    head, tail = upper.text.rstrip(), lower.text.lstrip()
    if not tail or _NEW_ITEM.match(tail):
        return False
    last_word = head.split()[-1].lower() if head.split() else ""
    # A list stacks items with capitals; a wrapped sentence goes on in lower case or after an open word
    return tail[0].islower() or head.endswith(("-", ",", "&", "+")) or last_word in _OPEN_END


def _join(upper: str, lower: str) -> str:
    upper, lower = upper.rstrip(), lower.lstrip()
    if upper.endswith("-") and lower[:1].islower() and upper[-2:-1].isalpha():
        return upper[:-1] + lower  # "Produktiv-" + "ität": a hyphenated word
    if upper.endswith("-"):
        return upper + lower  # "KI-" + "Tools"
    return f"{upper} {lower}"


def merge_wrapped(lines: list[Line]) -> list[Line]:
    """Joins lines that are one caption wrapped over several lines. Expects reading order.

    Stacked list items ("Notion" / "Canva") stay separate: a line only continues the one above when
    it has the same size and alignment and reads as the rest of a sentence."""
    merged: list[Line] = []
    last: list[Line] = []  # the lowest physical line of each merged entry, to measure the next one against
    for line in lines:
        hit = next((i for i in range(len(merged) - 1, -1, -1) if _continues(last[i], line)), None)
        if hit is None:
            merged.append(line)
            last.append(line)
            continue
        m = merged[hit]
        x0, y0, x1, y1 = _rect(m)
        lx0, ly0, lx1, ly1 = _rect(line)
        x0, y0, x1, y1 = min(x0, lx0), min(y0, ly0), max(x1, lx1), max(y1, ly1)
        box = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
        merged[hit] = Line(_join(m.text, line.text), min(m.score, line.score), box)
        last[hit] = line
    return merged
