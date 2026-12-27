from pathlib import Path

import pytest

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


@pytest.fixture(autouse=True)
def isolated_dirs(tmp_path, monkeypatch):
    """No test touches the real home, cache or results folders."""
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("UNSAID_OUTPUT", str(tmp_path / "out"))
    names = ("UNSAID_ALLOWED_HOSTS", "UNSAID_ALLOW_PRIVATE", "UNSAID_PASSWORD", "UNSAID_WEB_HOSTS", "UNSAID_KEEP_MEDIA")
    proxies = ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy", "ALL_PROXY", "all_proxy")
    for name in names + proxies:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr("unsaid.jobs.online", lambda: True)  # a failed download asks for real names
    monkeypatch.setattr("unsaid.jobs.RETRY_WAITS", (0, 0))  # a failing job is tried again at once


@pytest.fixture
def text_image(tmp_path):
    """A 720x1280 image with two lines of overlay text, like a photo-carousel slide."""
    if not Path(FONT).exists():
        pytest.skip("DejaVu font missing")
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (720, 1280), (20, 33, 61))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 48)
    draw.text((80, 400), "Plan the top 3 tasks", font=font, fill="white")
    draw.text((80, 1100), "@morningcoach", font=ImageFont.truetype(FONT, 32), fill="white")
    path = tmp_path / "slide.png"
    img.save(path)
    return path
