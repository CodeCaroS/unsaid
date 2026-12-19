# unsaid

Zieht lokal Text aus Bildern, Fotoslide-Ordnern und Videos: was gesagt wird, was eingeblendet ist und was **nur** eingeblendet ist. Letzteres ist bei TikToks oft das Eigentliche: die Liste, die Zahl, der Link, der Name, den niemand vorliest.

Der Name kommt von genau diesem Teil: Das Gesprochene liefert jedes Transkript-Tool, das Ungesagte nicht. Bis Version 0.3 hieß das Paket `sichten`. `sichte()` und `sichte_alle()` funktionieren weiter als andere Namen für `read()` und `read_all()`.

## Als Docker-App (Windows, Mac, Linux)

Eine kleine Weboberfläche: Links einwerfen oder Dateien hochladen, im Hintergrund arbeitet ein Worker die Schlange ab, die Ergebnisse liest man im Browser oder als Dateien im Ordner `ergebnisse/`.

**Einmal einrichten**

1. [Docker Desktop](https://www.docker.com/products/docker-desktop/) installieren und starten. Unter Windows mit WSL 2, das schlägt der Installer selbst vor.
2. In Docker Desktop unter *Settings → Resources* mindestens 6 GB Arbeitsspeicher geben (bei WSL 2 gilt die Grenze aus `%UserProfile%\.wslconfig`, Standard ist die Hälfte des RAM, das reicht meist).
3. Dieses Repo klonen oder als ZIP laden und im Ordner ein Terminal (PowerShell) öffnen.

**Starten**

```powershell
docker compose up -d --build
```

Dann <http://localhost:8080> öffnen. Der erste Build dauert ein paar Minuten, das erste Video zusätzlich etwa eine Minute länger, weil Whisper sein Modell lädt (gut 1,5 GB, danach im Volume `modelle` gespeichert).

**Was wo liegt**

| Ort | Inhalt |
|---|---|
| `./ergebnisse/` | `.md` und `.json` pro Video, `index.jsonl`, direkt im Explorer sichtbar |
| Volume `daten` | Warteschlange (SQLite), geladene Videos, Uploads |
| Volume `modelle` | Whisper-Modell und Ergebnis-Cache |

**Alltag**

```powershell
docker compose logs -f worker      # zusehen, was gerade läuft
docker compose down                # stoppen, alles bleibt erhalten
docker compose up -d               # wieder starten, macht dort weiter, wo es war
docker compose build --build-arg YTDLP_AKTUELL=1 && docker compose up -d   # wenn TikTok-Links plötzlich scheitern
docker compose run --rm worker unsaid-queue status   # die Kommandozeile geht auch im Container
```

Einstellungen (Whisper-Modell, Port, RAM-Grenze) stehen in `.env.example`. Kopieren nach `.env` und anpassen, dann `docker compose up -d`. Mit `UNSAID_MODELL=small` geht es mehrfach schneller, auf Deutsch aber ungenauer.

Die Oberfläche ist nur auf dem eigenen Rechner erreichbar (`127.0.0.1`), sie hat kein Passwort. Der Container rechnet auf der CPU. Eine NVIDIA-GPU ließe sich über die Compose-Option `gpus` einbinden, braucht dann aber ein CUDA-Basisimage.

## Ohne Docker einrichten

Einmal [uv](https://docs.astral.sh/uv/) installieren, dann im Ordner:

```
uv sync
```

Auf einem Mac mit Apple Silicon zusätzlich `uv sync --extra mac`. Dann läuft die Transkription über die GPU statt die CPU.

Beim ersten Video lädt Whisper sein Modell herunter (large-v3-turbo, gut 1,5 GB). Die OCR-Modelle sind schon im Paket.

## Benutzen

```
uv run unsaid clip.mp4
uv run unsaid ~/Downloads/tiktoks --aus wissen
uv run unsaid post_123/            # Ordner mit Bildern + Audio = eine Fotoslide-Folge
uv run unsaid clip.mp4 --modell small --sprache de   # schneller, nur Deutsch
```

Pro Datei entstehen im Zielordner eine `.json` und eine `.md`, dazu eine `index.jsonl` über alle. Ein zweiter Lauf über dieselben Dateien kommt aus dem Cache (`~/.cache/unsaid`, änderbar über `UNSAID_CACHE`). `--neu` rechnet trotzdem neu.

Ordnerregeln: Ein Unterordner mit Bildern zählt als eine Slide-Folge (so legt man TikTok-Fotoposts ab). Lose Bilder im übergebenen Ordner werden einzeln gelesen, außer daneben liegt eine Audiodatei.

## Warteschlange

Für viele Links auf einmal: sammeln, dann nacheinander laden und auswerten.

```bash
uv run unsaid-queue add https://vm.tiktok.com/… https://vm.tiktok.com/…
pbpaste | uv run unsaid-queue add -     # beliebiger Text, die Links werden herausgesucht
uv run unsaid-queue run --aus ~/unsaid-ergebnis
uv run unsaid-queue run --watch          # läuft weiter und nimmt neue Links mit
uv run unsaid-queue status
uv run unsaid-queue status --md status.md    # Übersicht mit Link und Titel pro Eintrag
uv run unsaid-queue run --status-datei status.md   # hält die Übersicht beim Abarbeiten aktuell
uv run unsaid-queue retry                # Fehlgeschlagene noch einmal
```

- Die Schlange ist eine SQLite-Datei unter `~/.local/share/unsaid/queue.db` (anderer Ort: `UNSAID_HOME`). Geladene Medien liegen daneben in `medien/`.
- Neue Links kann man jederzeit hinzufügen, auch während `run` läuft. Nach einem Abbruch macht `run` beim nächsten Start weiter.
- Doppelte Links werden erkannt, auch wenn zwei Kurzlinks auf dasselbe Video zeigen (Zustand `doppelt`).
- Ein kaputter Link wird bis zu dreimal versucht und rückt dabei ans Ende, damit er die anderen nicht aufhält.
- TikTok-Bilder-Posts werden als Ordner mit allen Bildern und dem Ton geladen und als Folien ausgewertet.
- Die Bildunterschrift landet als `meta.beschreibung` im Ergebnis, der Link als `meta.url`. Bei Tool-Listen steht in der Unterschrift oft mehr als im Video.

## Als Bibliothek

```python
from unsaid import read, read_all

r = read("clip.mp4")            # eine Datei oder ein Slide-Ordner -> Result
r.only_on_screen                   # Liste der Texte, die nie gesagt werden
r.to_dict()                        # das JSON unten

for pfad, r in read_all("ordner/"):   # Generator, r ist Result oder Exception
    ...
```

## Felder (Schema `unsaid/1`)

| Feld | Inhalt |
|---|---|
| `kind` | `video`, `image` oder `slides` |
| `language` | von Whisper erkannt, `null` ohne Sprache |
| `transcript` | ganzer gesprochener Text |
| `segments[]` | `start`, `end`, `text` |
| `screen_texts[]` | `text`, `start`/`end` (Video, Sekunden), `image` (Slides), `y` (0 oben, 1 unten), `confidence`, `kind` (`text`, `handle`, `hashtag`, `link`), `spoken`, `match` (0-100) |
| `only_on_screen[]` | Bildschirmtexte mit `spoken = false`, ohne @-Handles, ohne Dubletten |
| `timeline[]` | `t`, `source` (`speech`/`screen`), `text`, nach Zeit sortiert, eingebrannte Untertitel schon herausgefiltert |
| `screen_texts[].busy` | `true`, wenn die Zeile aus einem textvollen Frame stammt (Bildschirmaufnahme, Screenshot). Solche Zeilen und alles, was kürzer als 2 s steht, zählen nicht zu `only_on_screen` |
| `meta` | Laufzeit, Modell, `frames_read`, bei Problemen `transcript_error` |

## Warum so gebaut

**Python mit uv.** Alle brauchbaren lokalen Modelle für Sprache und Schrift haben ihre beste Anbindung in Python. uv macht daraus eine Umgebung, die sich auf jedem Rechner mit einem Befehl gleich aufbaut.

**RapidOCR statt Tesseract.** TikTok-Text ist weiße Schrift mit Kontur über bewegtem Bild. Tesseract ist für Scans mit schwarzem Text auf Weiß gebaut, RapidOCR (PP-OCR-Modelle über ONNX) für Text in Fotos. Läuft auf der CPU, Umlaute und ß werden erkannt.

**Abgleich statt zwei getrennter Textberge.** Viele Clips blenden das Gesprochene als Untertitel ein. Ohne Abgleich steht jeder Satz doppelt im Ergebnis. Jede Bildschirmzeile wird darum mit dem verglichen, was im selben Zeitfenster (±2 s) gesagt wird. Was übrig bleibt, landet in `only_on_screen`.

**Video-OCR nur bei Veränderung.** Es wird 1 Frame pro Sekunde angesehen, aber nur gelesen, wenn sich irgendwo ein Bildbereich deutlich ändert. Bei Folien- und Bildschirmaufnahmen spart das den Großteil der Arbeit. Gleiche Zeilen über mehrere Frames werden zu einer Einblendung mit Start und Ende zusammengeführt. Liest die OCR eine Zeile vor unruhigem Hintergrund einmal falsch, gewinnt die sicherste Lesart.

**Whisper ohne Musik-Erfindungen.** Bei Musik ohne Sprache schreibt Whisper gern „Untertitel im Auftrag des ZDF“ oder „Vielen Dank fürs Zuschauen“. Ein Sprachfilter (VAD) lässt Musikstellen weg, bekannte Phantomsätze werden gestrichen.

## Grenzen

- Handschrift und stark verzerrte Effektschrift liest die OCR schlecht.
- Text, der über mehrere Zeilen umbricht, kommt als einzelne Zeilen heraus.
- Ohne GPU braucht large-v3-turbo auf der CPU grob 1,5-mal so lange wie der Clip (gemessen: 11-s-Clip in 16 s auf 4 Kernen, inklusive Modell laden). Mit `--modell small` geht es mehrfach schneller, auf Deutsch aber ungenauer.

## Tests

```
uv run pytest
```

## Abgleich mit dem Lexikon

```
uv sync --extra lexikon
ant auth login          # oder ANTHROPIC_API_KEY setzen
uv run unsaid-lexikon unsaid-ergebnis/ --vault ~/lexikon --aus lexikon-abgleich.md
```

Für jedes Ergebnis fragt Claude (Opus 5.5) mit dem ganzen Inhaltsverzeichnis im Kontext, welche Fachbegriffe das Video behandelt. Der Code prüft jede Antwort gegen die echten Dateien und korrigiert Namen und Status. Der Bericht hat drei Teile: was fehlt (sortiert nach Anzahl Videos, mit Link zum Video und Hinweis, ob der Begriff schon irgendwo verlinkt ist), was es schon gibt, und Behauptungen aus den Videos, die erst mit Primärquellen belegt werden müssten. Das Video ist nie die Quelle eines Eintrags.

Das Lexikon steht bei jedem Aufruf gleich am Anfang und wird gecacht. Pro Video zahlt man danach im Wesentlichen nur das Transkript. Antworten liegen als `*.lexikon.json` neben den Ergebnissen, ein zweiter Lauf fragt nicht noch einmal.
