"""Weboberfläche ohne Modelle: nur Schlange, Uploads und Ergebnisansicht."""

import json

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from unsaid import warteschlange as ws  # noqa: E402
from unsaid.web import app  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("UNSAID_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("UNSAID_AUS", str(tmp_path / "aus"))
    return TestClient(app())


def test_seite_und_links(client):
    assert "Links einwerfen" in client.get("/").text
    r = client.post("/api/links", json={"text": "schau https://vm.tiktok.com/abc/ und https://vm.tiktok.com/abc/"})
    assert r.json() == {"neu": 1, "schon_da": 1}
    assert client.post("/api/links", json={"text": "kein Link"}).status_code == 400
    d = client.get("/api/status").json()
    assert d["zaehler"]["offen"] == 1 and d["auftraege"][0]["eingabe"] == "https://vm.tiktok.com/abc/"


def test_upload_als_folien_und_einzeln(client, tmp_path):
    dateien = [("dateien", ("01.png", b"x", "image/png")), ("dateien", ("../../02.png", b"y", "image/png"))]
    assert client.post("/api/dateien?als_folien=true", files=dateien).json()["neu"] == 1
    eintrag = client.get("/api/status").json()["auftraege"][0]["eingabe"]
    assert sorted(p.name for p in (tmp_path / "home" / "uploads").glob("*/*")) == ["01.png", "02.png"]
    assert eintrag.startswith(str(tmp_path / "home" / "uploads"))
    assert client.post("/api/dateien", files=dateien).json()["neu"] == 2
    boese = [("dateien", ("x.exe", b"x", "application/octet-stream"))]
    assert client.post("/api/dateien", files=boese).status_code == 400


def test_ergebnis_ansicht_escaped(client, tmp_path):
    aus = tmp_path / "aus"
    aus.mkdir(exist_ok=True)
    (aus / "v-1.md").write_text("# <script>alert(1)</script>", "utf-8")
    (aus / "v-1.json").write_text(json.dumps({"meta": {"beschreibung": "Titel"}}), "utf-8")
    q = ws.Warteschlange()
    q.add(["https://x/1"])
    q.setze(1, zustand="fertig", ergebnis=str(aus / "v-1.md"))
    html = client.get("/ergebnis/1").text
    assert "&lt;script&gt;" in html and "<script>alert" not in html
    assert client.get("/ergebnis/1.json").json()["meta"]["beschreibung"] == "Titel"
    assert client.get("/api/status").json()["auftraege"][0]["titel"] == "Titel"
    assert client.get("/export.zip").content[:2] == b"PK"


def test_ergebnis_ausserhalb_wird_abgelehnt(client, tmp_path):
    fremd = tmp_path / "fremd.md"
    fremd.write_text("geheim", "utf-8")
    q = ws.Warteschlange()
    q.add(["https://x/1"])
    q.setze(1, zustand="fertig", ergebnis=str(fremd))
    assert client.get("/ergebnis/1").status_code == 404


def test_entfernen(client):
    client.post("/api/links", json={"text": "https://x/1 https://x/2"})
    q = ws.Warteschlange()
    q.naechster()  # 1 läuft
    assert client.delete("/api/auftrag/1").status_code == 409
    assert client.delete("/api/auftrag/2").json() == {"ok": True}
    assert client.delete("/api/auftrag/99").status_code == 409
