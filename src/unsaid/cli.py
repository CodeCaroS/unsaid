"""Kommandozeile: unsaid PFAD [PFAD ...] --aus ORDNER"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .ausgabe import als_markdown
from .kern import Result, finde_medien, read


def _name(ziel: Path, r: Result) -> str:
    stamm = ziel.stem if ziel.is_file() else ziel.name
    return f"{stamm}-{r.sha256[:8]}"


def schreibe_ergebnis(aus: Path, ziel: Path, r: Result, quelle_url: str | None = None) -> str:
    """Schreibt NAME.json und NAME.md nach `aus` und hängt eine Zeile an index.jsonl. Gibt NAME zurück."""
    if quelle_url:
        r.meta["url"] = quelle_url
    name = _name(ziel, r)
    (aus / f"{name}.json").write_text(json.dumps(r.to_dict(), ensure_ascii=False, indent=2), "utf-8")
    (aus / f"{name}.md").write_text(als_markdown(r), "utf-8")
    zeile = {"source": str(ziel), "result": f"{name}.json", "kind": r.kind,
             "only_on_screen": len(r.only_on_screen), "speech_chars": len(r.transcript)}
    if quelle_url:
        zeile["url"] = quelle_url
    with (aus / "index.jsonl").open("a", encoding="utf-8") as idx:
        idx.write(json.dumps(zeile, ensure_ascii=False) + "\n")
    return name


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="unsaid",
        description="OCR und Transkript für Bilder, Fotoslide-Ordner und Videos. Läuft lokal.",
    )
    ap.add_argument("pfade", nargs="+", type=Path, help="Dateien oder Ordner")
    ap.add_argument("--aus", type=Path, default=Path("unsaid-ergebnis"), help="Zielordner (Standard: ./unsaid-ergebnis)")
    ap.add_argument("--modell", default="large-v3-turbo", help="Whisper-Modell: large-v3-turbo, small, base … (Standard: large-v3-turbo)")
    ap.add_argument("--sprache", default=None, help="z. B. de oder en; ohne Angabe automatisch")
    ap.add_argument("--fps", type=float, default=1.0, help="Frames pro Sekunde für Video-OCR (Standard: 1)")
    ap.add_argument("--ohne-transkript", action="store_true")
    ap.add_argument("--ohne-ocr", action="store_true")
    ap.add_argument("--neu", action="store_true", help="Cache ignorieren und neu rechnen")
    a = ap.parse_args(argv)

    kw = dict(
        modell=a.modell, sprache=a.sprache, fps=a.fps,
        transkript=not a.ohne_transkript, ocr=not a.ohne_ocr, neu=a.neu,
    )
    ziele = [z for p in a.pfade for z in finde_medien(p)]
    if not ziele:
        print("Keine Bilder oder Videos gefunden.", file=sys.stderr)
        return 1

    a.aus.mkdir(parents=True, exist_ok=True)
    fehler = 0
    for i, ziel in enumerate(ziele, 1):
        print(f"[{i}/{len(ziele)}] {ziel}", file=sys.stderr, flush=True)
        try:
            r = read(ziel, **kw)
        except Exception as ex:  # noqa: BLE001
            fehler += 1
            print(f"    übersprungen: {ex}", file=sys.stderr)
            continue
        schreibe_ergebnis(a.aus, ziel, r)
        print(f"    {len(r.segments)} Sprachsegmente, {len(r.screen_texts)} Bildschirmtexte, "
              f"{len(r.only_on_screen)} nur eingeblendet ({r.meta.get('seconds', 'Cache')} s)", file=sys.stderr)
    print(f"Fertig: {len(ziele) - fehler} ausgewertet, {fehler} Fehler. Ergebnisse in {a.aus}/", file=sys.stderr)
    return 1 if fehler and fehler == len(ziele) else 0


if __name__ == "__main__":
    raise SystemExit(main())
