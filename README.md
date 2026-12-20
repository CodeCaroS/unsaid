<p align="center">
  <img src="docs/logo.svg" alt="unsaid" width="420">
</p>

<p align="center">
  <b>Pull the text out of short videos, and find what is shown but never said.</b><br>
  OCR + speech recognition + a comparison between the two. It runs on your own computer and nothing is uploaded anywhere.
</p>

<p align="center">
  <a href="https://github.com/CodeCaroS/unsaid/actions/workflows/ci.yml"><img src="https://github.com/CodeCaroS/unsaid/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11–3.13-111111" alt="Python 3.11–3.13">
  <img src="https://img.shields.io/badge/license-MIT-111111" alt="MIT license">
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/ui-home-dark.png">
    <img src="docs/screenshots/ui-home-light.png" alt="The unsaid web UI: add links on top, every finished video below as a card with what it only put on screen, highlighted" width="760">
  </picture>
</p>

---

Short videos often keep the actual content off the soundtrack. The tool list, the number, the link or the name is overlaid on screen and never read out. Transcript tools miss all of it.

unsaid reads both channels and compares them:

- **Spoken:** a Whisper transcript (`large-v3-turbo` by default).
- **On screen:** OCR on every frame that changes. Overlays are tracked over time with a start and end.
- **Only on screen:** every overlay that is not said within ±2 seconds. Burned-in subtitles drop out, and the list, the number and the link stay.

It works on videos, single images and photo carousels (a folder of images with optional sound). Paste links from TikTok, YouTube, Instagram and [the other sites yt-dlp supports](https://github.com/yt-dlp/yt-dlp/blob/master/supportedsites.md), or upload files.

<p align="center">
  <img src="docs/screenshots/ui-result.png" alt="A result: what is said, what is shown and what is only shown as lanes on one time axis, the parts that are only shown highlighted" width="620">
</p>

The web UI is one page. On top you add links or files and see what is still running, waiting or failed. Below, every finished video is a card: a preview picture, the channel, the caption and, first of all, what was only shown. The highlighter means one thing only: shown on screen and never said. Click a marked line to copy it, or *Copy all*. Filter the cards by channel, by one or more hashtags, by text, and hide what you have already marked as read; the filter is kept in the address, so a filtered view can be bookmarked.

A card opens the result page. It puts speech and screen text on lanes of one time axis, so the moments where the picture carries something the voice doesn't are easy to spot. Two switches at the top right set the look: *Light*, *Dark* or *System*, and one of five themes (plain, blue, contrast, csv, pencil). The browser remembers both. The UI is built with [joinery](https://github.com/CodeCaroS/joinery); a copy of its core ships in `src/unsaid/static/joinery/` and `scripts/vendor-joinery.sh <joinery checkout>` updates it.

<p align="center">
  <img src="docs/screenshots/ui-home-blue.png" alt="The start page in the blue theme" width="760">
</p>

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

### Configuration

Copy `.env.example` to `.env`, change what you need, and run `docker compose up -d` again.

| Variable | Default | Meaning |
|---|---|---|
| `UNSAID_MODEL` | `large-v3-turbo` | Whisper model. `small` is several times faster and less accurate. |
| `UNSAID_PORT` | `8080` | port on your computer |
| `UNSAID_MEMORY` | `6g` | memory limit of the worker |
| `UNSAID_PASSWORD` | empty | password for the web UI (any user name) |
| `UNSAID_ALLOWED_HOSTS` | empty | only download from these sites, e.g. `tiktok.com,youtube.com,youtu.be` |
| `UNSAID_MAX_DOWNLOAD_MB` | `500` | largest file that is downloaded |
| `UNSAID_MAX_DURATION` | `3600` | longest video in seconds |
| `UNSAID_ALLOW_GENERIC` | `0` | `1` also downloads direct media links from sites yt-dlp has no extractor for |
| `UNSAID_KEEP_MEDIA` | `0` | `1` keeps downloaded videos after processing. By default they are deleted once the result is written. |
| `UNSAID_ALLOW_PRIVATE` | `0` | `1` allows links into your own network, e.g. a NAS (only if you trust everyone who can add links) |
| `UNSAID_BIND` | `127.0.0.1` | network address the UI is published on, see below |
| `UNSAID_WEB_HOSTS` | `localhost,127.0.0.1,[::1]` | host names the UI answers to |

## Security

unsaid is built to run on a personal computer and to handle links it did not choose.

- **Only reachable from your computer.** The UI is published on `127.0.0.1` and answers only to `localhost`, which also blocks DNS-rebinding attacks from websites you visit.
- **No cross-site requests.** Every change needs a header that other websites cannot send without permission, and unsaid never grants that permission. A strict Content Security Policy, `X-Frame-Options: DENY` and `nosniff` are set on every response.
- **Links can't reach your network.** Before anything is downloaded, the host is resolved and refused if it points to localhost, a private range or a cloud metadata address. While a download runs, every connection is checked again at the moment it is opened, including the ones yt-dlp makes on its own (API calls, media links, redirects), so a host that changes its DNS answer cannot slip through. (Behind an HTTP proxy, set with `HTTPS_PROXY`, unsaid only sees the connection to the proxy; the proxy then has to refuse private addresses itself.) Only sites with a yt-dlp extractor are allowed. Playlists and channels are refused, and downloads are capped in size and length.
- **Uploads stay in their folder.** File names are cleaned, only image, video and audio types are accepted, and each file is limited to 1 GB. Results are always shown escaped.
- **Locked-down containers.** They run as an unprivileged user on a read-only file system with all Linux capabilities dropped, `no-new-privileges`, and limits on memory and processes. The web container can only read the results.
- **Pinned dependencies.** `uv.lock` pins every Python package and the image is built with `--locked`. Dependabot keeps the lock file and the base image up to date.

To use the UI from other devices on your network, set `UNSAID_PASSWORD` first, then `UNSAID_BIND=0.0.0.0` and add the computer's name or IP address to `UNSAID_WEB_HOSTS`. The password travels unencrypted, so for anything beyond your home network put a reverse proxy with HTTPS in front.

How to report a vulnerability is described in [SECURITY.md](SECURITY.md).

## Troubleshooting

| Problem | What helps |
|---|---|
| `port is already allocated` | Another program uses port 8080. Set `UNSAID_PORT=8090` in `.env` and open <http://localhost:8090>. |
| The page says "Unknown host" | You opened it under a different name than `localhost`. Use <http://localhost:8080> or add the name to `UNSAID_WEB_HOSTS`. |
| Links fail with an extractor or HTTP error | The site changed. Update yt-dlp: `docker compose build --build-arg YTDLP_UPDATE=1 && docker compose up -d`, then press *Retry failed*. |
| "Refused: … private or local address" | Intended: links into your own network are blocked. Set `UNSAID_ALLOW_PRIVATE=1` only if you trust everyone who can add links. |
| The worker restarts or stops mid-video | It ran out of memory. Give Docker more memory, or use `UNSAID_MODEL=small`. |
| Videos without speech show "No transcript" | Expected. Without an audio track only the screen text is read. |
| Results are missing in `./results` on Linux | The folder must belong to user 10001: `sudo chown 10001 results`. |

## Without Docker

Install [uv](https://docs.astral.sh/uv/), then in the repository:

```bash
uv sync --extra web           # add --extra mac on Apple Silicon for GPU transcription
uv run unsaid clip.mp4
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
- A failing link is tried up to three times and moves to the end of the queue so it does not block the others.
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

## Output (schema `unsaid/1`)

| Field | Content |
|---|---|
| `kind` | `video`, `image` or `slides` |
| `language` | detected by Whisper, `null` without speech |
| `transcript` | everything that is said |
| `segments[]` | `start`, `end`, `text` |
| `screen_texts[]` | `text`, `start`/`end` (video, seconds), `image` (slides), `y` (0 top, 1 bottom), `confidence`, `kind` (`text`, `handle`, `hashtag`, `link`), `spoken`, `match` (0–100), `busy` |
| `only_on_screen[]` | screen texts that are not spoken, without @handles and duplicates |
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
