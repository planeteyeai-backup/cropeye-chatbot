# syntax=docker/dockerfile:1.4
# Multi-stage build: smaller image, faster rebuilds when only app/ code changes.

# ── Stage 1: Python dependencies ───────────────────────────────────────────
FROM python:3.11-slim AS deps

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# ffmpeg for voice STT conversion (voice_service.py)
RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-docker.txt requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r requirements.txt

# ── Stage 2: Build FAISS index (field officer guide) ─────────────────────────
FROM deps AS vectors

WORKDIR /build
COPY app/field_officer/data/guide.txt app/field_officer/data/guide.txt
COPY app/field_officer/rag_pipeline.py app/field_officer/rag_pipeline.py

# Cache HuggingFace model download between builds (BuildKit required on Railway/local)
RUN --mount=type=cache,target=/root/.cache/huggingface \
    python app/field_officer/rag_pipeline.py

# ── Stage 3: Runtime ─────────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    WHISPER_MODEL=base \
    WHISPER_DEVICE=cpu \
    WHISPER_COMPUTE_TYPE=int8

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    ffmpeg \
    && rm -rf /var/lib/apt/lists/*

# Copy installed packages from deps stage (no build tools in final image)
COPY --from=deps /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=deps /usr/local/bin /usr/local/bin

# Application code only (not cropeye07 / HTML / .git)
COPY app ./app

# Prebuilt vector DB from vectors stage
COPY --from=vectors /build/app/field_officer/guide_vector_db ./app/field_officer/guide_vector_db

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
