# Changelog

## 1.0.0 – 2026-12-19

First public release.

- Web UI (`unsaid-web`): add links, upload videos, images and photo carousels, follow the queue, read and download results.
- Docker setup with a web container and a worker container, hardened (non-root, read-only, no capabilities).
- Link checks: no localhost, private or metadata addresses, redirects checked, only sites with a yt-dlp extractor, size and length limits.
- Web protection: host check against DNS rebinding, cross-site request check, strict Content Security Policy, optional password.
- HEIC photos (iPhone) are supported through pillow-heif.
- `docker stop` puts the running job back into the queue instead of leaving it marked as running.
- Linting and formatting with ruff, issue and pull-request templates, 59 tests.
- Everything in English: commands (`--out`, `--model`, `--language`, `--force`), the queue states and the Markdown output.
