"""PDFs: the text layer where a page has one, OCR where a page is only a picture (a scan, a photo).

PDFs come from strangers, so this module only reads, and it reads in a child process:
- PDFium (through pypdfium2) is built without JavaScript (V8) and XFA; forms are never drawn or
  filled, attachments never extracted.
- The child process has a time limit and, on Linux, a memory limit. A PDF that hangs PDFium or
  makes it crash ends that process only: the job fails with a message and the worker goes on.
- Pages are rendered only when their text layer is empty or unreadable, and never above MAX_PIXELS.
- Text is capped per page and per document, so one PDF cannot fill the disk or the result page.

Settings (environment variables):
    UNSAID_PDF_MAX_PAGES    pages read per PDF (default: 500); later pages are skipped and counted
    UNSAID_PDF_TIMEOUT      seconds one PDF may take, OCR included (default: 900)
    UNSAID_PDF_MEMORY_MB    memory limit of the child process on Linux (default: 4096, 0 = none)
"""

from __future__ import annotations

import multiprocessing
import os
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

MAGIC = b"%PDF-"
DPI = 200  # enough for RapidOCR on body text; more only costs time
MAX_PIXELS = 12_000_000  # per rendered page: an A3 page at 200 dpi is about 7.7 million
MAX_SIDE = 8000  # pixels; a page "100 m long" must not become one huge bitmap
MIN_CHARS = 20  # fewer letters and digits in the text layer: the page is a picture (a scan)
MAX_PAGE_CHARS = 100_000  # a dense page of text has about 5,000
MAX_TOTAL_CHARS = 2_000_000
THREADS = 4  # for OCR in the child process
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\ufffe\uffff]")


class PDFError(ValueError):
    """A PDF that cannot be read: broken, password-protected, too slow, or not a PDF at all.

    Retrying does not help, so the queue marks such a job as failed right away."""


@dataclass
class Page:
    number: int  # from 1
    text: str
    source: str  # "text" (the PDF's own text layer) | "ocr" (read from the rendered page) | "empty"


@dataclass
class Document:
    pages: list[Page]
    page_count: int  # pages in the file, including skipped ones
    skipped: int = 0  # pages beyond UNSAID_PDF_MAX_PAGES
    needs_ocr: int = 0  # pages without a text layer that were not read because OCR was off
    chars_cut: int = 0  # characters dropped by the text caps
    title: str | None = None  # from the document information, when there is one
    notes: list[str] = field(default_factory=list)


def _env_int(name: str, default: int, low: int = 0) -> int:
    try:
        return max(low, int(os.environ.get(name, default)))
    except ValueError:
        return default


def max_pages() -> int:
    return _env_int("UNSAID_PDF_MAX_PAGES", 500, low=1)


def looks_like_pdf(head: bytes) -> bool:
    """True when the first kilobyte holds the PDF header (readers accept leading junk up to there)."""
    return MAGIC in head[:1024]


def clean(text: str) -> str:
    """Text from a text layer as plain lines: Unix line ends, no control characters, no runs of blank lines."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x02", "")  # \x02: PDFium's soft hyphen
    text = _CONTROL.sub("", text)
    lines = [line.rstrip() for line in text.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip("\n")


def _letters(text: str) -> int:
    return sum(c.isalnum() for c in text)


def readable(text: str) -> bool:
    """Enough real text on a page. A broken font map gives "\ufffd" or private-use characters instead."""
    if _letters(text) < MIN_CHARS:
        return False
    visible = [c for c in text if not c.isspace()]
    junk = sum(c == "\ufffd" or unicodedata.category(c) in ("Co", "Cn") for c in visible)
    return junk <= 0.3 * len(visible)


# ---------------------------------------------------------------- reading, inside the child process


def _open(path: str):
    import pypdfium2 as pdfium

    p = Path(path)
    with p.open("rb") as fh:
        if not looks_like_pdf(fh.read(1024)):
            raise PDFError(f"{p.name} is not a PDF")
    try:
        return pdfium.PdfDocument(str(p))
    except pdfium.PdfiumError as ex:
        if "password" in str(ex).lower():
            raise PDFError(f"{p.name} is password-protected; remove the password and add it again") from ex
        raise PDFError(f"{p.name} cannot be read ({ex})") from ex


def _scale(width_pt: float, height_pt: float) -> float:
    """Render scale for a page: DPI, but within MAX_PIXELS and MAX_SIDE."""
    w, h = max(abs(width_pt), 1.0), max(abs(height_pt), 1.0)
    return max(min(DPI / 72, (MAX_PIXELS / (w * h)) ** 0.5, MAX_SIDE / max(w, h)), 0.01)


def _render(page, width: int | None = None) -> np.ndarray:
    """One page as a BGR image for OpenCV and RapidOCR; with width, about that wide (previews)."""
    w, h = page.get_size()
    scale = _scale(w, h) if width is None else min(_scale(w, h), width / max(abs(w), 1.0))
    bitmap = page.render(scale=scale, may_draw_forms=False)
    try:
        rgb = np.asarray(bitmap.to_pil().convert("RGB"))
    finally:
        bitmap.close()
    return np.ascontiguousarray(rgb[:, :, ::-1])


def _page_text(page) -> str:
    textpage = page.get_textpage()
    try:
        return clean(textpage.get_text_bounded())
    finally:
        textpage.close()


def _title(doc) -> str | None:
    try:
        t = clean(str(doc.get_metadata_dict().get("Title") or "")).replace("\n", " ").strip()
    except Exception:  # noqa: BLE001 - the title is a nicety
        return None
    return t[:200] or None


def read_here(path: str, ocr: bool = True, limit: int | None = None) -> Document:
    """Reads a PDF in this process. Use read_pdf(), which runs this in a child process."""
    from .ocr import read_image

    limit = limit or max_pages()
    doc = _open(path)
    try:
        count = len(doc)
        out = Document([], count, skipped=max(0, count - limit), title=_title(doc))
        budget = MAX_TOTAL_CHARS
        for i in range(min(count, limit)):
            page = doc[i]
            try:
                text, source = _page_text(page), "text"
                if not readable(text):
                    if ocr:
                        seen = "\n".join(line.text for line in read_image(_render(page)))
                        junk = _letters(text) >= MIN_CHARS  # enough characters, but a broken font map
                        if _letters(seen) > _letters(text) or (junk and seen.strip()):
                            text, source = seen, "ocr"
                    else:
                        out.needs_ocr += 1
            finally:
                page.close()
            keep = min(len(text), MAX_PAGE_CHARS, budget)
            out.chars_cut += len(text) - keep
            text = text[:keep]
            budget -= keep
            out.pages.append(Page(i + 1, text, source if text.strip() else "empty"))
        return out
    finally:
        doc.close()


def preview_here(path: str, width: int = 360) -> bytes | None:
    """Page 1 as a small JPEG, for the library grid."""
    import cv2

    doc = _open(path)
    try:
        if not len(doc):
            return None
        page = doc[0]
        try:
            img = _render(page, width=width)
        finally:
            page.close()
    finally:
        doc.close()
    ok, data = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, 80])
    return data.tobytes() if ok else None


# ---------------------------------------------------------------- the child process


def _limit_memory(mb: int) -> None:
    try:
        import resource
    except ImportError:  # Windows: no rlimits, the time limit still applies
        return
    if mb > 0:
        size = mb * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (size, size))


def _calm_down() -> None:
    """Fewer threads and malloc arenas: each costs address space, and the memory limit counts that."""
    for name in ("UNSAID_OCR_THREADS", "OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
        os.environ.setdefault(name, str(THREADS))
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").mallopt(-8, 2)  # M_ARENA_MAX = 2 (glibc only)
    except (OSError, AttributeError):
        pass


def _child(conn, func, args: tuple, memory_mb: int) -> None:
    try:
        _calm_down()
        _limit_memory(memory_mb)
        conn.send(("ok", func(*args)))
    except PDFError as ex:
        conn.send(("pdf", str(ex)))
    except BaseException as ex:  # noqa: BLE001 - everything goes back to the parent as text
        text = f"{type(ex).__name__}: {ex}"
        if isinstance(ex, MemoryError) or "bad_alloc" in text:  # onnxruntime reports it as its own error
            text = f"needs more than {memory_mb} MB of memory (UNSAID_PDF_MEMORY_MB)"
        conn.send(("pdf", text[:400]))
    finally:
        conn.close()


def isolated(func, args: tuple, timeout: float, memory_mb: int | None = None):
    """Runs func(*args) in a fresh child process and returns its result.

    Raises PDFError for every failure: an error in the child, more than `timeout` seconds, running
    out of memory, or the child dying (a crash in PDFium)."""
    memory_mb = _env_int("UNSAID_PDF_MEMORY_MB", 4096) if memory_mb is None else memory_mb
    ctx = multiprocessing.get_context("spawn")  # no fork: a clean process, also on Linux
    parent, child = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_child, args=(child, func, args, memory_mb), daemon=True)
    proc.start()
    child.close()
    try:
        if not parent.poll(timeout):
            raise PDFError(f"reading the PDF took longer than {round(timeout)} s (UNSAID_PDF_TIMEOUT)")
        try:
            status, value = parent.recv()
        except EOFError:
            proc.join(5)
            raise PDFError(f"the PDF reader crashed (exit code {proc.exitcode}); the file is probably broken") from None
    finally:
        if proc.is_alive():
            proc.kill()
        proc.join(5)
        parent.close()
    if status == "ok":
        return value
    raise PDFError(value)  # the same file fails the same way again: no retries


def read_pdf(path: str | os.PathLike, ocr: bool = True, limit: int | None = None) -> Document:
    """Text per page, read in a child process with time and memory limits.

    Pages whose text layer is empty or unreadable are rendered and read with OCR (when ocr is on)."""
    timeout = _env_int("UNSAID_PDF_TIMEOUT", 900, low=1)
    return isolated(read_here, (str(path), ocr, limit or max_pages()), timeout)


def preview(path: str | os.PathLike, width: int = 360) -> bytes | None:
    """Page 1 as a small JPEG, or None when that fails. Also in a child process."""
    try:
        return isolated(preview_here, (str(path), width), timeout=60)
    except (PDFError, OSError):
        return None
