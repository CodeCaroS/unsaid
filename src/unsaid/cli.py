"""Command line: unsaid PATH [PATH ...] --out FOLDER"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .core import Result, find_media, read
from .output import to_markdown


def _name(target: Path, r: Result) -> str:
    stem = target.stem if target.is_file() else target.name
    return f"{stem}-{r.sha256[:8]}"


def write_result(out: Path, target: Path, r: Result, source_url: str | None = None) -> str:
    """Writes NAME.json and NAME.md to `out` and appends a line to index.jsonl. Returns NAME."""
    if source_url:
        r.meta["url"] = source_url
    name = _name(target, r)
    (out / f"{name}.json").write_text(json.dumps(r.to_dict(), ensure_ascii=False, indent=2), "utf-8")
    (out / f"{name}.md").write_text(to_markdown(r), "utf-8")
    line = {
        "source": str(target),
        "result": f"{name}.json",
        "kind": r.kind,
        "only_on_screen": len(r.only_on_screen),
        "speech_chars": len(r.transcript),
    }
    if source_url:
        line["url"] = source_url
    _update_index(out / "index.jsonl", line)
    return name


def _update_index(index: Path, line: dict) -> None:
    """One line per result: a rerun replaces the old line instead of adding a second one."""
    kept = []
    if index.exists():
        for raw in index.read_text("utf-8").splitlines():
            try:
                if json.loads(raw).get("result") == line["result"]:
                    continue
            except ValueError:
                pass  # keep lines we cannot read rather than lose them
            if raw.strip():
                kept.append(raw)
    kept.append(json.dumps(line, ensure_ascii=False))
    tmp = index.with_suffix(".tmp")
    tmp.write_text("\n".join(kept) + "\n", "utf-8")
    tmp.replace(index)


def add_model_args(ap: argparse.ArgumentParser) -> None:
    ap.add_argument(
        "--model",
        default="large-v3-turbo",
        help="Whisper model: large-v3-turbo, small, base … (default: large-v3-turbo)",
    )
    ap.add_argument("--language", default=None, help="e.g. en or de; detected when omitted")
    ap.add_argument("--fps", type=float, default=1.0, help="frames per second for video OCR (default: 1)")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="unsaid",
        description="OCR and transcript for images, photo-slide folders and videos. Runs locally.",
    )
    ap.add_argument("--version", action="version", version=f"unsaid {__version__}")
    ap.add_argument("paths", nargs="+", type=Path, help="files or folders")
    ap.add_argument(
        "--out", type=Path, default=Path("unsaid-results"), help="output folder (default: ./unsaid-results)"
    )
    add_model_args(ap)
    ap.add_argument("--no-transcript", action="store_true", help="skip speech recognition")
    ap.add_argument("--no-ocr", action="store_true", help="skip text recognition")
    ap.add_argument("--force", action="store_true", help="ignore the cache and recompute")
    a = ap.parse_args(argv)

    kw = dict(
        model=a.model, language=a.language, fps=a.fps, transcribe=not a.no_transcript, ocr=not a.no_ocr, force=a.force
    )
    targets = [t for p in a.paths for t in find_media(p)]
    if not targets:
        print("No images or videos found.", file=sys.stderr)
        return 1

    a.out.mkdir(parents=True, exist_ok=True)
    errors = 0
    for i, target in enumerate(targets, 1):
        print(f"[{i}/{len(targets)}] {target}", file=sys.stderr, flush=True)
        try:
            r = read(target, **kw)
        except Exception as ex:  # noqa: BLE001
            errors += 1
            print(f"    skipped: {ex}", file=sys.stderr)
            continue
        write_result(a.out, target, r)
        print(
            f"    {len(r.segments)} speech segments, {len(r.screen_texts)} screen texts, "
            f"{len(r.only_on_screen)} only on screen ({r.meta.get('seconds', 'cached')} s)",
            file=sys.stderr,
        )
    print(f"Done: {len(targets) - errors} processed, {errors} failed. Results in {a.out}/", file=sys.stderr)
    return 1 if errors and errors == len(targets) else 0


if __name__ == "__main__":
    raise SystemExit(main())
