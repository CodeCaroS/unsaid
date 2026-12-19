"""Abgleich mit einem Obsidian-Lexikon: Welche Begriffe aus einem Video gibt es schon, welche fehlen,
welche Behauptungen müsste man erst belegen?

Das Video ist dabei nur der Hinweis auf ein Thema, nie die Quelle eines Eintrags.

    uv sync --extra lexikon
    uv run unsaid-lexikon unsaid-ergebnis/ --vault ~/lexikon
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import BaseModel
from rapidfuzz import fuzz, process

MODELL = "claude-opus-5-5"

# ---------------------------------------------------------------- Lexikon lesen


@dataclass
class Eintrag:
    name: str
    kategorie: str
    satz: str
    titel: str = ""  # H1, z. B. "MCP (Model Context Protocol)"


@dataclass
class Lexikon:
    eintraege: dict[str, Eintrag]
    kategorien: list[str]
    offene_links: dict[str, int] = field(default_factory=dict)  # verlinkt, aber ohne Datei -> Anzahl Verweise

    def index_text(self) -> str:
        """Kompakte Liste für das Modell: eine Zeile pro Eintrag."""
        zeilen = [f"{e.name} ({e.kategorie}): {e.satz[:140]}" for e in sorted(self.eintraege.values(), key=lambda e: e.name.lower())]
        return "\n".join(zeilen)

    def finde(self, begriff: str) -> str | None:
        """Exakter oder sehr ähnlicher Eintragsname (Schreibweise, Bindestrich, Plural)."""
        if begriff in self.eintraege:
            return begriff
        # "Künstliche Intelligenz" soll "Künstliche Intelligenz (Begriff und Geschichte)" finden,
        # "Model Context Protocol (MCP)" den Eintrag "MCP" mit der Überschrift "MCP (Model Context Protocol)"
        alias: dict[str, str] = {}
        for n, e in self.eintraege.items():
            for a in (n, e.titel):
                for teil in _namensteile(a):
                    alias.setdefault(_klein(teil), n)
        for teil in _namensteile(begriff):
            if _klein(teil) in alias:
                return alias[_klein(teil)]
        treffer = process.extractOne(begriff, list(self.eintraege), scorer=fuzz.ratio, processor=_klein)
        return treffer[0] if treffer and treffer[1] >= 92 else None


def _namensteile(s: str) -> list[str]:
    """"A (B)" -> ["A (B)", "A", "B"]."""
    m = re.match(r"^(.*?)\s*\((.+)\)$", s.strip())
    return [s.strip(), m.group(1), m.group(2)] if m else [s.strip()] if s.strip() else []


def _klein(s: str) -> str:
    return re.sub(r"[\s_-]+", "", s.lower())


_FRONT = re.compile(r"^---\n(.*?)\n---", re.S)
_LINK = re.compile(r"\[\[([^\]|#]+)(?:[#|][^\]]*)?\]\]")


def lies_lexikon(vault: Path) -> Lexikon:
    eintraege: dict[str, Eintrag] = {}
    links: dict[str, int] = defaultdict(int)
    kategorien = set()
    for f in vault.rglob("*.md"):
        teile = f.relative_to(vault).parts
        if any(t.startswith(".") for t in teile) or len(teile) != 2 or f.name.startswith("_"):
            continue
        text = f.read_text("utf-8")
        for l in _LINK.findall(re.sub(r"```.*?```", "", text, flags=re.S)):
            links[l.strip()] += 1
        m = _FRONT.match(text)
        if not m:
            continue
        kategorie = teile[0]
        kategorien.add(kategorie)
        satz = ""
        s = re.search(r"^## In einem Satz\n+(.+)$", text, re.M)
        if s:
            satz = re.sub(r"\[\^\d+\]", "", s.group(1)).strip()
        h1 = re.search(r"^# (.+)$", text[m.end():], re.M)
        eintraege[f.stem] = Eintrag(f.stem, kategorie, satz, h1.group(1).strip() if h1 else "")
    offen = {l: n for l, n in links.items() if l not in eintraege}
    return Lexikon(eintraege, sorted(kategorien), offen)


# ---------------------------------------------------------------- Modell


class Begriff(BaseModel):
    begriff: str  # Konzeptname, wie er als Dateiname im Lexikon stünde
    status: Literal["vorhanden", "fehlt"]
    kategorie: str  # bei "fehlt": vorgeschlagener Ordner
    im_video: str  # ein Satz: was das Video dazu zeigt oder sagt


class Behauptung(BaseModel):
    aussage: str  # nachprüfbare Aussage aus dem Video (Zahl, Produktverhalten, "X nutzt Y")
    zeit: float | None
    wie_pruefen: str  # welche Art Primärquelle das belegen oder widerlegen könnte


class Auswertung(BaseModel):
    thema: str
    begriffe: list[Begriff]
    behauptungen: list[Behauptung]


SCHEMA = Auswertung.model_json_schema()


def _schema_streng(s: dict) -> dict:
    """Structured Outputs verlangen additionalProperties: false an jedem Objekt."""
    if isinstance(s, dict):
        if s.get("type") == "object":
            s["additionalProperties"] = False
            s["required"] = list(s.get("properties", {}))
        for v in s.values():
            _schema_streng(v)
    elif isinstance(s, list):
        for v in s:
            _schema_streng(v)
    return s


ANWEISUNG = """Du gleichst Lernvideos mit einem persönlichen Fachinformatik-Lexikon ab (Obsidian, ein Eintrag pro Konzept).

Unten steht das komplette Lexikon, eine Zeile pro Eintrag: Name (Kategorie): Kernsatz.

Aufgabe für jedes Video:
- Nenne die Fachkonzepte, die das Video erklärt oder voraussetzt und die als eigener Lexikon-Eintrag taugen. Keine Produktnamen ohne Konzept, keine Allerweltswörter.
- status "vorhanden", wenn ein Eintrag dasselbe Konzept abdeckt. Dann ist begriff exakt der Eintragsname aus der Liste.
- status "fehlt" sonst. Dann ist begriff der Name, unter dem der Eintrag angelegt würde, im Stil der vorhandenen Namen, und kategorie einer der vorhandenen Ordner.
- behauptungen: nur konkrete, nachprüfbare Aussagen des Videos (Zahlen, wie ein Produkt intern arbeitet, Garantien). Das Video ist keine Quelle; diese Aussagen müssten vor einer Übernahme mit Primärquellen belegt werden.
Schreib auf Deutsch."""


def werte_aus(result: dict, lexikon_text: str, client=None) -> Auswertung:
    import anthropic

    client = client or anthropic.Anthropic()
    video = {
        "quelle": result.get("source"),
        "transkript": result.get("transcript", ""),
        "nur_eingeblendet": result.get("only_on_screen", []),
        "gezeigte_seiten": [s["text"] for s in result.get("screen_texts", []) if s.get("busy")][:80],
    }
    antwort = client.beta.messages.create(
        model=MODELL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={
            "effort": "medium",
            "format": {"type": "json_schema", "schema": _schema_streng(json.loads(json.dumps(SCHEMA)))},
        },
        system=[
            {"type": "text", "text": ANWEISUNG},
            # Das Lexikon ist bei jedem Video gleich: einmal schreiben, danach aus dem Cache lesen
            {"type": "text", "text": "LEXIKON\n" + lexikon_text, "cache_control": {"type": "ephemeral", "ttl": "1h"}},
        ],
        messages=[{"role": "user", "content": json.dumps(video, ensure_ascii=False)}],
    )
    if antwort.stop_reason == "refusal":
        raise RuntimeError(f"Abgelehnt: {getattr(antwort.stop_details, 'category', None)}")
    if antwort.stop_reason == "max_tokens":
        raise RuntimeError("Antwort abgeschnitten (max_tokens)")
    text = next(b.text for b in antwort.content if b.type == "text")
    return Auswertung.model_validate_json(text)


def pruefe(a: Auswertung, lex: Lexikon) -> Auswertung:
    """Was das Modell sagt, gegen die echten Dateien prüfen: Namen korrigieren, Status richtigstellen."""
    for b in a.begriffe:
        gefunden = lex.finde(b.begriff)
        if gefunden:
            b.status, b.begriff = "vorhanden", gefunden
            b.kategorie = lex.eintraege[gefunden].kategorie
        else:
            b.status = "fehlt"
            if b.kategorie not in lex.kategorien:
                b.kategorie = "?"
    return a


# ---------------------------------------------------------------- Bericht


def quelle_url(result: dict) -> str:
    """URL aus der Warteschlange, der yt-dlp-Info neben dem Video oder im Folienordner, sonst der Pfad."""
    if url := result.get("meta", {}).get("url"):
        return url
    src = Path(result.get("source", ""))
    infos = sorted(src.glob("*.info.json")) if src.is_dir() else [src.with_suffix(".info.json")]
    for info in infos:
        if info.exists():
            try:
                return json.loads(info.read_text("utf-8")).get("webpage_url") or str(src)
            except Exception:  # noqa: BLE001
                pass
    return str(src)


def bericht(auswertungen: list[tuple[dict, Auswertung]], lex: Lexikon) -> str:
    fehlt: dict[str, dict] = {}
    vorhanden: dict[str, list[str]] = defaultdict(list)
    for result, a in auswertungen:
        url = quelle_url(result)
        for b in a.begriffe:
            if b.status == "vorhanden":
                vorhanden[b.begriff].append(url)
            else:
                f = fehlt.setdefault(b.begriff, {"kategorie": b.kategorie, "videos": [], "notizen": []})
                f["videos"].append(url)
                f["notizen"].append(b.im_video)

    z = ["# Lexikon-Abgleich", "", f"{len(auswertungen)} Videos gegen {len(lex.eintraege)} Einträge.", ""]
    z += ["## Fehlt im Lexikon", ""]
    if not fehlt:
        z += ["Nichts.", ""]
    for name, f in sorted(fehlt.items(), key=lambda kv: (-len(kv[1]["videos"]), kv[0].lower())):
        offen = lex.offene_links.get(name)
        hinweis = f", schon {offen}× verlinkt" if offen else ""
        z.append(f"- **{name}** ({f['kategorie']}{hinweis}): {f['notizen'][0]} [Video]({f['videos'][0]})"
                 + (f" und {len(f['videos']) - 1} weitere" if len(f["videos"]) > 1 else ""))
    z += ["", "## Schon vorhanden", ""]
    for name, urls in sorted(vorhanden.items()):
        z.append(f"- [[{name}]] ({len(urls)} Video{'s' if len(urls) > 1 else ''})")
    z += ["", "## Behauptungen, die erst belegt werden müssten", ""]
    for result, a in auswertungen:
        for b in a.behauptungen:
            t = f"`{int(b.zeit // 60)}:{int(b.zeit % 60):02d}` " if b.zeit is not None else ""
            z.append(f"- {t}{b.aussage} ({b.wie_pruefen}) [Video]({quelle_url(result)})")
    return "\n".join(z) + "\n"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="unsaid-lexikon", description="unsaid-Ergebnisse mit dem Lexikon abgleichen.")
    ap.add_argument("ergebnisse", type=Path, help="Ordner mit unsaid-JSON (Ausgabe von `unsaid --aus`)")
    ap.add_argument("--vault", type=Path, required=True, help="Pfad zum Lexikon")
    ap.add_argument("--aus", type=Path, default=Path("lexikon-abgleich.md"))
    a = ap.parse_args(argv)

    lex = lies_lexikon(a.vault)
    text = lex.index_text()
    dateien = sorted(p for p in a.ergebnisse.glob("*.json"))
    paare = []
    for i, p in enumerate(dateien, 1):
        result = json.loads(p.read_text("utf-8"))
        if result.get("schema") not in ("unsaid/1", "sichten/1"):
            continue
        cache = p.with_suffix(".lexikon.json")
        print(f"[{i}/{len(dateien)}] {p.name}", file=sys.stderr, flush=True)
        if cache.exists():
            auswertung = Auswertung.model_validate_json(cache.read_text("utf-8"))
        else:
            try:
                auswertung = werte_aus(result, text)
            except Exception as ex:  # noqa: BLE001
                print(f"    übersprungen: {ex}", file=sys.stderr)
                continue
            cache.write_text(auswertung.model_dump_json(indent=2), "utf-8")
        paare.append((result, pruefe(auswertung, lex)))
    a.aus.write_text(bericht(paare, lex), "utf-8")
    print(f"Bericht: {a.aus}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
