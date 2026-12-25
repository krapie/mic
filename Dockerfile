# mic serve on a plain CPU server (no GPU needed): speech to text over HTTP for a web app.
#   docker build -t mic-serve .
#   docker run -p 127.0.0.1:8765:8765 -e MIC_SERVE_TOKEN=... -v mic-cache:/home/mic/.cache mic-serve
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# ffmpeg decodes audio files for `mic transcribe` (timing a model on this machine); `mic serve` takes raw PCM.
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
RUN useradd --create-home mic
WORKDIR /app
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev

USER mic
ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/home/mic/.cache/huggingface \
    MIC_STATE_DIR=/home/mic/.cache/mic
# Model files and the pause tuning live here: mount a volume so a restart does not download again.
VOLUME /home/mic/.cache
EXPOSE 8765
# A token is required when listening on a network address. Choose the model with MIC_FASTER_MODEL below
# or a mounted config.toml (see docs/serve.md).
CMD ["mic", "serve", "--host", "0.0.0.0", "--port", "8765"]
