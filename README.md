<p align="center">
  <img src="docs/logo.svg" alt="unsaid" width="420">
</p>

<p align="center">
  <b>Read what a video shows but never says.</b><br>
  unsaid turns short videos into text you can search and copy: the transcript, the text on screen, and, highlighted, everything that is <i>only</i> on screen. Local, private, one <code>docker compose up</code>.
</p>

<p align="center">
  <a href="https://github.com/CodeCaroS/unsaid/actions/workflows/ci.yml"><img src="https://github.com/CodeCaroS/unsaid/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11–3.13-111111" alt="Python 3.11–3.13">
  <img src="https://img.shields.io/badge/license-MIT-111111" alt="MIT license">
  <img src="https://img.shields.io/badge/runs-100%25%20local-111111" alt="Runs 100% local">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/ui-home-dark.png">
    <img src="docs/screenshots/ui-home-light.png" alt="The unsaid start page: a queue reading one video with two waiting, and below a library of finished videos as cards, each with its preview, channel, hashtags and the lines it only showed on screen, highlighted in yellow" width="820">
  </picture>
</p>

---

## Why

"5 AI tools I use every day", and then the voice says *"this one"*, *"and this one"*, while the names, links, commands and numbers flash by on screen. Transcript tools miss all of it, and pausing a video five times to copy a URL is no way to learn.

unsaid reads both channels and compares them. What is said and also shown (burned-in subtitles) drops out. What is only shown stays, with the second it appeared, ready to copy.

## What you get

- **Paste links, get text.** TikTok, YouTube, Instagram and [everything else yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), or your own videos, voice memos, images and photo carousels. Paste a whole chat or note: the links are picked out.
- **A queue that survives anything.** Hundreds of links at once, processed one after another, with progress and the time left. Stop the computer, start it again, and it continues where it left off. Duplicates are recognised before anything is downloaded.
- **A library to work from.** Every finished video is a card with its preview and its finds first. Filter by channel, hashtags or text, copy a line with one click, mark what you have taken over as read.
- **Your TikTok favorites, saved for good.** Import the TikTok data archive and keep every saved post, even after it is deleted on TikTok. Pick the ones worth reading and send them to the queue, or export the list.
- **Markdown and JSON for every video,** for your notes or as input for a language model.
- **Nothing leaves your computer.** OCR and speech recognition run locally ([RapidOCR](https://github.com/RapidAI/RapidOCR), [Whisper](https://github.com/openai/whisper)). No account, no API key, no telemetry.

### The result page

Speech and screen text on one time axis. The yellow lane is what the video only showed: here six tools and their links, none of them spoken.

<p align="center">
  <img src="docs/screenshots/ui-result.png" alt="A result page: lanes for said, shown and only shown on one time axis. The only-shown lane holds six tool names such as perplexity.ai and gamma.app, listed again below with the second each appeared" width="720">
</p>

### Favorites

Your saved TikToks as a collection of their own: how many there are, what is new since the last import, what unsaid has read already. Nothing is downloaded until you choose.

<p align="center">
  <img src="docs/screenshots/ui-favorites.png" alt="The Favorites page in the blue theme: counts for saved, new in the last import, not queued yet and processed, the archive upload, and a list of saved posts with their status, processed, in the queue or saved" width="820">
</p>

### On the phone, in five themes

Light, dark or the system setting, and five themes (plain, blue, contrast, csv, pencil). The UI is built with [joinery](https://github.com/CodeCaroS/joinery), works at 320 px, by keyboard and with a screen reader (WCAG 2.2 AA, checked in CI).

<p align="center">
  <img src="docs/screenshots/ui-phone-dark.png" alt="The library on a phone in dark mode with the blue theme: a video card with its preview and four highlighted finds" width="300">
</p>

### How it decides what was only shown

- **Spoken:** a Whisper transcript (`large-v3-turbo` by default).
- **On screen:** OCR on every frame that changes. Overlays are tracked over time with a start and an end.
- **Only on screen:** every overlay that is not said within ±2 seconds. Subtitles, pages scrolled past, counters and noise such as audio waveforms drop out.

The screenshots show made-up demo data (`scripts/screenshots/`), built with unsaid's own matching code.

## Quick start (Docker)

You need [Docker Desktop](https://www.docker.com/products/docker-desktop/) on Windows or macOS, or Docker Engine with the Compose plugin on Linux.

```bash
git clone https://github.com/CodeCaroS/unsaid.git
cd unsaid
docker compose up -d --build
```

Then open **<http://localhost:8080>**.

- The first build takes a few minutes. The first video takes about a minute longer because Whisper downloads its model (about 1.5 GB). The model is kept in a Docker volume after that.
- Give Docker at least **6 GB of memory**. On Windows with WSL 2 the limit comes from `%UserProfile%\.wslconfig` and defaults to half of your RAM, which is usually enough.
- On **Linux**, create the results folder for the container user first: `mkdir -p results && sudo chown 10001 results`.

Everyday commands:

```bash
docker compose logs -f worker                        # watch what is being processed
docker compose down                                  # stop (queue, models and results are kept)
docker compose up -d                                 # start again, continues where it stopped
docker compose run --rm worker unsaid-queue status   # the command line works inside the container too
docker compose build --build-arg YTDLP_UPDATE=1 && docker compose up -d   # links suddenly fail? update yt-dlp
```

### Updating

On Windows, double-click **`update.cmd`** in the unsaid folder (or run `scripts\update.ps1 -Shortcut` once for an *Update unsaid* icon on the desktop). It pulls the newest version, builds the new image while the old containers keep working, and then restarts them. If the queue is busy, it asks: restart now, or wait until the queue is empty and restart then.

The queue is never lost. It lives in the `data` volume and the results in `./results`, which a rebuild does not touch. A video that is being read during the restart goes back into the queue and is read again from the start; if the worker is stopped hard, the next start reopens it. Options: `-WhenIdle` (wait without asking), `-Now`, `-UpdateYtDlp` (also pull the newest yt-dlp).

On macOS and Linux the same steps are `git pull && docker compose build && docker compose up -d`.

### Where things are

| Place | What it holds |
|---|---|
| `./results/` | one `.md` and one `.json` per video plus `index.jsonl`, visible right in your file manager |
| volume `data` | the queue (SQLite), uploads, and videos while they are processed |
| volume `models` | the Whisper model and the result cache |

### Favorites from TikTok

The *Favorites* page keeps the posts you saved on TikTok as a collection of their own. A favorite is not a job: nothing is downloaded until you pick posts and press *Process selected*, which puts them into the queue like pasted links.

1. In the TikTok app: Profile, ☰, *Settings and privacy*, *Account*, *Download your data*. Choose **All data** (favorites are only in the full archive, not in *Activity*) and JSON or TXT. TikTok takes a few hours to a few days.
2. On the *Favorites* page, choose the ZIP as it comes (or `user_data_tiktok.json`, or `Favorite Videos.txt`), up to 300 MB.
3. Search and filter, then *Process selected*, or export the list as TXT (one link per line), CSV or JSON.

Importing a newer archive adds only what is new; each import is logged with how many posts were new, already saved or skipped. Only TikTok post links are taken, nothing is fetched while importing, and queued favorites are downloaded with the same checks as every other link (see Security). Favorites are stored next to the queue in the `data` volume and stay when a video is deleted on TikTok or a job is removed. unsaid does not read the logged-in TikTok website and does not use TikTok's Data Portability API (it needs an approved developer organization).

### Share from your phone

Tap *Share* on a TikTok (or any video link) on your phone, pick **unsaid**, and the link lands in the queue on your computer. The phone talks to a small inbox, `POST /api/inbox`, that is off until you give it a secret token. The token can only add links: it cannot read results, change settings or delete anything. Links are checked like every other link (no private addresses, `UNSAID_ALLOWED_HOSTS` applies) and duplicates are caught as usual.

**1. Turn the inbox on.** Make a token and put it into `.env`:

```sh
docker compose exec web python -c "import secrets; print(secrets.token_urlsafe(32))"
```

```ini
UNSAID_INBOX_TOKEN=paste-the-token-here
```

Then `docker compose up -d web`. Only the web container restarts; a video being read keeps going. Tokens shorter than 24 characters are refused and the inbox stays off.

**2. Let the phone reach your computer.** unsaid listens only on your computer by default. Pick one of these, never a port forward on your router:

- **Tailscale (recommended, also away from home).** Install [Tailscale](https://tailscale.com/download) on the computer and the phone and sign in to both with the same account. Then on the computer:

  ```sh
  tailscale serve --bg 8080
  ```

  unsaid is now at `https://<computer-name>.<your-tailnet>.ts.net`, encrypted, for the devices in your tailnet only, and the published port stays on `127.0.0.1`. (Use your `UNSAID_PORT` if you changed it.) This opens the whole UI to the tailnet, not only the inbox, so set `UNSAID_PASSWORD` too, especially if you share devices or have others in your tailnet. Add the name to `UNSAID_WEB_HOSTS` (for example `UNSAID_WEB_HOSTS=localhost,127.0.0.1,[::1],my-pc.tail1234.ts.net`) and run `docker compose up -d web`. Tailscale asks once to turn on HTTPS certificates for your tailnet. `tailscale serve off` stops it. Do not use `tailscale funnel`: that puts unsaid on the public internet.
- **Same Wi-Fi only.** Set `UNSAID_PASSWORD`, `UNSAID_BIND=0.0.0.0` and add the computer's IP address to `UNSAID_WEB_HOSTS` (see Security below), then `docker compose up -d web`. Windows asks whether to allow Docker on private networks. The address is `http://192.168.x.y:8080`. Without HTTPS the token travels readable over the Wi-Fi, so only use this on a network you trust, and not on public Wi-Fi.

**3. Add the share action.**

*iPhone and iPad* (Shortcuts app):

1. New shortcut, name it **unsaid**. In its details (ⓘ) turn on *Show in Share Sheet* and let it receive *URLs* and *Text*.
2. Add *Get Contents of URL*. URL: `https://<computer-name>.<your-tailnet>.ts.net/api/inbox` (or the Wi-Fi address). Method *POST*. Header `Authorization` with the value `Bearer <your token>`. Request body *JSON* with one field `url` (Text) set to *Shortcut Input*.
3. Add *Get Dictionary Value* for the key `message`, then *Show Notification* with it. Errors carry a `message` too, so the notification says why a share failed.

In TikTok, tap *Share*, then *More* (or *Other*) to open the share sheet, and choose **unsaid**. The notification says *Added to the unsaid queue* or *Already in the unsaid queue*.

*Android* ([HTTP Shortcuts](https://github.com/Waboodoo/HTTP-Shortcuts), free and open source):

1. Create a variable, for example `shared`, and allow it to receive values shared from other apps (*Share into*).
2. Create a shortcut **unsaid**: method *POST*, the same URL, header `Authorization: Bearer <your token>`, request body *Custom text* with content type `text/plain` and the body `{shared}` (insert the variable). The inbox finds the link in whatever text TikTok shares.
3. Let the shortcut show the response as a toast. It then appears in the share menu of other apps.

**Answers** (handy when a shortcut does not work): `202` added (or already queued), `400` no link or a refused link (the reason is in `detail`), `401` missing or wrong token, `404` inbox off, `413` more than 10 links or more than 8 KB, `421` unknown host name (add it to `UNSAID_WEB_HOSTS`), `429` too many requests: 30 shares a minute, and after 20 wrong tokens in 10 minutes the inbox pauses, also for the right token. Requests without any token are refused but never counted, so a website you visit cannot pause the inbox. If DNS is down for a moment, the link is queued anyway and checked before it is downloaded.

To try it from the computer:

```sh
curl -X POST http://localhost:8080/api/inbox -H "Authorization: Bearer <your token>" -H "Content-Type: application/json" -d "{\"url\": \"https://vm.tiktok.com/abc/\"}"
```

### Configuration

Copy `.env.example` to `.env`, change what you need, and run `docker compose up -d` again.

| Variable | Default | Meaning |
|---|---|---|
| `UNSAID_MODEL` | `large-v3-turbo` | Whisper model. `small` is several times faster and less accurate. |
| `UNSAID_PORT` | `8080` | port on your computer |
| `UNSAID_MEMORY` | `6g` | memory limit of the worker |
| `UNSAID_PASSWORD` | empty | password for the web UI (any user name) |
| `UNSAID_ALLOWED_HOSTS` | empty | only accept links to these sites, e.g. `tiktok.com,youtube.com,youtu.be` |
| `UNSAID_MAX_DOWNLOAD_MB` | `500` | largest file that is downloaded |
| `UNSAID_MAX_DURATION` | `3600` | longest video in seconds; livestreams are refused |
| `UNSAID_ALLOW_GENERIC` | `0` | `1` also downloads direct media links from sites yt-dlp has no extractor for |
| `UNSAID_KEEP_MEDIA` | `0` | `1` keeps downloaded videos and uploads after processing. By default they are deleted once the result is written. (Your own files stay: the upload is a copy.) |
| `UNSAID_ALLOW_PRIVATE` | `0` | `1` allows links into your own network, e.g. a NAS (only if you trust everyone who can add links) |
| `UNSAID_BIND` | `127.0.0.1` | network address the UI is published on, see below |
| `UNSAID_WEB_HOSTS` | `localhost,127.0.0.1,[::1]` | host names the UI answers to |
| `UNSAID_INBOX_TOKEN` | empty | turns on the inbox for sharing links from your phone (at least 24 characters), see [Share from your phone](#share-from-your-phone) |

## Security

unsaid is built to run on a personal computer and to handle links it did not choose.

- **Only reachable from your computer.** The UI is published on `127.0.0.1` and answers only to `localhost`, which also blocks DNS-rebinding attacks from websites you visit.
- **No cross-site requests.** Every change needs a header that other websites cannot send without permission, and unsaid never grants that permission. The phone inbox is the one exception: it needs its token instead, which other websites cannot send either, and it can only add links. A strict Content Security Policy, `X-Frame-Options: DENY` and `nosniff` are set on every response, also on refused ones. Trusted Types are on, so no script can turn text into HTML.
- **Passwords can't be guessed quickly.** After 10 wrong passwords within a minute, new sign-ins have to wait, also with the right password. A browser that was signed in before (it holds a cookie) carries on, until unsaid is restarted. When the UI starts, its log (`docker compose logs web`) warns if it answers to other host names without a password, or if the password is shorter than 15 characters.
- **Links can't reach your network.** Before anything is downloaded, the host is resolved and refused if it points to localhost, a private range or a cloud metadata address. While a download runs, every connection is checked again at the moment it is opened, including the ones yt-dlp makes on its own (API calls, media links, redirects), so a host that changes its DNS answer cannot slip through. (Behind an HTTP proxy, set with `HTTPS_PROXY`, unsaid only sees the connection to the proxy; the proxy then has to refuse private addresses itself.) Only sites with a yt-dlp extractor are allowed. Playlists, channels and livestreams are refused, and downloads are capped in size, length and time. FFmpeg may only join files that are already downloaded; a video that FFmpeg would have to load from the network itself is refused.
- **Uploads stay in their folder.** File names are cleaned, only images, videos, audio and PDFs are accepted, and each file is limited to 1 GB. Uploads that do not fit on the disk are refused before they are read. Results are always shown escaped.
- **Media files can't point elsewhere.** FFmpeg may open only real video and sound files, so a playlist renamed to `clip.mp4` cannot make it read other files or addresses. Images above 210 megapixels are refused before they are decoded.
- **Locked-down containers.** They run as an unprivileged user on a read-only file system with all Linux capabilities dropped, `no-new-privileges`, and limits on memory and processes. The web container can only read the results.
- **Pinned dependencies.** `uv.lock` pins every Python package and the image is built with `--locked`. Dependabot keeps the lock file and the base image up to date, and CI checks the locked packages for known vulnerabilities every week.

To use the UI from other devices on your network, set `UNSAID_PASSWORD` first, then `UNSAID_BIND=0.0.0.0` and add the computer's name or IP address to `UNSAID_WEB_HOSTS`. The password travels unencrypted, so for anything beyond your home network put a reverse proxy with HTTPS in front.

How to report a vulnerability is described in [SECURITY.md](SECURITY.md).

## Troubleshooting

| Problem | What helps |
|---|---|
| `port is already allocated` | Another program uses port 8080. Set `UNSAID_PORT=8090` in `.env` and open <http://localhost:8090>. |
| The page says "Unknown host" | You opened it under a different name than `localhost`. Use <http://localhost:8080> or add the name to `UNSAID_WEB_HOSTS`. |
| Links fail with an extractor or HTTP error | The site changed. Update yt-dlp: `docker compose build --build-arg YTDLP_UPDATE=1 && docker compose up -d`, then press *Retry failed*. |
| "Refused: … private or local address" | Intended: links into your own network are blocked. Set `UNSAID_ALLOW_PRIVATE=1` only if you trust everyone who can add links. |
| The worker restarts or stops mid-video | It ran out of memory. Give Docker more memory, or use `UNSAID_MODEL=small`. After three such stops the video is marked as failed and the queue goes on; press *Retry failed* once there is more memory. |
| "Too many wrong passwords" | Wait a minute, then sign in again. |
| A card says "Speech not read" | Speech recognition failed, also after a pause, most often because the speech model (1.5 GB, loaded once) could not be downloaded or the memory ran out. Its texts are not marked, because nobody knows whether they were said. Check the connection, the disk space and `docker compose logs worker`, then press *Read again* on the card; until there is a new result, the old one is kept. Videos without a sound track are not affected. |
| Results are missing in `./results` on Linux | The folder must belong to user 10001: `sudo chown 10001 results`. |

## Without Docker

Install [uv](https://docs.astral.sh/uv/), then in the repository:

```bash
uv sync --extra web           # add --extra mac on Apple Silicon for GPU transcription
uv run unsaid clip.mp4
uv run unsaid memo.m4a        # a recording gives a transcript
uv run unsaid ~/Downloads/clips --out results
uv run unsaid post_123/       # a folder of images (+ optional sound) is one photo carousel
uv run unsaid clip.mp4 --model small --language en   # faster, English only
```

Every input produces a `.json` and a `.md` in the output folder, plus a line in `index.jsonl`. Running the same files again reads from the cache (`~/.cache/unsaid`, or `UNSAID_CACHE`). `--force` recomputes.

### Queue

```bash
uv run unsaid-queue add https://www.tiktok.com/@user/video/… https://youtu.be/…
pbpaste | uv run unsaid-queue add -        # any text, the links are picked out
uv run unsaid-queue run --out results      # process everything pending
uv run unsaid-queue run --watch            # keep running and pick up new links
uv run unsaid-queue status
uv run unsaid-queue retry                  # try failed jobs again
uv run unsaid-web                          # the web UI on http://127.0.0.1:8080
```

- The queue lives in `~/.local/share/unsaid/queue.db` (or `UNSAID_HOME`). Links can be added at any time, also while `run` is going, and `run` continues after an interruption.
- Duplicates are recognised even when two short links point to the same video, before the video is downloaded.
- A failing link is tried up to three times, after a pause of 30 seconds and then 3 minutes, and moves to the end of the queue so it does not block the others. Without a network the links wait and no attempt is used up.
- When a link fails for good or is removed, another link to the same video that was set aside as a duplicate gets its turn. Adding a failed link again tries it again.
- The caption is saved as `meta.description` and the link as `meta.url`. With tool lists, the caption often holds more than the video.

### As a library

```python
from unsaid import read, read_all

r = read("clip.mp4")           # a file or a photo-carousel folder -> Result
r.only_on_screen               # the texts that are never said
r.to_dict()                    # the JSON described below

for path, r in read_all("clips/"):   # generator, r is a Result or an Exception
    ...
```

## PDFs

unsaid also reads PDFs: upload them in the web UI, paste a link to a PDF, or run `unsaid file.pdf` (folders work too, every PDF in them is one result).

- **Pages with text** are read from the PDF's own text layer, which is exact and fast.
- **Scanned pages** (a page that is only a picture, or whose text layer is unreadable junk from a broken font) are rendered at 200 dpi and read with the same OCR as images. The result marks them "read with OCR". `--no-ocr` skips them and says how many pages were left out.
- **The result** has `kind: "pdf"` and a `pages[]` list with `page`, `text` and `source` (`text`, `ocr` or `empty`); `meta` holds `page_count`, `pages_ocr`, `chars` and the document `title` when the PDF has one. The Markdown has one section per page, and the library shows page 1 as the preview. A PDF has no speech, so `only_on_screen` stays empty.
- **Links**: a link whose path ends in `.pdf`, or any link that turns out to serve a PDF (like `arxiv.org/pdf/…`), is downloaded through the same network guard as videos, at most `UNSAID_MAX_DOWNLOAD_MB` and 10 minutes, and only kept when the file starts with a PDF header. The same PDF under two links is processed once.

Safety: PDFs are read in a separate process with a time limit and, on Linux, a memory limit, so a broken or hostile PDF fails its own job and the worker carries on. The PDF engine (PDFium through pypdfium2) runs no JavaScript, and forms and attachments are never touched. Password-protected PDFs are refused with a message. Text is capped at 100,000 characters per page and 2 million per PDF. Note that the text layer can contain text that is not visible on the page (white on white, or the hidden layer of a scanned PDF); unsaid keeps it, so check a PDF from an unknown source before you hand its text to a language model.

| Variable | Default | Meaning |
|---|---|---|
| `UNSAID_PDF_MAX_PAGES` | `500` | pages read per PDF; the rest is skipped and counted in `meta.pages_skipped` |
| `UNSAID_PDF_TIMEOUT` | `900` | seconds one PDF may take, OCR included |
| `UNSAID_PDF_MEMORY_MB` | `4096` | memory limit of the PDF reader process on Linux, `0` for none |

## Output (schema `unsaid/1`)

| Field | Content |
|---|---|
| `kind` | `video`, `image` or `slides` |
| `language` | detected by Whisper, `null` without speech |
| `transcript` | everything that is said |
| `segments[]` | `start`, `end`, `text` |
| `screen_texts[]` | `text`, `start`/`end` (video, seconds), `image` (slides), `y` (0 top, 1 bottom), `confidence`, `kind` (`text`, `handle`, `hashtag`, `link`), `spoken`, `match` (0–100), `busy` |
| `only_on_screen[]` | screen texts that are not spoken, without @handles and duplicates. With `meta.transcript_error` the speech is unknown, so these are simply the texts on screen |
| `timeline[]` | `t`, `source` (`speech`/`screen`), `text`, sorted by time, burned-in subtitles removed |
| `meta` | run time, model, `frames_read`, `transcript_error` if speech recognition failed, `url`, `description`, `channel` (who posted it) |

Next to `NAME.json` and `NAME.md` the worker writes `NAME.jpg`, a small preview for the library (a frame at about 1 s, or the first image of a set).

`busy` marks lines from text-heavy frames (screen recordings, screenshots). They, and anything shown for less than 2 s, are left out of `only_on_screen`, unless the video has no speech at all.

## How it works

- **RapidOCR instead of Tesseract.** Text in short videos is usually white with an outline over a moving picture. Tesseract is built for black text on scanned paper, and RapidOCR (PP-OCR models through ONNX) is built for text in photos. It runs on the CPU and reads accents and umlauts.
- **OCR only when something changes.** Frames are sampled once per second but only read when part of the picture changes noticeably. On slides and screen recordings this skips most of the work. The same line across several frames becomes one overlay with a start and end, and when a busy background causes a misreading, the most confident reading wins.
- **Matching instead of two piles of text.** Each screen line is compared with what is said in the same time window. Without that, every burned-in subtitle would show up twice.
- **Whisper without invented sentences.** On music without speech, Whisper tends to produce things like "Thanks for watching". A voice-activity filter skips the music, and known phantom sentences are removed.

## Limits

- Handwriting and heavily distorted effect fonts are read poorly.
- Captions that wrap over several lines are joined when the lower line reads as the rest of the sentence (lower case, or after a word like "for" or "und"). Stacked list items stay separate. Captions that appear word by word are not joined.
- On the CPU, `large-v3-turbo` takes roughly 1.5× the length of the clip (an 11 s clip took 16 s on 4 cores, model loading included). `--model small` is several times faster and less accurate for non-English speech.
- Download only content you are allowed to download, and respect the terms of the sites you use.

## Development

```bash
uv sync --extra web
uv run pytest
```

The web UI aims at WCAG 2.2 AA: a skip link, landmarks and one `h1` per page, names for every control, targets of at least 24 px, no sideways scrolling at 320 px, reduced motion and Windows high contrast respected. CI checks every page in all four looks with [axe-core](https://github.com/dequelabs/axe-core), plus keyboard, reflow and target size (`tests/a11y`):

```bash
uv run python tests/a11y/seed.py /tmp/a11y
UNSAID_HOME=/tmp/a11y UNSAID_OUTPUT=/tmp/a11y/results uv run unsaid-web --port 8099 &
cd tests/a11y && npm ci && npx playwright install chromium && node check.mjs http://127.0.0.1:8099
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for details.

## License

[MIT](LICENSE). The OCR and speech models are downloaded from their own projects and come under their own licenses ([RapidOCR](https://github.com/RapidAI/RapidOCR), [faster-whisper](https://github.com/SYSTRAN/faster-whisper), [Whisper](https://github.com/openai/whisper)).
