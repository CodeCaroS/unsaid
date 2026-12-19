# unsaid als Container: Weboberfläche (unsaid-web) und Worker (unsaid-queue run --watch) aus demselben Image.
FROM python:3.12-slim-bookworm

# ffmpeg für yt-dlp (Ton und Bild zusammenführen), libgomp1 für CTranslate2/ONNX, libglib für OpenCV
RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg libgomp1 libglib2.0-0 ca-certificates \
 && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir "uv>=0.11,<0.12"

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app
# Erst nur die Abhängigkeiten, damit Code-Änderungen nicht alles neu installieren
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project --extra web

COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --extra web

# TikTok ändert seine Seiten oft. Mit --build-arg YTDLP_AKTUELL=1 holt der Build das neueste yt-dlp.
ARG YTDLP_AKTUELL=0
RUN if [ "$YTDLP_AKTUELL" = "1" ]; then uv pip install --python /app/.venv/bin/python -U yt-dlp; fi

RUN useradd --create-home --uid 1000 unsaid \
 && mkdir -p /data /cache /ergebnisse \
 && chown -R unsaid:unsaid /data /cache /ergebnisse

ENV PATH=/app/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 \
    UNSAID_HOME=/data \
    UNSAID_AUS=/ergebnisse \
    UNSAID_CACHE=/cache/unsaid \
    HF_HOME=/cache/huggingface

USER unsaid
EXPOSE 8080
CMD ["unsaid-web", "--host", "0.0.0.0", "--port", "8080"]
