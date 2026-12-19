"""Warteschlange: Links und Dateien sammeln, nacheinander laden und auswerten.

    unsaid-queue add https://vm.tiktok.com/… https://vm.tiktok.com/…   # oder Text mit Links per stdin: add -
    unsaid-queue status
    unsaid-queue run            # alles Offene abarbeiten
    unsaid-queue run --watch    # danach weiter auf neue Einträge warten
    unsaid-queue retry          # Fehlgeschlagene erneut versuchen

Die Warteschlange ist eine SQLite-Datei. Man kann jederzeit neue Links hinzufügen, auch während
`run` läuft, und `run` nach einem Abbruch einfach neu starten: Es macht dort weiter, wo es war.
Bilder-Posts (TikTok-Fotoslides) werden als Ordner mit Bildern und Ton geladen und als Folien ausgewertet.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

ZUSTAENDE = ("offen", "läuft", "fertig", "fehler", "doppelt")
MAX_VERSUCHE = 3
_URL = re.compile(r"https?://[^\s<>\"')]+")
_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131 Safari/537.36"


def heimat() -> Path:
    return Path(os.environ.get("UNSAID_HOME", Path.home() / ".local" / "share" / "unsaid"))


@dataclass
class Auftrag:
    id: int
    eingabe: str
    zustand: str
    versuche: int
    medien: str | None
    ergebnis: str | None
    fehler: str | None


class Warteschlange:
    def __init__(self, db: Path | None = None):
        self.db = db or heimat() / "queue.db"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(self.db, timeout=30, isolation_level=None)
        self.con.execute("PRAGMA journal_mode=WAL")
        self.con.execute(
            """CREATE TABLE IF NOT EXISTS auftraege (
                id INTEGER PRIMARY KEY,
                eingabe TEXT NOT NULL UNIQUE,
                schluessel TEXT UNIQUE,          -- z. B. tiktok:7720426023405260040, gegen Doppelte
                zustand TEXT NOT NULL DEFAULT 'offen',
                versuche INTEGER NOT NULL DEFAULT 0,
                medien TEXT, ergebnis TEXT, fehler TEXT,
                angelegt REAL NOT NULL, geaendert REAL NOT NULL)"""
        )

    # ------------------------------------------------------------ füllen und lesen

    def add(self, eingaben: list[str]) -> tuple[int, int]:
        """Fügt Links oder Dateipfade hinzu. Gibt (neu, schon da) zurück."""
        neu = 0
        for e in eingaben:
            e = e.strip()
            if not e:
                continue
            if not e.startswith("http"):
                e = str(Path(e).expanduser().resolve())
            jetzt = time.time()
            cur = self.con.execute(
                "INSERT OR IGNORE INTO auftraege (eingabe, angelegt, geaendert) VALUES (?, ?, ?)", (e, jetzt, jetzt))
            neu += cur.rowcount
        return neu, len([e for e in eingaben if e.strip()]) - neu

    def auftraege(self, zustand: str | None = None) -> list[Auftrag]:
        sql = "SELECT id, eingabe, zustand, versuche, medien, ergebnis, fehler FROM auftraege"
        args: tuple = ()
        if zustand:
            sql, args = sql + " WHERE zustand = ?", (zustand,)
        return [Auftrag(*r) for r in self.con.execute(sql + " ORDER BY id", args)]

    def zaehle(self) -> dict[str, int]:
        z = {k: 0 for k in ZUSTAENDE}
        for zustand, n in self.con.execute("SELECT zustand, COUNT(*) FROM auftraege GROUP BY zustand"):
            z[zustand] = n
        return z

    # ------------------------------------------------------------ abarbeiten

    def naechster(self) -> Auftrag | None:
        """Holt den nächsten offenen Auftrag und markiert ihn als laufend (sicher bei mehreren Workern)."""
        self.con.execute("BEGIN IMMEDIATE")
        try:
            r = self.con.execute(
                "SELECT id FROM auftraege WHERE zustand = 'offen' ORDER BY id LIMIT 1").fetchone()
            if not r:
                self.con.execute("COMMIT")
                return None
            self.con.execute("UPDATE auftraege SET zustand = 'läuft', versuche = versuche + 1, geaendert = ? "
                             "WHERE id = ?", (time.time(), r[0]))
            self.con.execute("COMMIT")
        except BaseException:
            self.con.execute("ROLLBACK")
            raise
        return self.auftraege_by_id(r[0])

    def auftraege_by_id(self, i: int) -> Auftrag:
        r = self.con.execute("SELECT id, eingabe, zustand, versuche, medien, ergebnis, fehler "
                             "FROM auftraege WHERE id = ?", (i,)).fetchone()
        return Auftrag(*r)

    def setze(self, i: int, **felder) -> None:
        felder["geaendert"] = time.time()
        spalten = ", ".join(f"{k} = ?" for k in felder)
        self.con.execute(f"UPDATE auftraege SET {spalten} WHERE id = ?", (*felder.values(), i))

    def merke_schluessel(self, i: int, schluessel: str) -> bool:
        """False, wenn derselbe Inhalt schon unter einem anderen Link in der Schlange steht."""
        try:
            self.setze(i, schluessel=schluessel)
            return True
        except sqlite3.IntegrityError:
            return False

    def aufraeumen(self) -> int:
        """Aufträge, die beim letzten Lauf hängen geblieben sind (Abbruch), wieder öffnen."""
        return self.con.execute("UPDATE auftraege SET zustand = 'offen', versuche = MAX(versuche - 1, 0) "
                                "WHERE zustand = 'läuft'").rowcount

    def entferne(self, i: int) -> bool:
        """Löscht einen Auftrag, der gerade nicht läuft. Ergebnisdateien bleiben liegen."""
        return self.con.execute("DELETE FROM auftraege WHERE id = ? AND zustand != 'läuft'", (i,)).rowcount == 1

    def retry(self) -> int:
        return self.con.execute("UPDATE auftraege SET zustand = 'offen', versuche = 0, fehler = NULL "
                                "WHERE zustand = 'fehler'").rowcount


# ---------------------------------------------------------------- Laden


def links_aus_text(text: str) -> list[str]:
    return [u.rstrip(".,;") for u in _URL.findall(text)]


def _tiktok_id(url: str) -> str | None:
    m = re.search(r"tiktok\.com/@[^/]+/(?:video|photo)/(\d+)", url)
    return m.group(1) if m else None


def _aufloesen(url: str) -> str:
    """Kurzlinks wie vm.tiktok.com folgen, ohne die Seite zu laden."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": _UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.geturl()


def lade(url: str, ziel: Path) -> tuple[Path, str]:
    """Lädt einen Link nach `ziel`. Gibt (Datei oder Folienordner, Schlüssel) zurück."""
    ziel.mkdir(parents=True, exist_ok=True)
    echt = _aufloesen(url) if "vm.tiktok.com" in url or "vt.tiktok.com" in url else url
    tid = _tiktok_id(echt)
    if tid and "/photo/" in echt:
        return _lade_fotos(echt, tid, ziel), f"tiktok:{tid}"
    import yt_dlp

    opts = {"outtmpl": str(ziel / "%(id)s.%(ext)s"), "writeinfojson": True, "quiet": True,
            "no_warnings": True, "noprogress": True}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(echt, download=True)
        datei = Path(ydl.prepare_filename(info))
    schluessel = f"{info.get('extractor_key', 'web').lower()}:{info.get('id')}"
    return datei, schluessel


def _lade_fotos(url: str, tid: str, ziel: Path) -> Path:
    """TikTok-Fotoslides: Bilder aus den Seitendaten, Ton über yt-dlp. Ergibt einen Folienordner."""
    ordner = ziel / tid
    ordner.mkdir(exist_ok=True)
    video_url = url.split("?")[0].replace("/photo/", "/video/")
    req = urllib.request.Request(video_url, headers={"User-Agent": _UA})
    html = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "replace")
    m = re.search(r'id="__UNIVERSAL_DATA_FOR_REHYDRATION__"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise RuntimeError("Seitendaten des Bilder-Posts nicht gefunden")
    scope = json.loads(m.group(1)).get("__DEFAULT_SCOPE__", {})
    detail = scope.get("webapp.video-detail") or scope.get("webapp.reflow.video.detail")
    if not detail:
        raise RuntimeError("Bilder-Post ohne Detaildaten (vielleicht privat oder gelöscht)")
    item = detail["itemInfo"]["itemStruct"]
    bilder = item.get("imagePost", {}).get("images", [])
    if not bilder:
        raise RuntimeError("Bilder-Post ohne Bilder")
    for n, b in enumerate(bilder, 1):
        quellen = b.get("imageURL", {}).get("urlList", [])
        letzter: Exception | None = None
        for q in quellen:
            try:
                daten = urllib.request.urlopen(urllib.request.Request(q, headers={"User-Agent": _UA}), timeout=30).read()
                (ordner / f"{n:02d}.jpg").write_bytes(daten)
                break
            except Exception as ex:  # noqa: BLE001 - nächste Spiegel-URL versuchen
                letzter = ex
        else:
            raise RuntimeError(f"Bild {n} nicht ladbar: {letzter}")
    (ordner / f"{tid}.info.json").write_text(json.dumps({
        "id": tid, "webpage_url": url.split("?")[0], "uploader": item.get("author", {}).get("uniqueId"),
        "description": item.get("desc"),
    }, ensure_ascii=False, indent=2), "utf-8")
    try:  # Ton ist bei Fotoslides oft nur Musik; fehlt er, reicht die OCR
        import yt_dlp

        with yt_dlp.YoutubeDL({"outtmpl": str(ordner / "ton.%(ext)s"), "quiet": True, "no_warnings": True,
                               "noprogress": True, "format": "audio"}) as ydl:
            ydl.download([video_url])
    except Exception:  # noqa: BLE001
        pass
    return ordner


# ---------------------------------------------------------------- Übersicht


def _titel(a: Auftrag) -> str:
    """Erste Zeile der Bildunterschrift aus dem Ergebnis oder der yt-dlp-Info, sonst leer."""
    kandidaten = []
    if a.ergebnis:
        kandidaten.append(Path(a.ergebnis).with_suffix(".json"))
    if a.medien:
        m = Path(a.medien)
        kandidaten += sorted(m.glob("*.info.json")) if m.is_dir() else [m.with_suffix(".info.json")]
    for k in kandidaten:
        try:
            d = json.loads(k.read_text("utf-8"))
        except Exception:  # noqa: BLE001
            continue
        text = (d.get("meta", {}).get("beschreibung") or d.get("description") or d.get("title") or "").strip()
        if text:
            zeile = re.sub(r"\s+#\S+", "", text.splitlines()[0]).strip()
            return zeile[:110] + ("…" if len(zeile) > 110 else "")
    return ""


def status_markdown(q: Warteschlange, name: str = "Warteschlange") -> str:
    z = q.zaehle()
    gesamt = sum(z.values())
    z_md = [f"## {name}", "",
            f"{z['fertig']} von {gesamt} fertig, {z['läuft']} läuft, {z['offen']} wartet, "
            f"{z['fehler']} fehlgeschlagen, {z['doppelt']} doppelt.", ""]

    def zeile(a: Auftrag, mit_ergebnis: bool = False) -> str:
        t = _titel(a)
        teile = [f"[{a.id}]", f"<{a.eingabe}>"]
        if t:
            teile.append(f"– {t}")
        if mit_ergebnis and a.ergebnis:
            teile.append(f"(`{Path(a.ergebnis).name}`)")
        return "- " + " ".join(teile)

    for zustand, titel in (("läuft", "Läuft gerade"), ("fehler", "Fehlgeschlagen"), ("offen", "Wartet"),
                           ("fertig", "Fertig"), ("doppelt", "Doppelt")):
        liste = q.auftraege(zustand)
        if not liste:
            continue
        z_md += [f"### {titel} ({len(liste)})", ""]
        if zustand == "fertig":
            liste = list(reversed(liste))  # neueste zuerst
        for a in liste:
            z_md.append(zeile(a, mit_ergebnis=zustand == "fertig"))
            if zustand == "fehler" and a.fehler:
                z_md.append(f"  - {a.fehler}")
        z_md.append("")
    return "\n".join(z_md)


def schreibe_status(q: Warteschlange, datei: Path, name: str = "Warteschlange") -> None:
    jetzt = time.strftime("%Y-%m-%d %H:%M")
    inhalt = f"# {name}\n\nStand: {jetzt}\n\n" + status_markdown(q, name).split("\n", 2)[2]
    tmp = datei.with_suffix(".tmp")
    tmp.write_text(inhalt, "utf-8")
    tmp.replace(datei)


# ---------------------------------------------------------------- Worker


def _beschreibung(quelle: Path) -> str | None:
    infos = sorted(quelle.glob("*.info.json")) if quelle.is_dir() else [quelle.with_suffix(".info.json")]
    for info in infos:
        if info.exists():
            try:
                return json.loads(info.read_text("utf-8")).get("description") or None
            except Exception:  # noqa: BLE001
                return None
    return None


def arbeite(q: Warteschlange, aus: Path, watch: bool = False, pause: float = 10.0,
            status_datei: Path | None = None, **kw) -> int:
    """Arbeitet offene Aufträge ab. Gibt die Zahl der fertigen zurück."""
    from .cli import schreibe_ergebnis
    from .kern import read

    medien_root = heimat() / "medien"
    aus.mkdir(parents=True, exist_ok=True)
    if n := q.aufraeumen():
        print(f"{n} abgebrochene Aufträge wieder geöffnet", file=sys.stderr)
    fertig = 0
    while True:
        if status_datei:
            schreibe_status(q, status_datei)
        a = q.naechster()
        if a is None:
            if not watch:
                return fertig
            time.sleep(pause)
            continue
        print(f"[{a.id}] {a.eingabe}", file=sys.stderr, flush=True)
        try:
            if a.eingabe.startswith("http"):
                quelle, schluessel = (Path(a.medien), None) if a.medien and Path(a.medien).exists() else \
                    lade(a.eingabe, medien_root / str(a.id))
                if schluessel and not q.merke_schluessel(a.id, schluessel):
                    q.setze(a.id, zustand="doppelt", medien=str(quelle))
                    print("    schon in der Schlange (anderer Link, gleicher Inhalt)", file=sys.stderr)
                    continue
                q.setze(a.id, medien=str(quelle))
            else:
                quelle = Path(a.eingabe)
                if not quelle.exists():
                    raise FileNotFoundError(quelle)
            r = read(quelle, **kw)
            if text := _beschreibung(quelle):
                r.meta["beschreibung"] = text  # Bildunterschrift: bei Tool-Listen oft die vollständigste Quelle
            name = schreibe_ergebnis(aus, quelle, r, quelle_url=a.eingabe if a.eingabe.startswith("http") else None)
            q.setze(a.id, zustand="fertig", ergebnis=str(aus / f"{name}.md"), fehler=None)
            fertig += 1
            print(f"    fertig: {name}.md ({len(r.only_on_screen)} nur eingeblendet)", file=sys.stderr)
        except KeyboardInterrupt:
            q.setze(a.id, zustand="offen")
            raise
        except Exception as ex:  # noqa: BLE001
            zustand = "fehler" if a.versuche >= MAX_VERSUCHE else "offen"
            q.setze(a.id, zustand=zustand, fehler=f"{type(ex).__name__}: {ex}"[:500])
            print(f"    Fehler ({a.versuche}/{MAX_VERSUCHE}): {ex}", file=sys.stderr)
            if zustand == "offen":
                # ans Ende der Schlange, damit ein kaputter Link die anderen nicht blockiert
                q.con.execute("UPDATE auftraege SET id = (SELECT MAX(id) + 1 FROM auftraege) WHERE id = ?", (a.id,))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="unsaid-queue", description="Links sammeln und nacheinander auswerten.")
    sub = ap.add_subparsers(dest="befehl", required=True)
    p_add = sub.add_parser("add", help="Links oder Dateien hinzufügen; '-' liest Text mit Links von stdin")
    p_add.add_argument("eingaben", nargs="+")
    p_status = sub.add_parser("status", help="Zustand der Schlange")
    p_status.add_argument("--md", type=Path, help="Übersicht als Markdown in diese Datei schreiben")
    p_run = sub.add_parser("run", help="Offene Aufträge abarbeiten")
    p_run.add_argument("--aus", type=Path, default=Path("unsaid-ergebnis"))
    p_run.add_argument("--watch", action="store_true", help="danach auf neue Einträge warten")
    p_run.add_argument("--modell", default="large-v3-turbo")
    p_run.add_argument("--sprache", default=None)
    p_run.add_argument("--fps", type=float, default=1.0)
    p_run.add_argument("--status-datei", type=Path, help="Markdown-Übersicht, nach jedem Auftrag aktualisiert")
    sub.add_parser("retry", help="Fehlgeschlagene erneut öffnen")
    a = ap.parse_args(argv)
    q = Warteschlange()

    if a.befehl == "add":
        eingaben: list[str] = []
        for e in a.eingaben:
            if e == "-":
                eingaben += links_aus_text(sys.stdin.read())
            elif e.startswith("http"):
                eingaben += links_aus_text(e)
            else:
                eingaben.append(e)
        neu, alt = q.add(eingaben)
        print(f"{neu} neu, {alt} schon in der Schlange")
    elif a.befehl == "status" and a.md:
        schreibe_status(q, a.md)
        print(f"Übersicht in {a.md}")
    elif a.befehl == "status":
        z = q.zaehle()
        print(", ".join(f"{k}: {v}" for k, v in z.items()))
        for x in q.auftraege("fehler"):
            print(f"  Fehler [{x.id}] {x.eingabe}: {x.fehler}")
        for x in q.auftraege("läuft"):
            print(f"  läuft [{x.id}] {x.eingabe}")
    elif a.befehl == "run":
        n = arbeite(q, a.aus, watch=a.watch, status_datei=a.status_datei,
                    modell=a.modell, sprache=a.sprache, fps=a.fps)
        if a.status_datei:
            schreibe_status(q, a.status_datei)
        print(f"{n} fertig. {q.zaehle()}")
    elif a.befehl == "retry":
        print(f"{q.retry()} wieder geöffnet")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
