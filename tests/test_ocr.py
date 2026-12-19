"""Joining captions that wrap over several lines, without gluing list items together."""

from pathlib import Path

import pytest

from unsaid.ocr import Line, merge_wrapped, read_image

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _line(text, x0, y0, x1, h=40):
    return Line(text, 0.95, [[x0, y0], [x1, y0], [x1, y0 + h], [x0, y0 + h]])


def _texts(lines):
    return [z.text for z in merge_wrapped(lines)]


def test_centred_caption_wrapped_after_open_word():
    lines = [_line("The 3 best tools for", 100, 400, 620), _line("Students", 260, 450, 460)]
    assert _texts(lines) == ["The 3 best tools for Students"]


def test_continuation_in_lower_case():
    lines = [_line("Diese App spart dir", 80, 400, 560), _line("jeden Tag eine Stunde", 80, 448, 600)]
    assert _texts(lines) == ["Diese App spart dir jeden Tag eine Stunde"]


def test_three_lines_become_one():
    lines = [
        _line("Stop using", 200, 300, 520),
        _line("spreadsheets for", 160, 348, 560),
        _line("your budget", 190, 396, 530),
    ]
    assert _texts(lines) == ["Stop using spreadsheets for your budget"]


def test_hyphenated_word():
    lines = [_line("Produktiv-", 100, 300, 400), _line("ität steigern", 100, 348, 440)]
    assert _texts(lines) == ["Produktivität steigern"]


@pytest.mark.parametrize(
    "items",
    [
        ["Notion", "Canva", "Obsidian"],
        ["1. Notion", "2. Canva", "3. Obsidian"],
        ["- Notion", "- Canva"],
    ],
)
def test_stacked_list_items_stay_apart(items):
    lines = [_line(t, 100, 300 + 48 * i, 340) for i, t in enumerate(items)]
    assert _texts(lines) == items


def test_heading_and_smaller_text_stay_apart():
    lines = [_line("Tip of the day", 100, 200, 500, h=70), _line("drink more water", 100, 280, 480, h=36)]
    assert len(merge_wrapped(lines)) == 2


def test_lines_far_apart_stay_apart():
    lines = [_line("Save this for", 100, 200, 400), _line("later", 100, 900, 220)]
    assert len(merge_wrapped(lines)) == 2


def test_merged_box_spans_both_lines():
    [m] = merge_wrapped([_line("Save this for", 100, 200, 400), _line("later", 200, 248, 300)])
    assert m.box[0][1] == 200 and m.box[2][1] == 288


def test_real_image(tmp_path):
    if not Path(FONT).exists():
        pytest.skip("DejaVu font missing")
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (720, 1280), (20, 33, 61))
    draw = ImageDraw.Draw(img)
    font = ImageFont.truetype(FONT, 46)
    for i, t in enumerate(["The best free apps for", "students in 2026"]):
        w = draw.textlength(t, font=font)
        draw.text(((720 - w) / 2, 500 + 60 * i), t, font=font, fill="white")
    path = tmp_path / "wrapped.png"
    img.save(path)
    texts = [z.text for z in read_image(str(path))]
    assert len(texts) == 1 and texts[0].lower().startswith("the best free apps for students")
