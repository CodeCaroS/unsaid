"""PDFs: text layer, OCR for scanned pages, limits, and the child process that holds the reader."""

import ctypes
import http.server
import os
import threading
import time
from pathlib import Path

import pytest

from unsaid import core, jobs, pdf
from unsaid.core import read
from unsaid.net import UnsafeURL, fetch_file
from unsaid.output import to_markdown
from unsaid.pdf import PDFError

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"


def make_text_pdf(path: Path, pages: list[list[str]]) -> Path:
    """A PDF with a real text layer, one list of lines per page (standard font, no files needed)."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    doc = pdfium.PdfDocument.new()
    for lines in pages:
        page = doc.new_page(595, 842)
        for i, text in enumerate(lines):
            obj = raw.FPDFPageObj_NewTextObj(doc.raw, b"Helvetica", 14.0)
            buf = ctypes.create_string_buffer((text + "\x00").encode("utf-16-le"))
            raw.FPDFText_SetText(obj, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)))
            raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 72, 760 - 20 * i)
            raw.FPDFPage_InsertObject(page.raw, obj)
        raw.FPDFPage_GenerateContent(page.raw)
        page.close()
    doc.save(str(path))
    doc.close()
    return path


@pytest.fixture
def text_pdf(tmp_path):
    (tmp_path / "src").mkdir()
    return make_text_pdf(
        tmp_path / "src" / "notes.pdf",
        [["Hello from a real text layer.", "Grüße aus Köln", "# not a heading", "- not a list item"]],
    )


@pytest.fixture
def scan_pdf(tmp_path):
    """A page that is only a picture of text, like a scan."""
    if not Path(FONT).exists():
        pytest.skip("DejaVu font missing")
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1240, 1754), "white")
    ImageDraw.Draw(img).text(
        (100, 200), "Invoice number 4711\nTotal 99 euros", font=ImageFont.truetype(FONT, 48), fill="black"
    )
    path = tmp_path / "scan.pdf"
    img.save(path, resolution=150)
    return path


def test_text_layer(text_pdf):
    r = read(text_pdf, transcribe=False)
    assert r.kind == "pdf" and r.only_on_screen == [] and r.transcript == ""
    assert r.pages[0]["source"] == "text" and "Grüße aus Köln" in r.pages[0]["text"]
    assert r.meta["page_count"] == 1 and r.meta["pages_ocr"] == 0
    md = to_markdown(r)
    assert "### Page 1" in md and "\\# not a heading" in md and "\\- not a list item" in md


def test_scanned_page_goes_through_ocr(scan_pdf):
    r = read(scan_pdf, transcribe=False)
    assert r.pages[0]["source"] == "ocr" and "4711" in r.pages[0]["text"]
    assert "read with OCR" in to_markdown(r)


def test_without_ocr_the_scan_is_flagged(scan_pdf):
    r = read(scan_pdf, transcribe=False, ocr=False)
    assert r.pages[0]["source"] == "empty" and r.meta["needs_ocr"] == 1
    assert "no text layer" in to_markdown(r)


def test_page_limit_and_cache_key(tmp_path, monkeypatch):
    f = make_text_pdf(tmp_path / "three.pdf", [[f"This is page number {n} of the file"] for n in (1, 2, 3)])
    monkeypatch.setenv("UNSAID_PDF_MAX_PAGES", "2")
    r = read(f, transcribe=False)
    assert len(r.pages) == 2 and r.meta["pages_skipped"] == 1 and r.meta["page_count"] == 3
    monkeypatch.setenv("UNSAID_PDF_MAX_PAGES", "5")
    assert len(read(f, transcribe=False).pages) == 3  # not the cut result from the cache


@pytest.mark.parametrize("data", [b"just text, named .pdf", b"%PDF-1.7\nbroken beyond repair", b""])
def test_broken_or_fake_pdf(tmp_path, data):
    f = tmp_path / "bad.pdf"
    f.write_bytes(data)
    with pytest.raises(PDFError):
        read(f, transcribe=False)


def test_password_message(tmp_path, monkeypatch, text_pdf):
    import pypdfium2 as pdfium

    def locked(*_a, **_k):
        raise pdfium.PdfiumError("Failed to load document (PDFium: Incorrect password error).")

    monkeypatch.setattr(pdfium, "PdfDocument", locked)
    with pytest.raises(PDFError, match="password-protected"):
        pdf.read_here(str(text_pdf))


def test_text_is_capped(text_pdf, monkeypatch):
    monkeypatch.setattr(pdf, "MAX_PAGE_CHARS", 10)
    doc = pdf.read_here(str(text_pdf))
    assert len(doc.pages[0].text) == 10 and doc.chars_cut > 0


def test_unreadable_font_map_counts_as_no_text():
    assert pdf.readable("A normal sentence with enough letters in it.")
    assert not pdf.readable("\ufffd" * 40 + "abc")
    assert not pdf.readable("\ue000\ue001\ue002" * 20 + "a few words here")
    assert not pdf.readable("12")


def test_clean():
    assert pdf.clean("a\r\nb\x00c\x02d\n\n\n\n e  ") == "a\nbcd\n\n e"


def test_render_scale_is_capped():
    assert pdf._scale(595, 842) == pytest.approx(200 / 72)
    huge = pdf._scale(14400, 14400)  # 5 m square: the largest page PDF allows
    assert (14400 * huge) ** 2 <= pdf.MAX_PIXELS * 1.01
    assert pdf._scale(0, -5) > 0  # broken page boxes do not divide by zero


def test_timeout_ends_the_child():
    t0 = time.monotonic()
    with pytest.raises(PDFError, match="longer than"):
        pdf.isolated(time.sleep, (30,), timeout=2)
    assert time.monotonic() - t0 < 15


def test_crash_in_the_child_is_a_pdf_error():
    with pytest.raises(PDFError, match="crashed"):
        pdf.isolated(os._exit, (3,), timeout=30)


def test_preview_of_page_one(text_pdf, tmp_path):
    from unsaid.cli import write_preview

    assert write_preview(text_pdf, tmp_path / "p.jpg")
    assert (tmp_path / "p.jpg").read_bytes()[:2] == b"\xff\xd8"


def test_pdfs_in_folders(tmp_path):
    (tmp_path / "post").mkdir()
    (tmp_path / "post" / "1.jpg").write_bytes(b"x")
    (tmp_path / "mixed").mkdir()
    (tmp_path / "mixed" / "a.jpg").write_bytes(b"x")
    (tmp_path / "mixed" / "b.pdf").write_bytes(b"x")
    (tmp_path / "doc.PDF").write_bytes(b"x")
    found = sorted(str(p.relative_to(tmp_path)) for p in core.find_media(tmp_path))
    assert found == ["doc.PDF", "mixed/a.jpg", "mixed/b.pdf", "post"]
    with pytest.raises(ValueError, match="PDFs"):
        read(tmp_path / "mixed")


def test_broken_pdf_fails_without_retry(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    f = tmp_path / "fake.pdf"
    f.write_bytes(b"<html>not a pdf</html>")
    q = jobs.Queue()
    q.add([str(f)])
    jobs.work(q, tmp_path / "out")
    j = q.jobs()[0]
    assert j.state == "failed" and j.error.startswith("PDF:") and j.attempts == 1


# ---------------------------------------------------------------- links to PDFs


@pytest.fixture
def server(tmp_path, monkeypatch, text_pdf):
    """A local web server; private addresses are allowed for these tests only."""
    monkeypatch.setenv("UNSAID_ALLOW_PRIVATE", "1")
    body = text_pdf.read_bytes()

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            data = {"/doc.pdf": body, "/page.pdf": b"<html>login</html>", "/big.pdf": b"%PDF-" + b"x" * 3_000_000}
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf")
            self.end_headers()
            try:
                if self.path == "/slow.pdf":  # one byte at a time: never a socket timeout
                    for _ in range(60):
                        self.wfile.write(b"%")
                        self.wfile.flush()
                        time.sleep(0.25)
                self.wfile.write(data.get(self.path, b""))
            except OSError:
                pass  # the client hung up, as it should

        def do_HEAD(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/pdf" if self.path.startswith("/pdf/") else "text/html")
            self.end_headers()

        def log_message(self, *_a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()
    srv.server_close()


def test_pdf_link_is_downloaded_and_deduplicated(server, tmp_path):
    claimed = set()

    def claim(key):
        if key in claimed:
            return False
        claimed.add(key)
        return True

    file, key = jobs._download_pdf(server + "/doc.pdf", tmp_path, claim)
    assert file.name == "doc.pdf" and key.startswith("pdf:") and read(file, transcribe=False).pages
    with pytest.raises(jobs.Duplicate):
        jobs._download_pdf(server + "/doc.pdf", tmp_path / "again", claim)


def test_pdf_link_must_be_a_pdf(server, tmp_path):
    with pytest.raises(jobs.NotAPDF):
        jobs._download_pdf(server + "/page.pdf", tmp_path / "dl", lambda _k: True)
    assert not list((tmp_path / "dl").iterdir())


def test_download_size_cap(server, tmp_path):
    with pytest.raises(UnsafeURL, match="larger"):
        fetch_file(server + "/big.pdf", tmp_path / "big.pdf", max_bytes=1024 * 1024)
    assert not (tmp_path / "big.pdf").exists()


def test_pdf_link_checks_the_address(tmp_path, monkeypatch):
    monkeypatch.delenv("UNSAID_ALLOW_PRIVATE", raising=False)
    with pytest.raises(UnsafeURL):
        jobs.download("http://127.0.0.1:9/doc.pdf", tmp_path)


def test_download_deadline_beats_a_trickle(server, tmp_path):
    t0 = time.monotonic()
    with pytest.raises(UnsafeURL, match="longer than"):
        fetch_file(server + "/slow.pdf", tmp_path / "slow.pdf", max_bytes=1024 * 1024, deadline=1)
    assert time.monotonic() - t0 < 8 and not (tmp_path / "slow.pdf").exists()


def test_pdf_behind_a_link_without_pdf_ending(server):
    assert jobs._serves_pdf(server + "/pdf/2401.00001")
    assert not jobs._serves_pdf(server + "/unsubscribe?id=1")  # asked with HEAD only


def test_link_that_is_no_pdf_fails_at_once(server, tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    q = jobs.Queue()
    q.add([server + "/page.pdf"])
    jobs.work(q, tmp_path / "out")
    j = q.jobs()[0]
    assert j.state == "failed" and "not a PDF" in j.error and j.attempts == 1
    assert not (tmp_path / "home" / "media" / str(j.id)).exists()


def _out_of_memory():
    raise RuntimeError("onnxruntime ... std::bad_alloc")


def test_out_of_memory_in_the_child_is_a_pdf_error():
    with pytest.raises(PDFError, match="memory"):
        pdf.isolated(_out_of_memory, (), timeout=60)
