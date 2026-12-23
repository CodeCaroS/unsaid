# Contributing

Thanks for helping. Bug reports, ideas and pull requests are welcome.

## Set up

```bash
git clone https://github.com/CodeCaroS/unsaid.git
cd unsaid
uv sync --extra web
uv run pytest
uv run ruff check src tests && uv run ruff format src tests
```

The tests need `ffmpeg` and the DejaVu fonts for the end-to-end video test. Without them that test is
skipped. No test downloads a Whisper model or touches the network.

## Guidelines

- Keep pull requests small and focused, and add a test for every behaviour change.
- Code is formatted and linted with ruff (configured in `pyproject.toml`); CI checks both.
- Everything should keep working offline once the models are downloaded. Results never leave the machine.
- Anything that fetches from the network goes through `unsaid.net` so the host checks apply.
- Videos and sound are opened with `video.MEDIA_OPTIONS` (`video.open_video()`), so FFmpeg reads only real media files.
- Anything the web UI shows that comes from a file, caption or link is escaped or set with `textContent`.
- Run `docker compose build` before you open a pull request that touches the Dockerfile or the dependencies.
- Update dependencies with `uv lock --upgrade-package <name>` and commit `uv.lock`.

## Reporting bugs

Please include the command or the link type, the version (`unsaid --version`, also shown in the footer of the web UI),
your operating system, and the relevant part of `docker compose logs worker`.
Report security problems privately, see [SECURITY.md](SECURITY.md).
