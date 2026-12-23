"""What FFmpeg and OpenCV may open: real media files, and nothing they point to."""

import shutil
import struct
import subprocess
import sys
import zlib

import pytest

from unsaid import video
from unsaid.ocr import load_image
from unsaid.speech import has_audio

HLS = "#EXTM3U\n#EXT-X-TARGETDURATION:3\n#EXTINF:2,\nreal.mkv\n#EXT-X-ENDLIST\n"
CONCAT = "ffconcat version 1.0\nfile real.mkv\n"


@pytest.fixture
def real(tmp_path):
    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg missing")
    f = tmp_path / "real.mkv"
    source = ["-f", "lavfi", "-i", "testsrc=d=2:s=160x120:r=5", "-f", "lavfi", "-i", "sine=d=2", "-shortest"]
    subprocess.run(["ffmpeg", "-loglevel", "error", *source, str(f)], check=True)
    return f


@pytest.mark.parametrize("name", ["clip.mp4", "clip.mov", "clip.webm", "clip.avi", "clip.mkv"])
def test_real_videos_are_read(real, name):
    f = real.with_name(name)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(real), str(f)], check=True)
    assert sum(1 for _ in video.frames(str(f), 1)) == 2 and has_audio(str(f))


@pytest.mark.parametrize("name", ["s.mp3", "s.m4a", "s.aac", "s.wav", "s.ogg", "s.opus", "s.flac"])
def test_real_sound_is_read(real, name):
    f = real.with_name(name)
    subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(real), "-vn", str(f)], check=True)
    assert has_audio(str(f))


@pytest.mark.parametrize("text", [HLS, CONCAT])
def test_lists_that_point_to_other_files_are_refused(real, text):
    f = real.with_name("clip.mp4")
    f.write_text(text)
    with pytest.raises(ValueError):
        next(video.frames(str(f), 1))
    assert not has_audio(str(f))


def test_the_pixel_limit_holds_when_opencv_is_imported_first():
    """OpenCV reads the limit once. The worker imports it before unsaid.ocr when its first job is a PDF."""
    code = "import unsaid, cv2, os, sys; sys.exit(os.environ['OPENCV_IO_MAX_IMAGE_PIXELS'] != '210000000')"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0


def test_huge_images_are_refused_before_decoding(tmp_path):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", 30_000, 30_000, 1, 0, 0, 0, 0)  # 900 megapixels, a few bytes
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(b"")) + chunk(b"IEND", b"")
    f = tmp_path / "huge.png"
    f.write_bytes(png)
    with pytest.raises(ValueError, match="too large"):
        load_image(str(f))
