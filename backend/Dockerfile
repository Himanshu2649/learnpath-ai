# syntax=docker/dockerfile:1
#
# LearnPath AI backend image (FastAPI + Alembic). Build from the repo root:
#     docker build -t learnpath-backend ./backend
# or let docker compose build it (see ../docker-compose.yml).
#
# Two stages: "builder" installs dependencies with uv from uv.lock; "runtime" copies only the
# finished virtual environment and code into a fresh slim image (no uv, no build caches).

# ---------- stage 1: builder ----------
FROM python:3.12-slim AS builder

# uv as a single static binary, pinned to the version the lockfile was made with.
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# 1) Dependencies only. This layer is cached and rebuilt only when pyproject.toml or uv.lock
#    change, so editing application code doesn't reinstall everything.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# 2) The application code (.dockerignore keeps out .env, tests, databases, caches, .venv).
COPY alembic.ini ./
COPY alembic ./alembic
COPY app ./app
COPY scripts ./scripts

# ---------- stage 2: runtime ----------
FROM python:3.12-slim AS runtime

# A dedicated unprivileged user: if the app were ever compromised, the attacker isn't root.
RUN groupadd --system --gid 10001 app \
    && useradd --system --uid 10001 --gid app --home-dir /app --no-create-home app

WORKDIR /app
COPY --from=builder --chown=app:app /app /app

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    ENVIRONMENT=production

USER app
EXPOSE 8000

# Docker marks the container unhealthy if /api/health stops answering. Uses Python's standard
# library, so no curl is needed in the image.
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import sys, urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"]

# One worker on purpose: the rate limiter and background imports live in this process (see
# README "Known limitations"). Scale with more containers only after moving those to Redis.
# X-Forwarded-For is believed only from FORWARDED_ALLOW_IPS (uvicorn reads this variable). The
# default trusts nobody but this container, so a caller can't fake its IP to dodge the login
# limits. Behind a reverse proxy, set FORWARDED_ALLOW_IPS to that proxy's address.
ENV FORWARDED_ALLOW_IPS=127.0.0.1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
