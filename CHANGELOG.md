# Changelog

## Unreleased

- Fixed (#21): TikTok slide posts linked as `/video/` (as in link lists and the TikTok data archive) failed with "Unsupported file type: ….m4a" or "No video formats found". When yt-dlp finds only sound or no formats for a TikTok link, unsaid now reads the post as slides, also for posts without sound. Real videos keep the video path.
- Fixed (#7): audio waveforms and level meters read as letters (`Wwwrirn`, `WWWWW`) no longer show up as findings or on the timeline. A line is dropped only when every word in it looks like noise (runs of one letter, very few different letters, long lower-case words without a vowel) and it has no digits, so `9 dB`, `GR -7.7 dB` and `LIMITING` stay. The raw OCR lines stay in `screen_texts`.
- Favorites (#24, #25, #26): a new *Favorites* page, linked in the header next to *Queue and library*. Import the TikTok data archive (ZIP, `user_data_tiktok.json` or `Favorite Videos.txt`); the favorites go into their own tables (`favorites`, `favorite_imports`) in the queue's SQLite file, deduplicated by video id, with the date they were saved and a log of every import. Counts for saved, new in the last import, not queued yet and processed; search, filter by status, *Process selected* hands posts to the queue, export as TXT, CSV or JSON. A favorite shows whether it is waiting, processed (with channel and title from the library) or failed, also when it was processed earlier under another link. API: `GET /api/favorites`, `POST /api/favorites/import`, `POST /api/favorites/queue`, `GET /api/favorites/export.{txt,csv,json}`, `DELETE /api/favorites/{id}`.
- For contributors using Claude Code (#22): two subagents in `.claude/agents/`, a read-only `critic` that reviews a change before it is committed (security first, then failure cases, UI, tests and docs) and a read-only `explorer` that finds files.
- Built with joinery (#19): the web UI now uses [joinery](https://github.com/CodeCaroS/joinery), a design system with its documentation as data, instead of its own CSS. App bar with skip link, text field, file drop zone, buttons, queue rows with state tags and progress lines, filter bar with select, checkboxes, tag chips and removable active filters, cards, copy buttons, toast, status messages and the timeline lanes are joinery components; `app.css` only places them. joinery's core is vendored into `src/unsaid/static/joinery/` (`scripts/vendor-joinery.sh`, version in `VERSION`) and served under `/joinery/` (CSS and scripts only). The look switch offers *Light*, *Dark* or *System* and all five joinery themes (plain, blue, contrast, csv, pencil); the choice is stored under `unsaid-look`, so the old *Plain*/*Blue* choice is reset once. The result timeline has three lanes: *Said*, *Shown* and *Only shown*. The accessibility check runs on every theme in light and dark.
- One page (#17): the queue and the library are one start page. Add links or files on top, see what is running, waiting or failed, and below every finished video as a card with *Copy all*, *Mark as read* and *Remove*; a click on a marked line copies it. On wide screens links and files sit side by side. *Everything only shown* (`/found`, `/api/found`) is gone, its search and copy now live in the cards; `/library` and `/found` redirect to the start page and keep their filter. While searching, the matching lines come first on every card. Waiting links fold after 3. The queue is only redrawn when it changed, so an open *Remove?* stays; the keyboard focus, unfolded cards and an open *Remove?* survive redraws and newly finished videos. *Remove* stands apart from the other card actions; the count says "entries".
- Accessibility (#16): skip link, real header and main landmarks, one `h1` per page with card and video titles as `h2`, tag chips named "#css 3 cards" for screen readers, timeline blocks 24 px high with a note that the lists below carry the same content, queue progress announced only when it changes, reduced motion turns off all animation, Windows high contrast keeps the highlighter (Mark colours) and pressed switches. New CI job runs axe-core on every page in light/dark × plain/blue and checks keyboard, 320 px reflow and 24 px targets.
- All pages (#14): a switch for *Light*, *Dark* or *Auto* next to the *Plain*/*Blue* colours, the same on every page and remembered. "Copied" shows as a toast at the bottom edge, so it is seen after scrolling. The queue keeps the newest 5 finished videos and points to the Library. The result page has the same header as the other pages, the title before the timeline, and times next to *Only on screen*. Timeline blocks have an edge for 3:1 contrast. *Everything only shown*: labelled kind filter, video titles stay in view while scrolling. Fixed: finds that are links had lost their highlight in the queue and on *Everything only shown*.
- New *Library* (`/library`, #12): every finished video as a card in a grid, with preview picture, channel, hashtags and its findings first. Filter by channel, by several hashtags at once, by text, hide read ones; the filter stays in the address. The worker now saves the channel (`meta.channel`) and a preview `NAME.jpg`; older results get their channel from the link.
- Result page: a readable title (the caption) instead of the file name, *Open original*, hashtags link to the library filter, navigation and downloads apart. Fixed: silent screen recordings showed an empty timeline, because every text there is a "busy" line; finds are now always drawn, and a video with nothing to draw says so.
- Fixed: TikTok photo posts failed in Europe with "image 1 could not be downloaded", because the European image host `tiktokcdn-eu.com` was not allowed (#10).
- Made for big batches (#9): a progress bar with the time left, estimated from real processing times; waiting links fold to the next five; finished videos come before waiting ones; *Mark as read* moves a video into a folded "Read" group once its findings are taken over; *Copy all* per video; *Remove* asks once inline; common errors get a plain-language hint; the link box counts the links while you type.

## 1.1.0 – 2026-12-19

- New web UI. Yellow highlighter marks one thing only: text that is shown and never said.
  - The queue shows these lines for every finished video directly, not behind a link.
  - The result page draws speech and screen text as two lanes on one time axis.
  - *Everything only shown* (`/found`) collects them across all videos, filterable, with a copy button.
  - Drop files anywhere on the page. Plain black and white otherwise, in light and dark mode.
  - A second theme, *blue* (navy, powder blue and red), switched in the header and remembered in the browser.
  - Easier to use: numbered steps for links and files, Ctrl + Enter adds links, a clear state label on every job, a visible *Remove* button, a click on a marked line copies it, a legend on the result page, a short how-to while the queue is empty, larger text and targets, visible keyboard focus.
- New logo: the wordmark is now set in a sans-serif (Inter Bold) with the highlighted "un", and adapts to dark mode. The mark keeps the three caption lines and the highlighter.

- Captions that wrap over several lines become one line in `only_on_screen`, so a tool name split over two lines is no longer two fragments. Stacked list items stay separate.
- A caption or transcript can no longer add sections or highlighted items to the result page: block markers at line starts are escaped in the Markdown.
- Downloads are guarded at the connection level: every connection yt-dlp opens is checked, not only the first link.
- Duplicates are recognised before the download (TikTok: from the video id in the link; other sites: from yt-dlp's metadata).
- Downloaded videos are deleted once their result is written (`UNSAID_KEEP_MEDIA=1` keeps them).
- `index.jsonl` keeps one line per result; running the same files again replaces the line.
- Results from 1.0.0 in the cache are recomputed, since the version is part of the cache key.

## 1.0.0 – 2026-12-19

First public release.

- Web UI (`unsaid-web`): add links, upload videos, images and photo carousels, follow the queue, read and download results.
- Docker setup with a web container and a worker container, hardened (non-root, read-only, no capabilities).
- Link checks: no localhost, private or metadata addresses, redirects checked, only sites with a yt-dlp extractor, size and length limits.
- Web protection: host check against DNS rebinding, cross-site request check, strict Content Security Policy, optional password.
- HEIC photos (iPhone) are supported through pillow-heif.
- `docker stop` puts the running job back into the queue instead of leaving it marked as running.
- Linting and formatting with ruff, issue and pull-request templates, 61 tests.
- Everything in English: commands (`--out`, `--model`, `--language`, `--force`), the queue states and the Markdown output.
