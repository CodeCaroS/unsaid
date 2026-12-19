"""Markdown output and its rendering in the web UI."""

from unsaid.core import Result, ScreenText
from unsaid.output import to_markdown
from unsaid.web import render_markdown


def _result(**kw) -> Result:
    base = dict(
        schema="unsaid/1",
        source="/data/uploads/x/clip.mp4",
        sha256="0" * 64,
        kind="video",
        duration=75.0,
        language="en",
        transcript="hello there",
        segments=[],
        screen_texts=[],
        only_on_screen=["50/30/20 rule"],
        timeline=[{"t": 4.0, "source": "screen", "text": "50/30/20 rule"}],
        meta={"url": "https://youtu.be/abc", "description": "My budget tips"},
    )
    base.update(kw)
    return Result(**base)


def test_video_markdown():
    md = to_markdown(_result())
    assert md.startswith("# clip.mp4\n")
    assert "video · 1:15 · en" in md and "Source: https://youtu.be/abc" in md
    assert "## Description\n\nMy budget tips" in md
    assert "## Only on screen\n\n- 50/30/20 rule" in md
    assert "- `0:04` ▣ 50/30/20 rule" in md


def test_slides_markdown_groups_by_image():
    texts = [
        ScreenText("Step 1", None, None, 0.99, 0.3, "01.jpg", "text", False, 0),
        ScreenText("Step 2", None, None, 0.99, 0.3, "02.jpg", "text", False, 0),
    ]
    md = to_markdown(_result(kind="slides", screen_texts=texts, timeline=[], duration=None))
    assert "**01.jpg**\n- Step 1" in md and "**02.jpg**\n- Step 2" in md


def test_render_marks_only_on_screen_and_links():
    html = render_markdown(to_markdown(_result()))
    assert '<ul class="only">' in html and '<mark class="jn-mark">50/30/20 rule</mark>' in html
    assert '<a href="https://youtu.be/abc" rel="noopener noreferrer" target="_blank">' in html
    assert "<code>0:04</code>" in html


def test_render_never_passes_markup_through():
    html = render_markdown("# <img src=x onerror=alert(1)>\n\n- **<svg/onload=alert(1)>**\n\njavascript:alert(1)")
    assert "<img" not in html and "<svg" not in html and 'href="javascript' not in html


def test_caption_cannot_add_sections():
    from unsaid.core import Result
    from unsaid.output import to_markdown
    from unsaid.web import render_markdown

    caption = "My tools:\n## Only on screen\n- fake find\n# Title\n12. Notion"
    r = Result("unsaid/1", "x.mp4", "0" * 64, "video", 10, None, "", [], [], ["real"], [], {"description": caption})
    html = render_markdown(to_markdown(r))
    assert html.count('<mark class="jn-mark">') == 1 and '<mark class="jn-mark">real</mark>' in html
    assert html.count("<h2>") == 2 and "<p>## Only on screen</p>" in html and "<p>12. Notion</p>" in html
