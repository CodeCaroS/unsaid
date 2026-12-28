# syntax=docker/dockerfile:1
# unsaid: web UI (unsaid-web) and worker (unsaid-queue run --watch) from one image.

# ---------------------------------------------------------------- build: dependencies into /app/.venv
FROM python:3.15-slim-bookworm AS build

RUN pip install --no-cache-dir "uv>=0.11,<0.12"
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# Dependencies first, so a code change does not reinstall everything
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project --extra web

COPY README.md LICENSE ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable --extra web

# Sites like TikTok change often. --build-arg YTDLP_UPDATE=1 pulls the newest yt-dlp at build time.
ARG YTDLP_UPDATE=0
RUN if [ "$YTDLP_UPDATE" = "1" ]; then uv pip install --python /app/.venv/bin/python -U yt-dlp; fi

# ---------------------------------------------------------------- runtime: no build tools, no root
FROM python:3.15-slim-bookworm

LABEL org.opencontainers.image.title="unsaid" \
      org.opencontainers.image.description="Pull the text out of videos and images: OCR, transcript, and what is only shown on screen" \
      org.opencontainers.image.source="https://github.com/CodeCaroS/unsaid" \
      org.opencontainers.image.licenses="MIT"

# ffmpeg lets yt-dlp merge separate audio and video streams
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 10001 --shell /usr/sbin/nologin unsaid \
 && mkdir -p /data /cache /results \
 && chown unsaid:unsaid /data /cache /results

COPY --from=build /app/.venv /app/.venv

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UNSAID_HOME=/data \
    UNSAID_OUTPUT=/results \
    UNSAID_CACHE=/cache/unsaid \
    HF_HOME=/cache/huggingface \
    XDG_CACHE_HOME=/cache/xdg \
    HF_HUB_DISABLE_TELEMETRY=1

USER unsaid
WORKDIR /data
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD ["python", "-c", "import urllib.request as u; u.urlopen(u.Request('http://127.0.0.1:8080/health', headers={'Host': 'localhost'}))"]
CMD ["unsaid-web", "--host", "0.0.0.0", "--port", "8080"]
