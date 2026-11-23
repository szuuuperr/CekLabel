# =============================================================================
# CekLabel Dockerfile (multi-stage)
# =============================================================================
FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    FLASK_APP=wsgi:app

WORKDIR /app

# Dependensi sistem untuk OpenCV, PostgreSQL, dan healthcheck curl.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        libgl1 \
        libglib2.0-0 \
        libpq-dev \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY . .

RUN useradd --create-home --shell /bin/bash appuser \
    && mkdir -p /app/uploads /app/logs /app/instance \
    && chown -R appuser:appuser /app

USER appuser
EXPOSE 5000

# -----------------------------------------------------------------------------
FROM base AS development
ENV FLASK_ENV=development
CMD ["flask", "--app", "wsgi", "run", "--host", "0.0.0.0", "--port", "5000"]

# -----------------------------------------------------------------------------
FROM base AS production
ENV FLASK_ENV=production
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "4", "--timeout", "120", "wsgi:app"]
