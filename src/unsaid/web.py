"""Kleine Weboberfläche für die Warteschlange: Links einwerfen, Dateien hochladen, Ergebnisse ansehen.

    unsaid-web --host 0.0.0.0 --port 8080

Die Oberfläche arbeitet selbst nichts ab. Das macht ein zweiter Prozess, `unsaid-queue run --watch`,
der dieselbe SQLite-Datei liest (im Docker-Setup ein eigener Container).
"""

from __future__ import annotations

import argparse
import io
import os
import re
import secrets
import time
import zipfile
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from pydantic import BaseModel

from . import __version__
from .kern import AUDIO, BILD, VIDEO
from .warteschlange import ZUSTAENDE, Auftrag, Warteschlange, _titel, heimat, links_aus_text

ERLAUBT = VIDEO | BILD | AUDIO
MAX_UPLOAD = 1024 * 1024 * 1024  # 1 GB pro Datei


def ergebnis_ordner() -> Path:
    p = Path(os.environ.get("UNSAID_AUS", heimat() / "ergebnisse"))
    p.mkdir(parents=True, exist_ok=True)
    return p


def upload_ordner() -> Path:
    p = heimat() / "uploads"
    p.mkdir(parents=True, exist_ok=True)
    return p


_titel_cache: dict[tuple, str] = {}


def _titel_gecacht(a: Auftrag) -> str:
    k = (a.id, a.zustand, a.medien, a.ergebnis)
    if k not in _titel_cache:
        _titel_cache[k] = _titel(a)
    return _titel_cache[k]


def _sicherer_name(name: str) -> str:
    stamm = Path(name or "datei").name
    stamm = re.sub(r"[^\w.\- ]", "_", stamm).strip(" .") or "datei"
    return stamm[:120]


def _ergebnis_datei(a: Auftrag, endung: str) -> Path:
    if not a.ergebnis:
        raise HTTPException(404, "Noch kein Ergebnis")
    p = Path(a.ergebnis).with_suffix(endung).resolve()
    if not p.is_relative_to(ergebnis_ordner().resolve()) or not p.exists():
        raise HTTPException(404, "Ergebnisdatei nicht gefunden")
    return p


class Eingabe(BaseModel):
    text: str


def app() -> FastAPI:
    api = FastAPI(title="unsaid", version=__version__, docs_url=None, redoc_url=None)

    def q() -> Warteschlange:
        return Warteschlange()  # eigene Verbindung pro Anfrage, SQLite mag keine geteilten zwischen Threads

    def auftrag(i: int) -> Auftrag:
        try:
            return q().auftraege_by_id(i)
        except TypeError:  # fetchone() lieferte None
            raise HTTPException(404, "Auftrag nicht gefunden") from None

    @api.get("/", response_class=HTMLResponse)
    def start():
        return SEITE

    @api.get("/api/status")
    def status():
        w = q()
        liste = [{"id": a.id, "eingabe": a.eingabe, "zustand": a.zustand, "versuche": a.versuche,
                  "fehler": a.fehler, "titel": _titel_gecacht(a), "hat_ergebnis": bool(a.ergebnis)}
                 for a in w.auftraege()]
        return {"zaehler": w.zaehle(), "auftraege": liste, "version": __version__}

    @api.post("/api/links")
    def links(e: Eingabe):
        gefunden = links_aus_text(e.text)
        if not gefunden:
            raise HTTPException(400, "Keine Links im Text gefunden")
        neu, alt = q().add(gefunden)
        return {"neu": neu, "schon_da": alt}

    @api.post("/api/dateien")
    async def dateien(dateien: list[UploadFile] = File(...), als_folien: bool = False):
        ordner = upload_ordner() / f"{time.strftime('%Y%m%d-%H%M%S')}-{secrets.token_hex(3)}"
        ordner.mkdir(parents=True)
        gespeichert: list[Path] = []
        for d in dateien:
            name = _sicherer_name(d.filename or "")
            if Path(name).suffix.lower() not in ERLAUBT:
                raise HTTPException(400, f"{name}: nur Bilder, Videos oder Ton")
            ziel = ordner / name
            groesse = 0
            with ziel.open("wb") as f:
                while stueck := await d.read(1024 * 1024):
                    groesse += len(stueck)
                    if groesse > MAX_UPLOAD:
                        raise HTTPException(413, f"{name}: größer als 1 GB")
                    f.write(stueck)
            gespeichert.append(ziel)
        # Mehrere Bilder (plus Ton) als eine Folge: der Ordner ist dann der Auftrag
        eintraege = [str(ordner)] if als_folien else [str(p) for p in gespeichert]
        neu, alt = q().add(eintraege)
        return {"neu": neu, "schon_da": alt}

    @api.post("/api/retry")
    def retry():
        return {"wieder_offen": q().retry()}

    @api.delete("/api/auftrag/{i:int}")
    def entfernen(i: int):
        if not q().entferne(i):
            raise HTTPException(409, "Läuft gerade oder existiert nicht")
        return {"ok": True}

    @api.get("/ergebnis/{i:int}", response_class=HTMLResponse)
    def ergebnis(i: int):
        a = auftrag(i)
        md = _ergebnis_datei(a, ".md").read_text("utf-8")
        return ERGEBNIS_SEITE.replace("__ID__", str(a.id)).replace("__MD__", _escape(md))

    @api.get("/ergebnis/{i:int}.md")
    def ergebnis_md(i: int):
        p = _ergebnis_datei(auftrag(i), ".md")
        return FileResponse(p, media_type="text/markdown; charset=utf-8", filename=p.name)

    @api.get("/ergebnis/{i:int}.json")
    def ergebnis_json(i: int):
        p = _ergebnis_datei(auftrag(i), ".json")
        return FileResponse(p, media_type="application/json", filename=p.name)

    @api.get("/export.zip")
    def export():
        puffer = io.BytesIO()
        wurzel = ergebnis_ordner()
        with zipfile.ZipFile(puffer, "w", zipfile.ZIP_DEFLATED) as z:
            for p in sorted(wurzel.iterdir()):
                if p.is_file() and p.suffix in {".md", ".json", ".jsonl"}:
                    z.write(p, p.name)
        puffer.seek(0)
        name = f"unsaid-ergebnisse-{time.strftime('%Y-%m-%d')}.zip"
        return StreamingResponse(puffer, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{name}"'})

    @api.get("/gesund")
    def gesund():
        q().zaehle()
        return {"ok": True, "zustaende": list(ZUSTAENDE)}

    return api


def _escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")


CSS = """
:root { --bg:#f6f4ef; --karte:#fff; --text:#1d1c1a; --leise:#6b675f; --linie:#e3dfd6; --akzent:#2f5d50;
        --fehler:#9b2c2c; --laeuft:#8a6a12; }
@media (prefers-color-scheme: dark) { :root { --bg:#161614; --karte:#1f1f1c; --text:#ecebe6; --leise:#a19d93;
        --linie:#33322e; --akzent:#7fb9a6; --fehler:#e08b8b; --laeuft:#e0c070; } }
* { box-sizing:border-box }
body { margin:0; font:15px/1.5 system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--bg); color:var(--text) }
main { max-width:960px; margin:0 auto; padding:24px 16px 64px }
h1 { font-size:22px; margin:0 0 4px } h2 { font-size:16px; margin:28px 0 8px }
.leise { color:var(--leise) } a { color:var(--akzent) }
.karte { background:var(--karte); border:1px solid var(--linie); border-radius:10px; padding:16px; margin-top:16px }
textarea { width:100%; min-height:96px; font:inherit; padding:10px; border-radius:8px; border:1px solid var(--linie);
           background:var(--bg); color:var(--text); resize:vertical }
button { font:inherit; padding:7px 14px; border-radius:8px; border:1px solid var(--akzent); background:var(--akzent);
         color:var(--karte); cursor:pointer } button.zweit { background:transparent; color:var(--akzent) }
button:disabled { opacity:.5; cursor:default }
.reihe { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:10px }
.zahlen { display:flex; gap:18px; flex-wrap:wrap; font-variant-numeric:tabular-nums }
.zahlen b { font-size:20px; display:block }
ul.liste { list-style:none; margin:0; padding:0 }
ul.liste li { padding:8px 0; border-top:1px solid var(--linie); display:flex; gap:10px; align-items:baseline }
ul.liste li:first-child { border-top:0 }
.id { color:var(--leise); font-variant-numeric:tabular-nums; min-width:3em }
.inhalt { flex:1; min-width:0; overflow-wrap:anywhere }
.fehlertext { color:var(--fehler); font-size:13px }
.x { background:none; border:0; color:var(--leise); padding:0 4px; font-size:16px }
#meldung { min-height:1.5em }
pre { white-space:pre-wrap; overflow-wrap:anywhere; font:14px/1.55 ui-monospace, Consolas, monospace }
"""

SEITE = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>unsaid</title><style>{CSS}</style></head>
<body><main>
<h1>unsaid</h1>
<div class="leise">Was gesagt wird, was eingeblendet ist und was nur eingeblendet ist.</div>

<div class="karte">
  <label for="links"><b>Links einwerfen</b> <span class="leise">(beliebiger Text, die Links werden herausgesucht)</span></label>
  <textarea id="links" placeholder="https://vm.tiktok.com/…"></textarea>
  <div class="reihe"><button id="hinzu">Hinzufügen</button></div>
</div>

<div class="karte">
  <b>Dateien hochladen</b> <span class="leise">(Videos, Bilder, Ton)</span>
  <div class="reihe">
    <input type="file" id="dateien" multiple accept="video/*,image/*,audio/*">
    <label><input type="checkbox" id="folien"> als eine Folien-Folge</label>
    <button id="hoch">Hochladen</button>
  </div>
</div>

<div id="meldung" class="leise" role="status"></div>

<div class="karte">
  <div class="zahlen" id="zahlen"></div>
  <div class="reihe">
    <button class="zweit" id="retry">Fehlgeschlagene erneut</button>
    <a href="/export.zip">Alle Ergebnisse als ZIP</a>
  </div>
</div>

<div id="gruppen"></div>
<p class="leise" id="fuss"></p>
</main>
<script>
const NAMEN = {{"läuft":"Läuft gerade","fehler":"Fehlgeschlagen","offen":"Wartet","fertig":"Fertig","doppelt":"Doppelt"}};
const $ = id => document.getElementById(id);
function melde(t) {{ $("meldung").textContent = t; }}

async function anfrage(url, opts) {{
  const r = await fetch(url, opts);
  const d = await r.json().catch(() => ({{}}));
  if (!r.ok) throw new Error(d.detail || r.statusText);
  return d;
}}

function el(tag, text, klasse) {{
  const e = document.createElement(tag);
  if (text !== undefined) e.textContent = text;
  if (klasse) e.className = klasse;
  return e;
}}

function sicherLink(url) {{
  return /^https?:\\/\\//.test(url) ? url : null;
}}

async function lade() {{
  let d;
  try {{ d = await anfrage("/api/status"); }} catch (e) {{ melde("Keine Verbindung: " + e.message); return; }}
  const z = d.zaehler, gesamt = Object.values(z).reduce((a, b) => a + b, 0);
  const zahlen = $("zahlen"); zahlen.replaceChildren();
  for (const [k, n] of [["gesamt", gesamt], ...Object.entries(z)]) {{
    const s = el("span", k === "gesamt" ? "gesamt" : NAMEN[k]); s.prepend(el("b", String(n))); zahlen.append(s);
  }}
  $("retry").disabled = !z["fehler"];
  const gruppen = $("gruppen"); gruppen.replaceChildren();
  for (const zustand of ["läuft", "fehler", "offen", "fertig", "doppelt"]) {{
    let liste = d.auftraege.filter(a => a.zustand === zustand);
    if (!liste.length) continue;
    if (zustand === "fertig") liste = liste.reverse();
    gruppen.append(el("h2", NAMEN[zustand] + " (" + liste.length + ")"));
    const karte = el("div", undefined, "karte"), ul = el("ul", undefined, "liste");
    for (const a of liste) {{
      const li = el("li"); li.append(el("span", a.id, "id"));
      const inhalt = el("div", undefined, "inhalt");
      const url = sicherLink(a.eingabe);
      const kopf = url ? el("a", a.eingabe) : el("span", a.eingabe.split(/[\\\\/]/).pop());
      if (url) {{ kopf.href = url; kopf.target = "_blank"; kopf.rel = "noopener noreferrer"; }}
      inhalt.append(kopf);
      if (a.titel) inhalt.append(el("div", a.titel, "leise"));
      if (a.fehler && zustand !== "fertig") inhalt.append(el("div", a.fehler + " (Versuch " + a.versuche + ")", "fehlertext"));
      li.append(inhalt);
      if (a.hat_ergebnis && zustand === "fertig") {{
        const l = el("a", "Ergebnis"); l.href = "/ergebnis/" + a.id; li.append(l);
      }}
      if (zustand !== "läuft") {{
        const x = el("button", "×", "x"); x.title = "Aus der Schlange nehmen";
        x.addEventListener("click", async () => {{
          try {{ await anfrage("/api/auftrag/" + a.id, {{method: "DELETE"}}); lade(); }} catch (e) {{ melde(e.message); }}
        }});
        li.append(x);
      }}
      ul.append(li);
    }}
    karte.append(ul); gruppen.append(karte);
  }}
  $("fuss").textContent = "unsaid " + d.version + " · aktualisiert " + new Date().toLocaleTimeString("de-DE");
}}

$("hinzu").addEventListener("click", async () => {{
  const text = $("links").value;
  if (!text.trim()) return;
  try {{
    const d = await anfrage("/api/links", {{method: "POST", headers: {{"Content-Type": "application/json"}},
                                            body: JSON.stringify({{text}})}});
    melde(d.neu + " neu, " + d.schon_da + " schon in der Schlange"); $("links").value = ""; lade();
  }} catch (e) {{ melde(e.message); }}
}});

$("hoch").addEventListener("click", async () => {{
  const dateien = $("dateien").files;
  if (!dateien.length) return;
  const fd = new FormData();
  for (const f of dateien) fd.append("dateien", f);
  $("hoch").disabled = true; melde("Lade hoch …");
  try {{
    const d = await anfrage("/api/dateien?als_folien=" + $("folien").checked, {{method: "POST", body: fd}});
    melde(d.neu + " neu in der Schlange"); $("dateien").value = ""; lade();
  }} catch (e) {{ melde(e.message); }} finally {{ $("hoch").disabled = false; }}
}});

$("retry").addEventListener("click", async () => {{
  try {{ const d = await anfrage("/api/retry", {{method: "POST"}}); melde(d.wieder_offen + " wieder geöffnet"); lade(); }}
  catch (e) {{ melde(e.message); }}
}});

lade(); setInterval(lade, 4000);
</script></body></html>"""

ERGEBNIS_SEITE = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>unsaid · Ergebnis __ID__</title><style>{CSS}</style></head>
<body><main>
<p><a href="/">← zurück</a> · <a href="/ergebnis/__ID__.md">Markdown</a> · <a href="/ergebnis/__ID__.json">JSON</a></p>
<div class="karte"><pre>__MD__</pre></div>
</main></body></html>"""


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="unsaid-web", description="Weboberfläche für die unsaid-Warteschlange")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8080)
    a = ap.parse_args(argv)
    import uvicorn

    uvicorn.run(app(), host=a.host, port=a.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
