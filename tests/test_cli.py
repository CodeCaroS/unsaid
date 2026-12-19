"""Command line and result files, with real OCR on a generated image."""

import json

import pytest

from unsaid import __version__, cli
from unsaid.ocr import load_image


def test_version(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["--version"])
    assert e.value.code == 0 and __version__ in capsys.readouterr().out


def test_image_end_to_end(text_image, tmp_path):
    out = tmp_path / "results"
    assert cli.main([str(text_image), "--out", str(out), "--no-transcript"]) == 0
    md = next(out.glob("slide-*.md")).read_text("utf-8")
    data = json.loads(next(out.glob("slide-*.json")).read_text("utf-8"))
    assert data["kind"] == "image" and data["schema"] == "unsaid/1"
    assert data["only_on_screen"] == ["Plan the top 3 tasks"]  # handles are not "content"
    assert {s["kind"] for s in data["screen_texts"]} == {"text", "handle"}
    assert "## Only on screen" in md and "## Mentioned accounts" in md
    index = [json.loads(x) for x in (out / "index.jsonl").read_text().splitlines()]
    assert index[0]["only_on_screen"] == 1


def test_nothing_found(tmp_path, capsys):
    (tmp_path / "notes.txt").write_text("x")
    assert cli.main([str(tmp_path)]) == 1
    assert "No images or videos" in capsys.readouterr().err


def test_heic_is_readable(text_image, tmp_path):
    from PIL import Image
    from pillow_heif import register_heif_opener

    register_heif_opener()
    heic = tmp_path / "photo.heic"
    Image.open(text_image).save(heic)
    assert load_image(str(heic)).shape[:2] == (1280, 720)
