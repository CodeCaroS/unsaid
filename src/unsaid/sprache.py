"""Transkription. Apple Silicon mit mlx-whisper, sonst faster-whisper auf der CPU (oder CUDA, falls da)."""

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


# Whisper erfindet bei Musik ohne Sprache gern Sätze aus seinen Trainingsdaten.
# Bei deutschen Clips sind das vor allem Untertitel-Abspänne.
_HALLUZINATIONEN = [
    r"untertitel (im auftrag|der amara|von stephanie geiges|erstellt)",
    r"untertitelung (im auftrag|des zdf|aufgrund)",
    r"copyright .*(wdr|zdf|ard|swr)",
    r"vielen dank f(ü|u)rs? zuschauen",
    r"thanks? (you )?for watching",
    r"please subscribe",
    r"abonniert? (den kanal|meinen kanal)",
    r"^\W*(musik|music|applaus|lachen)\W*$",
    r"^[\W♪]*$",
]
_HALL_RE = re.compile("|".join(_HALLUZINATIONEN), re.IGNORECASE)


def ist_halluzination(text: str) -> bool:
    return bool(_HALL_RE.search(text.strip()))


def backend_name() -> str:
    if platform.system() == "Darwin" and platform.machine() == "arm64":
        try:
            import mlx_whisper  # noqa: F401

            return "mlx"
        except ImportError:
            pass
    return "faster-whisper"


MLX_MODELLE = {
    "large-v3-turbo": "mlx-community/whisper-large-v3-turbo",
    "large-v3": "mlx-community/whisper-large-v3-mlx",
    "medium": "mlx-community/whisper-medium-mlx",
    "small": "mlx-community/whisper-small-mlx",
    "base": "mlx-community/whisper-base-mlx",
}


@lru_cache(maxsize=2)
def _faster_modell(name: str):
    from faster_whisper import WhisperModel

    try:
        import ctranslate2

        if ctranslate2.get_cuda_device_count() > 0:
            return WhisperModel(name, device="cuda", compute_type="float16")
    except Exception:  # noqa: BLE001
        pass
    return WhisperModel(name, device="cpu", compute_type="int8")


def transkribiere(
    pfad: str, modell: str = "large-v3-turbo", sprache: str | None = None
) -> tuple[list[Segment], str | None]:
    """Gibt (Segmente, erkannte Sprache) zurück. Ohne Tonspur: ([], None)."""
    if not hat_tonspur(pfad):
        return [], None

    if backend_name() == "mlx":
        import mlx_whisper

        r = mlx_whisper.transcribe(
            pfad,
            path_or_hf_repo=MLX_MODELLE.get(modell, modell),
            language=sprache,
            condition_on_previous_text=False,
        )
        roh = [(s["start"], s["end"], s["text"], s.get("no_speech_prob", 0)) for s in r["segments"]]
        erkannt = r.get("language")
    else:
        segs, info = _faster_modell(modell).transcribe(
            pfad,
            language=sprache,
            vad_filter=True,  # Musik-Passagen gar nicht erst an Whisper geben
            condition_on_previous_text=False,  # verhindert Wiederholungsschleifen
            beam_size=5,
        )
        roh = [(s.start, s.end, s.text, s.no_speech_prob) for s in segs]
        erkannt = info.language

    segmente = [
        Segment(round(a, 2), round(e, 2), t.strip())
        for a, e, t, nsp in roh
        if t.strip() and nsp < 0.8 and not ist_halluzination(t)
    ]
    return segmente, (erkannt if segmente else None)


def hat_tonspur(pfad: str) -> bool:
    try:
        import av

        with av.open(pfad) as c:
            return len(c.streams.audio) > 0
    except Exception:  # noqa: BLE001
        return False
