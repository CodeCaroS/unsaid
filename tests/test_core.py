"""Tests without a Whisper model: transcription is replaced, OCR runs for real."""

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from unsaid import core, read
from unsaid.core import spoken_similarity
from unsaid.output import to_markdown
from unsaid.speech import Segment, is_hallucination

SEGS = [
    {"start": 0.0, "end": 3.5, "text": "My first money tip: keep a budget book."},
    {"start": 8.0, "end": 11.0, "text": "And check your standing orders."},
]


def test_subtitles_count_as_spoken():
    assert spoken_similarity("Money tip: keep a budget book", SEGS, 0, 3) >= 80


def test_overlaid_numbers_do_not_count_as_spoken():
    assert spoken_similarity("50/30/20 rule", SEGS, 4, 8) < 80


def test_time_window_matters():
    # standing orders are only mentioned from 8 s on, not at 0-3 s
    assert spoken_similarity("Check standing orders", SEGS, 0, 3) < 80


@pytest.mark.parametrize(
    "t", ["Untertitel im Auftrag des ZDF, 2021", "Vielen Dank fürs Zuschauen!", "Thanks for watching!", "♪♪", "[Music]"]
)
def test_hallucinations(t):
    assert is_hallucination(t)


def test_real_sentence_is_no_hallucination():
    assert not is_hallucination("Thanks to everyone who thinks of network plans in the exam.")


FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@pytest.fixture
def slide_video(tmp_path):
    if not shutil.which("ffmpeg") or not Path(FONT).exists():
        pytest.skip("ffmpeg or font missing")
    out = tmp_path / "slides.mp4"

    def dt(text, a, b):
        return (
            f"drawtext=fontfile={FONT}:text='{text}':fontsize=40:fontcolor=white:borderw=3:"
            f"bordercolor=black:x=(w-tw)/2:y=500:enable='between(t,{a},{b - 0.01})'"
        )

    vf = ",".join(
        [
            dt("Money tip\\: keep a budget book", 0, 4),
            dt("50/30/20 rule", 4, 8),
            dt("Check standing orders", 8, 12),
            f"drawtext=fontfile={FONT}:text='@budgetcoach':fontsize=30:fontcolor=white:x=40:y=1150",
        ]
    )
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x14213D:s=720x1280:r=30:d=12",
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(out),
        ],
        check=True,
    )
    return out


def test_video_end_to_end(slide_video, monkeypatch, tmp_path):
    monkeypatch.setenv("UNSAID_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr("unsaid.speech.transcribe", lambda *a, **k: ([Segment(**s) for s in SEGS], "en"))
    r = read(slide_video)
    texts = {s.text: s for s in r.screen_texts}
    assert texts["Money tip: keep a budget book"].spoken
    assert texts["Money tip: keep a budget book"].start == 0.0
    assert texts["50/30/20 rule"].start == 4.0 and not texts["50/30/20 rule"].spoken
    assert texts["@budgetcoach"].kind == "handle"
    assert texts["Check standing orders"].spoken  # said from 8 s on
    assert r.only_on_screen == ["50/30/20 rule"]
    assert r.meta["frames_read"] < 12  # still frames skipped

    # the second run comes from the cache
    monkeypatch.setattr("unsaid.speech.transcribe", lambda *a, **k: pytest.fail("cache not used"))
    assert read(slide_video).only_on_screen == r.only_on_screen


def test_folder_with_videos_needs_read_all(slide_video):
    with pytest.raises(ValueError, match="read_all"):
        read(slide_video.parent)


def test_subfolder_is_a_slide_set(tmp_path):
    (tmp_path / "post1").mkdir()
    (tmp_path / "post1" / "1.jpg").write_bytes(b"x")
    (tmp_path / "post1" / "2.jpg").write_bytes(b"x")
    (tmp_path / "clip.mp4").write_bytes(b"x")
    assert sorted(p.name for p in core.find_media(tmp_path)) == ["clip.mp4", "post1"]


def test_photo_post_music_file_is_audio_not_video(tmp_path):
    (tmp_path / "1.jpg").write_bytes(b"x")
    (tmp_path / "2.jpg").write_bytes(b"x")
    (tmp_path / "sound.mp4").write_bytes(b"x")
    images, audio, videos, _ = core._scan_dir(tmp_path)
    assert len(images) == 2 and [a.name for a in audio] == ["sound.mp4"] and not videos
    assert [p.name for p in core.find_media(tmp_path)] == [tmp_path.name]  # one slide set


def test_silent_video_keeps_text_cards():
    st = core.ScreenText("4. Prompt caching", 0.0, 10.0, 0.99, 0.4, None, "text", False, 0, busy=True)
    assert not core._is_overlay(st)  # with speech: a page shown, not an overlay
    assert core._is_overlay(st, silent=True)  # without speech: the text is the content
    r = core._build("x.mp4", "0" * 64, "video", 10.0, None, [], [st])
    assert r.only_on_screen == ["4. Prompt caching"]


@pytest.mark.parametrize("text", ["Wwwrirn", "WWWWW", "Vwwwrinn", "wwww Wwwrn"])
def test_waveform_noise_is_dropped(text):
    assert core.is_noise(text)


@pytest.mark.parametrize(
    "text", ["9 dB", "7dB", "GR -7.7 dB", "LIMITING", "HTTPS", "Sooo good", "CSS", "Brummen", "Notion", "4K"]
)
def test_real_text_stays(text):
    assert not core.is_noise(text)


def test_noise_never_becomes_a_find():
    lines = ["Wwwrirn", "WWWWW", "Vwwwrinn", "9 dB", "7dB", "LIMITING"]
    screen = [core.ScreenText(t, 1.0, 5.0, 0.9, 0.5, None, "text", False, 0) for t in lines]
    r = core._build("x.mp4", "0" * 64, "video", 10.0, None, [], screen)
    assert r.only_on_screen == ["9 dB", "7dB", "LIMITING"]
    assert [x["text"] for x in r.timeline] == ["9 dB", "7dB", "LIMITING"]


# ---------------------------------------------------------------- recordings


def _memo(path, seconds=2):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(b"\0\0" * 8000 * seconds)
    return path


def test_a_recording_gives_a_transcript(tmp_path, monkeypatch):
    monkeypatch.setattr("unsaid.speech.transcribe", lambda *a, **k: ([Segment(0.5, 1.5, "Buy milk")], "en"))
    r = read(_memo(tmp_path / "memo.wav"))
    assert (r.kind, r.duration, r.language, r.transcript) == ("audio", 2.0, "en", "Buy milk")
    md = to_markdown(r)
    assert "audio · 0:02 · en" in md and "## Spoken\n\nBuy milk" in md and "- `0:00` 🗣 Buy milk" in md


def test_a_recording_without_speech_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr("unsaid.speech.transcribe", lambda *a, **k: ([], None))
    assert "No speech was found" in to_markdown(read(_memo(tmp_path / "memo.wav")))

    def broken(*_a, **_k):
        raise OSError("no model")

    monkeypatch.setattr("unsaid.speech.transcribe", broken)
    md = to_markdown(read(_memo(tmp_path / "other.wav", 3)))
    assert "> Speech not read: OSError: no model" in md and "No speech was found" not in md


def test_a_recording_needs_speech_recognition(tmp_path):
    with pytest.raises(ValueError, match="turned off"):
        read(_memo(tmp_path / "memo.wav"), transcribe=False)


def test_a_text_file_named_like_a_recording_is_refused(tmp_path):
    (tmp_path / "memo.mp3").write_text("#EXTM3U\n/etc/passwd\n")
    with pytest.raises(ValueError, match="No sound found"):
        read(tmp_path / "memo.mp3")


def test_recordings_in_a_folder_are_read_one_by_one(tmp_path):
    for f in ("memo.wav", "talk/a.mp3", "talk/b.mp3", "post/1.jpg", "post/sound.m4a", "mix/clip.mp4", "mix/c.ogg"):
        (tmp_path / f).parent.mkdir(exist_ok=True)
        (tmp_path / f).write_bytes(b"x")
    found = sorted(p.relative_to(tmp_path).as_posix() for p in core.find_media(tmp_path))
    assert found == ["memo.wav", "mix/c.ogg", "mix/clip.mp4", "post", "talk/a.mp3", "talk/b.mp3"]
