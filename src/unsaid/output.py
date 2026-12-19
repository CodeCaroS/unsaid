"""Result as Markdown, for reading and as input for a language model."""

from __future__ import annotations

from pathlib import Path

from .core import Result


def _time(t: float | None) -> str:
    if t is None:
        return ""
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


def to_markdown(r: Result) -> str:
    z = [f"# {Path(r.source).name or r.source}", ""]
    info = [r.kind]
    if r.duration:
        info.append(_time(r.duration))
    if r.language:
        info.append(r.language)
    z += [" · ".join(info), ""]
    if r.meta.get("url"):
        z += [f"Source: {r.meta['url']}", ""]
    if r.meta.get("transcript_error"):
        z += [f"> No transcript: {r.meta['transcript_error']}", ""]
    if r.meta.get("description"):
        z += ["## Description", "", r.meta["description"], ""]

    if r.only_on_screen:
        z += ["## Only on screen", ""]
        z += [f"- {t}" for t in r.only_on_screen]
        z.append("")

    if r.transcript:
        z += ["## Spoken", "", r.transcript, ""]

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

    if r.kind == "video" and r.timeline:
        z += ["## Timeline", ""]
        for e in r.timeline:
            mark = "🗣" if e["source"] == "speech" else "▣"
            z.append(f"- `{_time(e['t'])}` {mark} {e['text']}")
        z.append("")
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
