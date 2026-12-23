# Build from the repository root:
#   docker build -f docker/Dockerfile -t voicee .                       CPU
#   docker build -f docker/Dockerfile -t voicee --build-arg VARIANT=cuda .   NVIDIA

FROM node:22-slim AS web
WORKDIR /web
RUN npm install --global pnpm@11.28.5
COPY web/package.json web/pnpm-lock.yaml web/pnpm-workspace.yaml* ./
RUN pnpm install --frozen-lockfile
COPY web/ ./
RUN pnpm run build

FROM python:3.12-slim AS build
ARG VARIANT=cpu
COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# Some packages have no ready-made build for every platform.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake
WORKDIR /app
# The large, rarely changing layer comes first.
COPY engines/kokoro/pyproject.toml engines/kokoro/uv.lock engines/kokoro/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project engines/kokoro --locked --extra ${VARIANT}
COPY server/ server/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project server --locked --no-dev

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY --from=build /app/engines/kokoro/.venv engines/kokoro/.venv
COPY --from=build /app/server server
COPY engines/ engines/
COPY --from=web /web/dist web/dist

RUN useradd --create-home --uid 1000 voicee && mkdir /data && chown voicee /data
USER voicee
ENV VOICEE_HOST=0.0.0.0 VOICEE_DATA_DIR=/data
VOLUME /data
EXPOSE 8880
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s CMD \
    ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8880/health/live', timeout=4)"]
CMD ["server/.venv/bin/python", "-m", "voicee"]
