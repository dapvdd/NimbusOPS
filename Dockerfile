# NimbusOps control-plane API — hardened production image.
# Multi-stage: dependencies are installed into a venv in the builder and
# copied into a slim runtime that runs as a non-root user with a read-only
# root filesystem (compose enforces it; only /data and /tmp are writable).
# No Docker socket is mounted or needed: the API never talks to Docker —
# host agents execute Docker operations on their own hosts.
FROM python:3.13-slim AS builder
ENV PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
WORKDIR /build
COPY backend/constraints.txt backend/requirements.txt ./backend/
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install -c backend/constraints.txt -r backend/requirements.txt

FROM python:3.13-slim AS runtime
ARG NIMBUSOPS_BUILD_SHA=""
ARG NIMBUSOPS_BUILD_BRANCH=""
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    NIMBUSOPS_DATABASE_URL=sqlite:////data/nimbusops.db \
    NIMBUSOPS_BUILD_SHA=${NIMBUSOPS_BUILD_SHA} \
    NIMBUSOPS_BUILD_BRANCH=${NIMBUSOPS_BUILD_BRANCH}
RUN groupadd --system --gid 10001 nimbusops \
 && useradd --system --uid 10001 --gid nimbusops --home-dir /nonexistent --shell /usr/sbin/nologin nimbusops \
 && mkdir -p /data && chown nimbusops:nimbusops /data
COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY backend/__init__.py ./backend/__init__.py
COPY backend/app ./backend/app
USER 10001:10001
EXPOSE 8000
VOLUME ["/data"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]
# Single worker by design: rate limiters and the claim reconciler are
# in-process state; scale-out needs shared state first (see docs).
CMD ["python", "-m", "uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
