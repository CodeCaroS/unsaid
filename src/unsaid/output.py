"""Result as Markdown, for reading and as input for a language model."""

from __future__ import annotations

import re
from pathlib import Path

from .core import Result

# Lines that would start a heading, list item or quote. Captions and transcripts are someone
# else's text: they must not be able to add a section or a highlighted "only on screen" item.
_BLOCK_START = re.compile(r"^(\s*)(#{1,6}|[>*+-]|\d+(?=[.)]))(?=[\s.)]|$)")


def plain(text: str) -> str:
    """Free text for the Markdown output, with block markers at line starts escaped."""
    return "\n".join(_BLOCK_START.sub(_escape_marker, line) for line in text.splitlines())


def _escape_marker(m: re.Match) -> str:
    indent, marker = m.group(1), m.group(2)
    # "1." becomes "1\." (the digits stay readable), "#", "-", ">" get a leading backslash
    return f"{indent}{marker}\\" if marker[0].isdigit() else f"{indent}\\{marker}"


def _time(t: float | None) -> str:
    if t is None:
        return ""
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


def _pages(r: Result) -> str:
    n = r.meta.get("page_count", len(r.pages))
    return "1 page" if n == 1 else f"{n} pages"


def to_markdown(r: Result) -> str:
    z = [f"# {Path(r.source).name or r.source}", ""]
    info = [r.kind.upper() if r.kind == "pdf" else r.kind]
    if r.kind == "pdf":
        info.append(_pages(r))
    if r.duration:
        info.append(_time(r.duration))
    if r.language:
        info.append(r.language)
    z += [" · ".join(info), ""]
    if r.meta.get("url"):
        z += [f"Source: {r.meta['url']}", ""]
    if r.meta.get("transcript_error"):
        so = "" if r.kind == "audio" else ", so the texts below may also be said"
        z += [f"> Speech not read{so}: {plain(r.meta['transcript_error'])}", ""]
    if r.meta.get("description"):
        z += ["## Description", "", plain(r.meta["description"]), ""]

    if r.only_on_screen:
        # Without a transcript nothing is known to be unsaid
        z += ["## On screen" if r.meta.get("transcript_error") else "## Only on screen", ""]
        z += [f"- {t}" for t in r.only_on_screen]
        z.append("")

    if r.transcript:
        z += ["## Spoken", "", plain(r.transcript), ""]
    elif r.kind == "audio" and not r.meta.get("transcript_error"):
        z += ["No speech was found in this recording.", ""]

    handles = sorted({s.text for s in r.screen_texts if s.kind == "handle"})
    if handles:
        z += ["## Mentioned accounts", "", ", ".join(handles), ""]

    pages = [s for s in r.screen_texts if s.busy and not s.spoken]
    if pages:
        z += ["## Pages shown", "", "Text from screen recordings and screenshots in the video, grouped by moment.", ""]
        groups: dict[int, list[str]] = {}
        for s in pages:
            groups.setdefault(int(s.start or 0), []).append(s.text)
        for t, lines in sorted(groups.items()):
            z.append(f"- `{_time(t)}` " + " / ".join(lines))
        z.append("")

    if r.kind in ("video", "audio") and r.timeline:
        z += ["## Timeline", ""]
        for e in r.timeline:
            mark = "🗣" if e["source"] == "speech" else "▣"
            z.append(f"- `{_time(e['t'])}` {mark} {e['text']}")
        z.append("")
    elif r.kind == "pdf":
        z += ["## Pages", ""]
        for page in r.pages:
            note = " · read with OCR" if page["source"] == "ocr" else ""
            z += [f"### Page {page['page']}{note}", ""]
            z += [plain(page["text"]) if page["text"].strip() else "(no text on this page)", ""]
        if r.meta.get("pages_skipped"):
            z += [f"> {r.meta['pages_skipped']} more pages not read (limit UNSAID_PDF_MAX_PAGES)", ""]
        if r.meta.get("needs_ocr"):
            z += [f"> {r.meta['needs_ocr']} pages have no text layer; run again with OCR to read them", ""]
        if r.meta.get("chars_cut"):
            z += [f"> {r.meta['chars_cut']} characters cut: the text was longer than unsaid keeps per PDF", ""]
    elif r.kind == "slides":
        z += ["## Slides", ""]
        current = None
        for s in r.screen_texts:
            if s.image != current:
                current = s.image
                z += ["", f"**{current}**"]
            z.append(f"- {s.text}")
        z.append("")
    return "\n".join(z)
