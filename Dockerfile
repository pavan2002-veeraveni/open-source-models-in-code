# syntax=docker/dockerfile:1.7

# -----------------------------------------------------------------------------
# Stage 1: Build React + TypeScript frontend (Vite)
# -----------------------------------------------------------------------------
FROM node:22-alpine AS frontend-builder

WORKDIR /build/frontend

COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund

COPY frontend/index.html frontend/tsconfig.json ./
COPY frontend/src ./src

# Default to same-origin /api/v1 when served by FastAPI inside this container
ARG VITE_API_BASE_URL=/api/v1
ENV VITE_API_BASE_URL=${VITE_API_BASE_URL}

RUN npm run build

# -----------------------------------------------------------------------------
# Stage 2: Install pinned Python backend dependencies into an isolated venv
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS python-builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:${PATH}"

COPY backend/requirements.txt ./
RUN pip install --no-compile -r requirements.txt

# -----------------------------------------------------------------------------
# Stage 3: Minimal non-root production runtime (FastAPI API + built React SPA)
# -----------------------------------------------------------------------------
FROM python:3.12-slim AS runtime

LABEL org.opencontainers.image.title="Open Source Models Assessment" \
      org.opencontainers.image.description="FastAPI + React full-stack app for local/hosted LLM evaluation, constrained JSON, tool shim, benchmarking, and fallback routing." \
      org.opencontainers.image.version="1.0.0"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:${PATH}" \
    HOST=0.0.0.0 \
    PORT=8000 \
    DATABASE_PATH=/app/data/assessment.db \
    STATIC_DIR=/app/static \
    LOCAL_BASE_URL=http://host.docker.internal:11434/v1 \
    LOCAL_API_KEY=ollama \
    LOCAL_MODEL=qwen2.5:7b-instruct \
    HOSTED_BASE_URL=https://api.openai.com/v1 \
    HOSTED_MODEL=gpt-4o-mini \
    REQUEST_TIMEOUT_SECONDS=30 \
    MAX_INPUT_CHARS=12000 \
    MAX_STEPS=4 \
    MAX_RETRIES=2

RUN groupadd --system --gid 10001 appgroup \
    && useradd --system --uid 10001 --gid appgroup --no-create-home appuser \
    && mkdir -p /app/data /app/static /app/migrations \
    && chown -R appuser:appgroup /app/data

WORKDIR /app

COPY --from=python-builder /opt/venv /opt/venv
COPY backend/app ./app
COPY backend/migrations ./migrations
COPY --from=frontend-builder /build/frontend/dist ./static

VOLUME ["/app/data"]
EXPOSE 8000

USER appuser

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; port = os.getenv('PORT', '8000'); urllib.request.urlopen(f'http://127.0.0.1:{port}/api/v1/health', timeout=3).read()"]

CMD ["sh", "-c", "exec uvicorn app.main:app --host ${HOST} --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
