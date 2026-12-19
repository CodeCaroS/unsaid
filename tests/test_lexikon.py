"""Abgleich ohne API: Lexikon aus Testdateien, Modellantwort gestellt."""

import json
from types import SimpleNamespace

import pytest

pytest.importorskip("anthropic")
from unsaid import lexikon  # noqa: E402


@pytest.fixture
def vault(tmp_path):
    (tmp_path / "API und Kommunikation").mkdir()
    (tmp_path / "API und Kommunikation" / "Cursor-Pagination.md").write_text(
        "---\nname: Cursor-Pagination\n---\n\n# Cursor-Pagination\n\n## In einem Satz\n"
        "Der Client merkt sich den letzten Schlüssel.[^1]\n\nSiehe [[Offset-Pagination]].\n"
        "```php\n$x = [['a' => 1]];\n```\n", "utf-8")
    (tmp_path / "API und Kommunikation" / "MCP.md").write_text(
        "---\nname: MCP\n---\n\n# MCP (Model Context Protocol)\n\n## In einem Satz\nEin offener Standard.\n", "utf-8")
    (tmp_path / "UI und UX").mkdir()
    (tmp_path / "_Vorlage.md").write_text("[[Konzept]]", "utf-8")
    return tmp_path


def test_lexikon_lesen(vault):
    lex = lexikon.lies_lexikon(vault)
    assert sorted(lex.eintraege) == ["Cursor-Pagination", "MCP"]
    assert lex.eintraege["Cursor-Pagination"].satz == "Der Client merkt sich den letzten Schlüssel."
    assert lex.offene_links == {"Offset-Pagination": 1}  # Code-Block und Vorlage zählen nicht
    assert lex.finde("Cursor Pagination") == "Cursor-Pagination"
    assert lex.finde("Infinite Scroll") is None
    assert lex.finde("Cursor-Pagination") == "Cursor-Pagination"
    # Abkürzung in Klammern oder als Dateiname, ausgeschrieben in der Überschrift
    assert lex.finde("Model Context Protocol (MCP)") == "MCP"
    assert lex.finde("Model Context Protocol") == "MCP"


ANTWORT = {
    "thema": "Pagination",
    "begriffe": [
        # Modell schreibt den Namen leicht anders und hält ihn für neu: Code korrigiert das
        {"begriff": "Cursor Pagination", "status": "fehlt", "kategorie": "API und Kommunikation", "im_video": "x"},
        {"begriff": "Offset-Pagination", "status": "fehlt", "kategorie": "API und Kommunikation", "im_video": "Seite für Seite laden"},
        {"begriff": "Infinite Scroll", "status": "vorhanden", "kategorie": "Erfunden", "im_video": "Feed lädt nach"},
    ],
    "behauptungen": [{"aussage": "TikTok lädt 20 Videos vor", "zeit": 70.0, "wie_pruefen": "Netzwerkmitschnitt"}],
}


class Client:
    def __init__(self):
        self.anfrage = None
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kw):
        self.anfrage = kw
        return SimpleNamespace(stop_reason="end_turn", stop_details=None,
                               content=[SimpleNamespace(type="text", text=json.dumps(ANTWORT))])


def test_abgleich_und_bericht(vault, tmp_path):
    lex = lexikon.lies_lexikon(vault)
    result = {"schema": "unsaid/1", "source": str(tmp_path / "v.mp4"), "transcript": "...",
              "only_on_screen": [], "screen_texts": []}
    (tmp_path / "v.info.json").write_text(json.dumps({"webpage_url": "https://www.tiktok.com/@x/video/1"}))
    c = Client()
    a = lexikon.pruefe(lexikon.werte_aus(result, lex.index_text(), client=c), lex)

    assert c.anfrage["model"] == "claude-opus-5-5"
    assert c.anfrage["system"][1]["cache_control"]["type"] == "ephemeral"
    schema = c.anfrage["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False

    status = {b.begriff: (b.status, b.kategorie) for b in a.begriffe}
    assert status["Cursor-Pagination"] == ("vorhanden", "API und Kommunikation")
    assert status["Infinite Scroll"] == ("fehlt", "?")

    md = lexikon.bericht([(result, a)], lex)
    assert "**Offset-Pagination** (API und Kommunikation, schon 1× verlinkt)" in md
    assert "https://www.tiktok.com/@x/video/1" in md
    assert "`1:10` TikTok lädt 20 Videos vor" in md
