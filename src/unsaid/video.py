"""Screen text from videos: sample frames, read only when something changes, merge identical lines over time."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import numpy as np
from rapidfuzz import fuzz

from .ocr import Line, merge_wrapped, read_image


@dataclass
class Overlay:
    """A line of text that stays on screen from start to end."""

    start: float
    end: float
    text: str
    confidence: float
    y: float  # relative height in the frame, 0 = top
    frames: int = 1
    busy: bool = False  # from a text-heavy frame (screen recording, screenshot, scrolling)
    _box: tuple = field(default=(0, 0, 0, 0), repr=False)
    _variants: list[tuple[str, float]] = field(default_factory=list, repr=False)


def normalize(t: str) -> str:
    t = t.lower()
    t = re.sub(r"[^\w@#.:/ -]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# The containers unsaid accepts, by FFmpeg's names, and local files only. FFmpeg picks the format by content,
# not by name: a text file called clip.mp4 can be a playlist or a "concat" list that points to other files or
# addresses. With these two options FFmpeg refuses everything else.
MEDIA_FORMATS = "mov,mp4,m4a,matroska,webm,avi,mpegts,mpeg,flv,asf,mp3,aac,wav,ogg,flac"
MEDIA_OPTIONS = {"format_whitelist": MEDIA_FORMATS, "protocol_whitelist": "file"}


def open_video(path: str):
    """cv2.VideoCapture through FFmpeg with MEDIA_OPTIONS. Always use this one, never cv2.VideoCapture."""
    import cv2

    # OpenCV takes FFmpeg options only from this variable. CAP_FFMPEG: no other backend with other rules
    os.environ["OPENCV_FFMPEG_CAPTURE_OPTIONS"] = "|".join(f"{k};{v}" for k, v in MEDIA_OPTIONS.items())
    return cv2.VideoCapture(path, cv2.CAP_FFMPEG)


def frames(path: str, fps: float):
    """Yields (time, frame) every 1/fps seconds."""
    import cv2

    cap = open_video(path)
    if not cap.isOpened():
        raise ValueError(f"Cannot read video: {path}")
    source_fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(source_fps / fps))
    i = 0
    try:
        while True:
            ok = cap.grab()
            if not ok:
                break
            if i % step == 0:
                ok, img = cap.retrieve()
                if ok:
                    yield i / source_fps, img
            i += 1
    finally:
        cap.release()


def duration(path: str) -> float | None:
    import cv2

    cap = open_video(path)
    n, f = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
    cap.release()
    return round(n / f, 2) if n and f else None


def _thumb(img: np.ndarray) -> np.ndarray:
    import cv2

    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return cv2.resize(g, (90, 160), interpolation=cv2.INTER_AREA).astype(np.int16)


def _change(a: np.ndarray, b: np.ndarray) -> float:
    """Strongest change in any 10x10-pixel block of the thumbnail. A new line of text only
    changes a narrow strip, so the block with the largest difference counts, not the average."""
    d = np.abs(a - b)
    return float(d.reshape(16, 10, 9, 10).mean(axis=(1, 3)).max())


def read_video(path: str, fps: float = 1.0, threshold: float = 12.0) -> tuple[list[Overlay], int]:
    """OCR across the video. Returns (overlays, number of frames read).

    Frames that barely differ from the last one read (still image, slide, screen recording)
    are skipped and only extend the open lines.
    """
    step = 1 / fps
    open_: list[Overlay] = []
    done: list[Overlay] = []
    last = None
    frames_read = 0

    for t, img in frames(path, fps):
        d = _thumb(img)
        if last is not None and _change(d, last) < threshold:
            for e in open_:
                e.end = t + step
            continue
        last = d
        frames_read += 1
        h = img.shape[0]
        raw = read_image(img, merge=False)
        busy = len(raw) >= FULL_PAGE  # counted before joining wrapped lines
        lines = merge_wrapped(raw)
        open_, newly_done = _track(open_, lines, t, step, h)
        if busy:
            for e in open_:
                if e.start == t:
                    e.busy = True
        done += newly_done

    done += open_
    for e in done:
        e.text = _best_variant(e)
    return _filter(done, fps), frames_read


# From this many lines in one frame on, it is a page being shown, not an overlay
FULL_PAGE = 10


def _track(open_, lines: list[Line], t, step, h):
    keep, used = [], set()
    for line in lines:
        n = normalize(line.text)
        hit = None
        box = _rect(line.box)
        for i, e in enumerate(open_):
            if i in used:
                continue
            if fuzz.ratio(n, normalize(e.text)) >= 85:
                hit = i
                break
            # Same spot in the frame, but one of the readings is uncertain: probably the same
            # line, misread against a busy background. Two confident, different readings at the
            # same spot are a text change instead (tip 1 -> tip 2).
            if _iou(box, e._box) >= 0.5 and min(line.score, e.confidence) < 0.85:
                hit = i
                break
        if hit is not None:
            e = open_[hit]
            used.add(hit)
            e.end = t + step
            e.frames += 1
            e.confidence = max(e.confidence, line.score)
            e._box = box
            e._variants.append((line.text, line.score))
            keep.append(e)
        else:
            keep.append(
                Overlay(
                    t,
                    t + step,
                    line.text,
                    line.score,
                    round(line.y / h, 3),
                    _box=box,
                    _variants=[(line.text, line.score)],
                )
            )
    ended = [e for i, e in enumerate(open_) if i not in used]
    return keep, ended


def _best_variant(e: Overlay) -> str:
    # The most confident reading wins (rounded to 0.05); on a tie, the most frequent one
    counts: dict[str, list[float]] = {}
    for text, s in e._variants:
        counts.setdefault(text, []).append(s)
    return max(counts.items(), key=lambda kv: (round(max(kv[1]) * 20), len(kv[1])))[0]


def _rect(box) -> tuple:
    xs, ys = [p[0] for p in box], [p[1] for p in box]
    return min(xs), min(ys), max(xs), max(ys)


def _iou(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area > 0 else 0.0


# Watermarks of downloaded clips, not content
_NOISE = re.compile(r"^(tik ?tok|douyin|capcut|instagram|reels?|youtube|shorts)$", re.IGNORECASE)


def _filter(es: list[Overlay], fps: float) -> list[Overlay]:
    out = []
    for e in es:
        n = normalize(e.text)
        if len(n) < 3 or _NOISE.match(n):
            continue
        # A single uncertain frame is usually motion blur
        if e.frames == 1 and fps >= 1 and e.confidence < 0.85:
            continue
        e.start, e.end = round(e.start, 2), round(e.end, 2)
        e.confidence = round(e.confidence, 3)
        out.append(e)
    out = _drop_fragments(out)
    return sorted(out, key=lambda e: (e.start, e.y))


def _drop_fragments(es: list[Overlay]) -> list[Overlay]:
    """While scrolling, the frame edge cuts lines ("kenized assets are"). A line that is almost
    entirely contained in a longer line from the same period is dropped."""
    norm = [normalize(e.text) for e in es]
    drop = set()
    for i, a in enumerate(es):
        for j, b in enumerate(es):
            if i == j or j in drop or len(norm[j]) <= len(norm[i]):
                continue
            if b.start - 3 <= a.start <= b.end + 3 and fuzz.partial_ratio(norm[i], norm[j]) >= 88:
                drop.add(i)
                break
    return [e for i, e in enumerate(es) if i not in drop]
