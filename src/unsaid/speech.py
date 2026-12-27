"""Transcription. mlx-whisper on Apple Silicon, otherwise faster-whisper on the CPU (or CUDA if present)."""

from __future__ import annotations

import platform
import re
from dataclasses import dataclass
from functools import lru_cache


@dataclass
class Segment:
    start: float
    end: float
    text: str


# On music without speech, Whisper likes to invent sentences from its training data,
# mostly subtitle credits and sign-offs. These patterns drop them (German and English).
_HALLUCINATIONS = [
    r"untertitel (im auftrag|der amara|von \w+|erstellt)",
    r"untertitelung (im auftrag|des zdf|aufgrund)",
    r"copyright .*(wdr|zdf|ard|swr)",
    r"vielen dank f(ü|u)rs? zuschauen",
    r"abonniert? (den kanal|meinen kanal)",
    r"subtitles? (by|from) the amara",
    r"transcribed by",
    r"thanks? (you )?for watching",
    r"please subscribe",
    r"^\W*(musik|music|applaus|applause|lachen|laughter)\W*$",
    r"^[\W♪]*$",
]
_HALL_RE = re.compile("|".join(_HALLUCINATIONS), re.IGNORECASE)


def is_hallucination(text: str) -> bool:
    return bool(_HALL_RE.search(text.strip()))


def backend_name() -> str:
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        try:
            import mlx_whisper  # noqa: F401

            return "mlx"
        except ImportError:
            pass
    return "faster-whisper"


MLX_MODELS = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "base": "mlx-community/whisper-base-mlx",
}


@lru_cache(maxsize=2)
def _faster_model(name: str):
    from faster_whisper import WhisperModel

    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return WhisperModel(name, device="cuda", compute_type="float16")
    except Exception:  # noqa: BLE001
        pass
    return WhisperModel(name, device="cpu", compute_type="int8")


def transcribe(
    path: str, model: str = "large-v3-turbo", language: str | None = None
) -> tuple[list[Segment], str | None]:
    """Returns (segments, detected language). Without an audio track: ([], None)."""
    if not has_audio(path):
        return [], None

    if backend_name() == "mlx":
        import mlx_whisper

        r = mlx_whisper.transcribe(
            path,
            path_or_hf_repo=MLX_MODELS.get(model, model),
            language=language,
            condition_on_previous_text=False,
        )
        raw = [(s["start"], s["end"], s["text"], s.get("no_speech_prob", 0)) for s in r["segments"]]
        detected = r.get("language")
    else:
        segs, info = _faster_model(model).transcribe(
            path,
            language=language,
            vad_filter=True,  # don't hand music passages to Whisper at all
            condition_on_previous_text=False,  # prevents repetition loops
            beam_size=5,
        )
        raw = [(s.start, s.end, s.text, s.no_speech_prob) for s in segs]
        detected = info.language

    segments = [
        Segment(round(a, 2), round(e, 2), t.strip())
        for a, e, t, nsp in raw
        if t.strip() and nsp < 0.8 and not is_hallucination(t)
    ]
    return segments, (detected if segments else None)


def audio_length(path: str) -> float | None:
    import av

    from .video import MEDIA_OPTIONS

    with av.open(path, options=dict(MEDIA_OPTIONS)) as c:
        return round(c.duration / av.time_base, 2) if c.duration else None


def has_audio(path: str) -> bool:
    """False without an audio track, and for anything that is no real media file (see video.MEDIA_OPTIONS).

    transcribe() asks this first: Whisper opens the file itself, without these options."""
    try:
        import av

        from .video import MEDIA_OPTIONS

        with av.open(path, options=dict(MEDIA_OPTIONS)) as c:
            return len(c.streams.audio) > 0
    except Exception:  # noqa: BLE001
        return False
