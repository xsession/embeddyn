# syntax=docker/dockerfile:1.7
# embeddyn Lab as a headless web server (the whole GUI and its API).
#
#   docker build -t embeddyn .
#   docker run -d -p 127.0.0.1:8710:8710 -v embeddyn-data:/data -v "$PWD/workspace":/workspace embeddyn
#   docker logs <container>   -> "embeddyn Lab on http://127.0.0.1:8710/?token=..."  (open that once)
#
# The token is generated on the first start and kept in /data/lab.token; set EMBEDDYN_LAB_TOKEN to choose one.
# Renode is mounted, not downloaded: put a portable Renode under /toolchains/renode (RENODE_BIN).
FROM python:3.12-slim-bookworm AS runtime

ARG VERSION=0.0.0
LABEL org.opencontainers.image.title="embeddyn Lab" \
      org.opencontainers.image.description="Mechatronic co-simulation and embedded emulation lab: headless web server" \
      org.opencontainers.image.source="https://github.com/xsession/embeddyn" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.licenses="Apache-2.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    EMBEDDYN_LOCAL_DATA_DIR=/data \
    EMBEDDYN_PARTS_DIR=/data/parts \
    EMBEDDYN_WORKSPACE=/workspace \
    EMBEDDYN_LAB_TOKEN_FILE=/data/lab.token \
    RENODE_BIN=/toolchains/renode/renode

RUN apt-get update && apt-get install -y --no-install-recommends \
      binutils \
      binutils-arm-none-eabi \
      ca-certificates \
      gdb-multiarch \
      git \
      libcapstone4 \
      openocd \
      tini \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY packaging/requirements-studio.txt /tmp/requirements-studio.txt
RUN pip install --upgrade pip && pip install -r /tmp/requirements-studio.txt
COPY . /app
RUN pip install --no-deps -e .

RUN useradd --create-home --uid 10001 embeddyn \
    && mkdir -p /data /workspace /toolchains \
    && chown -R embeddyn:embeddyn /data /workspace /toolchains
USER embeddyn
WORKDIR /workspace

VOLUME ["/data", "/workspace", "/toolchains"]
EXPOSE 8710
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8710/api/health', timeout=3)" || exit 1

ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "embeddyn", "lab", "--host", "0.0.0.0", "--port", "8710", "--allow-remote"]
