# NekoBooru for a server: the app, the built web app and FFmpeg. How to run it: docs/hosting.md
#
#   docker build -t nekobooru .
#
# The digest is python:3.12-slim-trixie of 2026-12-19, for amd64 and arm64. A newer one is on
# https://hub.docker.com/_/python; the packages of the system are brought up to date below.
FROM python:3.12-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

# procps has "ps", which the app finds its FFmpegs with when it stops.
RUN apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends ffmpeg procps \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
COPY backend/requirements*.txt backend/requirements.lock ./
# "newest" takes the newest versions in place of those in requirements.lock.
ARG PACKAGES=locked
# yt-dlp runs YouTube's own JavaScript to get at a video: Deno does that, without access to files
# or the network, and yt-dlp takes it by itself.
RUN [ "$PACKAGES" = newest ] || export PIP_CONSTRAINT=requirements.lock; \
    pip install --no-cache-dir --only-binary=:all: -r requirements.txt "yt-dlp[default,deno]"

COPY backend/ ./
COPY frontend/dist/ /app/frontend/dist/
COPY packaging/container/ /app/packaging/container/
RUN python -m compileall -q app run_prod.py \
    && useradd --uid 1000 --user-group --no-create-home --home-dir /data nekobooru \
    && install -d -o 1000 -g 1000 /data

# Everything that changes is under /data, on one disk: finished files are moved from the cache
# into the library, which only works within a disk.
ENV NEKO_HOST=0.0.0.0 \
    NEKO_PORT=8772 \
    NEKO_MANAGED=true \
    NEKO_DATA_DIR=/data \
    NEKO_CACHE_DIR=/data/cache \
    NEKO_CONFIG_DIR=/data/config \
    NEKO_LOGS_DIR=/data/logs \
    NEKO_MODELS_DIR=/data/models \
    NEKO_RUNTIMES_DIR=/data/runtimes \
    XDG_CACHE_HOME=/data/cache

USER 1000:1000
VOLUME ["/data"]
EXPOSE 8772
STOPSIGNAL SIGTERM
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD ["python", "/app/packaging/container/healthcheck.py"]
ENTRYPOINT ["sh", "/app/packaging/container/start.sh"]
CMD ["python", "run_prod.py"]
