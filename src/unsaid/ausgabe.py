"""Ergebnis als Markdown, zum Lesen und als Eingabe für ein Sprachmodell."""

from __future__ import annotations

from .kern import Result


def _zeit(t: float | None) -> str:
    if t is None:
        return ""
    m, s = divmod(int(t), 60)
    return f"{m}:{s:02d}"


def als_markdown(r: Result) -> str:
    z = [f"# {r.source}", ""]
    info = [r.kind]
    if r.duration:
        info.append(_zeit(r.duration))
    if r.language:
        info.append(r.language)
    z += [" · ".join(info), ""]
    if r.meta.get("url"):
        z += [f"Quelle: {r.meta['url']}", ""]
    if r.meta.get("transcript_error"):
        z += [f"> Kein Transkript: {r.meta['transcript_error']}", ""]
    if r.meta.get("beschreibung"):
        z += ["## Beschreibung", "", r.meta["beschreibung"], ""]

    if r.only_on_screen:
        z += ["## Nur eingeblendet", ""]
        z += [f"- {t}" for t in r.only_on_screen]
        z.append("")

    if r.transcript:
        z += ["## Gesprochen", "", r.transcript, ""]

    handles = sorted({s.text for s in r.screen_texts if s.kind == "handle"})
    if handles:
        z += ["## Erwähnte Accounts", "", ", ".join(handles), ""]

    seiten = [s for s in r.screen_texts if s.busy and not s.spoken]
    if seiten:
        z += ["## Gezeigte Seiten", "", "Text aus Bildschirmaufnahmen und Screenshots im Video, zusammengefasst pro Moment.", ""]
        gruppen: dict[int, list[str]] = {}
        for s in seiten:
            gruppen.setdefault(int(s.start or 0), []).append(s.text)
        for t, zeilen in sorted(gruppen.items()):
            z.append(f"- `{_zeit(t)}` " + " / ".join(zeilen))
        z.append("")

    if r.kind == "video" and r.timeline:
        z += ["## Zeitachse", ""]
        for e in r.timeline:
            marke = "🗣" if e["source"] == "speech" else "▣"
            z.append(f"- `{_zeit(e['t'])}` {marke} {e['text']}")
        z.append("")
    elif r.kind == "slides":
        z += ["## Folien", ""]
        aktuell = None
        for s in r.screen_texts:
            if s.image != aktuell:
                aktuell = s.image
                z += ["", f"**{aktuell}**"]
            z.append(f"- {s.text}")
        z.append("")
    return "\n".join(z)
