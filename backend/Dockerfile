# syntax=docker/dockerfile:1.7
# Targets: api, worker (adds ffmpeg), test (adds dev dependencies and tests).

FROM python:3.12.16-slim-trixie AS python-base
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# --- dependencies (resolved strictly from uv.lock) ---
FROM python-base AS deps
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /src
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM deps AS deps-dev
RUN uv sync --frozen --no-install-project

# --- common runtime: non-root, no build tools ---
FROM python-base AS runtime
# OS security fixes released after the base image (pentest F5: e.g. libzstd).
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --from=deps /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /app
COPY alembic.ini ./
COPY migrations ./migrations
COPY scripts ./scripts
COPY app ./app
USER app

FROM runtime AS api
EXPOSE 8000
# Trust X-Forwarded-* only from nginx (fixed address on the internal network, SEC-11).
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", \
     "--proxy-headers", "--forwarded-allow-ips", "172.28.0.10"]

FROM runtime AS worker
USER root
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/* \
    && install -d -o app -g app /work
# /work is the scratch volume; a fresh named volume inherits this ownership.
USER app
CMD ["python", "-m", "app.worker"]

# Tests need ffmpeg too (worker handlers run against real files).
FROM worker AS test
# /app is not writable for the app user: keep tool caches in /tmp.
ENV RUFF_CACHE_DIR=/tmp/.ruff_cache \
    MYPY_CACHE_DIR=/tmp/.mypy_cache \
    PYTEST_ADDOPTS="-p no:cacheprovider"
COPY --from=deps-dev /opt/venv /opt/venv
COPY pyproject.toml ./
COPY tests ./tests
CMD ["pytest"]
