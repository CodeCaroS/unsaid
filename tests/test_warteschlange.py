"""Warteschlange ohne Netz und ohne Modelle: Laden und Auswerten werden ersetzt."""

from pathlib import Path

import pytest

from unsaid import warteschlange as ws
from unsaid.kern import Result


@pytest.fixture
def q(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    return ws.Warteschlange()


def _result(src: str) -> Result:
    return Result(schema="unsaid/1", source=src, sha256="ab" * 32, kind="video", duration=1.0, language="de",
                  transcript="hallo", segments=[], screen_texts=[], only_on_screen=[], timeline=[], meta={})


def test_links_aus_text():
    text = "Unsaid:\n\nhttps://vm.tiktok.com/YGWnmTHjs/\n\nhttps://vm.tiktok.com/YG75tYfYU/, und noch was."
    assert ws.links_aus_text(text) == ["https://vm.tiktok.com/YGWnmTHjs/", "https://vm.tiktok.com/YG75tYfYU/"]


def test_add_ohne_doppelte(q):
    assert q.add(["https://a.example/1", "https://a.example/2"]) == (2, 0)
    assert q.add(["https://a.example/1"]) == (0, 1)
    assert q.zaehle()["offen"] == 2


def test_lauf_mit_fehler_doppelt_und_fertig(q, tmp_path, monkeypatch):
    geladen = {"https://x/ok": "tiktok:1", "https://x/gleich": "tiktok:1", "https://x/kaputt": None}

    def lade(url, ziel):
        if geladen[url] is None:
            raise RuntimeError("404")
        ziel.mkdir(parents=True, exist_ok=True)
        f = ziel / "v.mp4"
        f.write_bytes(b"x")
        return f, geladen[url]

    monkeypatch.setattr(ws, "lade", lade)
    monkeypatch.setattr("unsaid.kern.read", lambda p, **kw: _result(str(p)))
    q.add(["https://x/kaputt", "https://x/ok", "https://x/gleich"])

    aus = tmp_path / "aus"
    assert ws.arbeite(q, aus) == 1
    z = q.zaehle()
    assert (z["fertig"], z["doppelt"], z["fehler"], z["offen"]) == (1, 1, 1, 0)
    kaputt = q.auftraege("fehler")[0]
    assert kaputt.versuche == ws.MAX_VERSUCHE and "404" in kaputt.fehler
    fertig = q.auftraege("fertig")[0]
    assert fertig.eingabe == "https://x/ok" and Path(fertig.ergebnis).exists()
    assert '"url": "https://x/ok"' in (aus / "index.jsonl").read_text()

    assert q.retry() == 1 and q.zaehle()["offen"] == 1


def test_abgebrochener_lauf_wird_wieder_geoeffnet(q):
    q.add(["https://x/1"])
    a = q.naechster()
    assert a.zustand == "läuft" and q.naechster() is None
    assert q.aufraeumen() == 1 and q.zaehle()["offen"] == 1


def test_lokale_datei(q, tmp_path, monkeypatch):
    f = tmp_path / "bild.png"
    f.write_bytes(b"x")
    monkeypatch.setattr("unsaid.kern.read", lambda p, **kw: _result(str(p)))
    q.add([str(f), str(tmp_path / "fehlt.png")])
    assert ws.arbeite(q, tmp_path / "aus") == 1


def test_status_markdown(q, tmp_path, monkeypatch):
    monkeypatch.setattr(ws, "lade", lambda url, ziel: (_ for _ in ()).throw(RuntimeError("weg")))
    q.add(["https://x/1", "https://x/2"])
    ws.arbeite(q, tmp_path / "aus", status_datei=tmp_path / "s.md")
    ws.schreibe_status(q, tmp_path / "s.md")
    md = (tmp_path / "s.md").read_text()
    assert "0 von 2 fertig" in md and "### Fehlgeschlagen (2)" in md and "RuntimeError: weg" in md
