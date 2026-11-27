# Ark-Agent: the agent, its web UI, and a Linux VM baked in at build time.
#   docker build -t ark-agent .                          (Debian VM)
#   docker build --build-arg ARK_DISTRO=alpine -t ark-agent .
#   docker run -p 5000:5000 -e ARK_PASSWORD=... -v ark-data:/data ark-agent
FROM python:3.13-slim

ARG ARK_DISTRO=debian
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    MALLOC_ARENA_MAX=2 \
    ARK_DATA_DIR=/data \
    ARK_VM_DIR=/opt/ark/vm \
    ARK_DISTRO=${ARK_DISTRO} \
    ARK_DOCS_DIR=/app/docs \
    ARK_PROFILE=low

# git/curl for the server side, util-linux (setpriv) to drop privileges, tar/xz for root filesystems,
# proot from the distro as the fallback on CPUs where no static build exists (arm64).
RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates git curl tar xz-utils util-linux proot \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --create-home --uid 1000 --shell /bin/bash ark \
 && mkdir -p /data /opt/ark && chown -R ark:ark /data /opt/ark

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY pyproject.toml README.md LICENSE ./
COPY ark ./ark
COPY docs ./docs
COPY *.md ./
COPY deploy/entrypoint.sh /usr/local/bin/ark-entrypoint
RUN pip install --no-deps . && chmod +x /usr/local/bin/ark-entrypoint

# Bake the VM into the image so a fresh deploy has its Linux system and base tools at once. This can fail on a build
# machine that forbids ptrace; that is not fatal: the first start sets the VM up in the background instead.
USER ark
RUN ark vm install "${ARK_DISTRO}" || echo "[ark] VM could not be baked in; it will be installed on first start"
USER root

ENV PORT=5000
EXPOSE 5000
HEALTHCHECK --interval=60s --timeout=5s --start-period=40s CMD curl -fsS "http://127.0.0.1:${PORT}/healthz" || exit 1
ENTRYPOINT ["ark-entrypoint"]
CMD ["ark", "serve"]
