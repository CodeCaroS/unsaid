"""Tests ohne Whisper-Modell: die Transkription wird ersetzt, OCR läuft echt."""

import shutil
import subprocess
from pathlib import Path

import pytest

from unsaid import kern, read, sichte
from unsaid.kern import gesprochen_aehnlichkeit
from unsaid.sprache import Segment, ist_halluzination

SEGS = [
    {"start": 0.0, "end": 3.5, "text": "Mein erster Spar-Tipp: führ ein Haushaltsbuch."},
    {"start": 8.0, "end": 11.0, "text": "Und schau dir deine Daueraufträge an."},
]


def test_untertitel_gilt_als_gesprochen():
    assert gesprochen_aehnlichkeit("Spar-Tipp: führ ein Haushaltsbuch", SEGS, 0, 3) >= 80


def test_eingeblendete_zahlen_gelten_nicht_als_gesprochen():
    assert gesprochen_aehnlichkeit("50/30/20-Regel", SEGS, 4, 8) < 80


def test_zeitfenster_zaehlt():
    # Daueraufträge werden erst ab 8 s gesagt, nicht bei 0-3 s
    assert gesprochen_aehnlichkeit("Daueraufträge prüfen", SEGS, 0, 3) < 80


@pytest.mark.parametrize("t", ["Untertitel im Auftrag des ZDF, 2021", "Vielen Dank fürs Zuschauen!", "♪♪", "[Musik]"])
def test_halluzinationen(t):
    assert ist_halluzination(t)


def test_echter_satz_ist_keine_halluzination():
    assert not ist_halluzination("Danke, dass ihr bei der Prüfung an Netzpläne denkt.")


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@pytest.fixture
def folie(tmp_path):
    if not shutil.which("ffmpeg") or not Path(FONT).exists():
        pytest.skip("ffmpeg oder Schrift fehlt")
    out = tmp_path / "folie.mp4"
    def dt(text, a, b):
        return (f"drawtext=fontfile={FONT}:text='{text}':fontsize=40:fontcolor=white:borderw=3:"
                f"bordercolor=black:x=(w-tw)/2:y=500:enable='between(t,{a},{b - 0.01})'")
    vf = ",".join([dt("Spar-Tipp\\: Haushaltsbuch", 0, 4), dt("50/30/20-Regel", 4, 8),
                   dt("Daueraufträge prüfen", 8, 12),
                   f"drawtext=fontfile={FONT}:text='@csvundco':fontsize=30:fontcolor=white:x=40:y=1150"])
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "color=c=0x14213D:s=720x1280:r=30:d=12",
                    "-vf", vf, "-c:v", "libx264", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def test_video_ende_zu_ende(folie, monkeypatch, tmp_path):
    monkeypatch.setenv("UNSAID_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr("unsaid.sprache.transkribiere",
                        lambda *a, **k: ([Segment(**s) for s in SEGS], "de"))
    r = read(folie)
    texte = {s.text: s for s in r.screen_texts}
    assert texte["Spar-Tipp: Haushaltsbuch"].spoken
    assert texte["Spar-Tipp: Haushaltsbuch"].start == 0.0
    assert texte["50/30/20-Regel"].start == 4.0 and not texte["50/30/20-Regel"].spoken
    assert texte["@csvundco"].kind == "handle"
    assert texte["Daueraufträge prüfen"].spoken  # wird ab 8 s auch gesagt
    assert r.only_on_screen == ["50/30/20-Regel"]
    assert r.meta["frames_read"] < 12  # Standbild-Frames übersprungen

    # zweiter Lauf kommt aus dem Cache
    monkeypatch.setattr("unsaid.sprache.transkribiere", lambda *a, **k: pytest.fail("Cache nicht benutzt"))
    assert sichte(folie).only_on_screen == r.only_on_screen


def test_ordner_mit_videos_braucht_read_all(folie):
    with pytest.raises(ValueError, match="read_all"):
        read(folie.parent)


def test_finde_medien_unterordner_ist_slidefolge(tmp_path):
    (tmp_path / "post1").mkdir()
    (tmp_path / "post1" / "1.jpg").write_bytes(b"x")
    (tmp_path / "post1" / "2.jpg").write_bytes(b"x")
    (tmp_path / "clip.mp4").write_bytes(b"x")
    assert sorted(p.name for p in kern.finde_medien(tmp_path)) == ["clip.mp4", "post1"]


def test_stummes_video_behaelt_textkarten():
    st = kern.ScreenText("4. Prompt caching", 0.0, 10.0, 0.99, 0.4, None, "text", False, 0, busy=True)
    assert not kern._ist_overlay(st)               # mit Sprache: gezeigte Seite, kein Overlay
    assert kern._ist_overlay(st, stumm=True)       # ohne Sprache: der Text ist der Inhalt
    r = kern._baue("x.mp4", "0" * 64, "video", 10.0, None, [], [st])
    assert r.only_on_screen == ["4. Prompt caching"]
