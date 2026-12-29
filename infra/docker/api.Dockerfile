FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76 AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

RUN groupadd --gid 10001 repozen \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin repozen

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/requirements.lock /app/backend/requirements.lock
COPY backend/repozen /app/backend/repozen
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic

WORKDIR /app/backend
RUN pip install --require-hashes -r requirements.lock \
    && pip install --no-deps . \
    && pip check

RUN mkdir -p /app/data/uploads /app/data/repos /app/data/tmp \
    && chown -R repozen:repozen /app

USER repozen

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"

CMD ["uvicorn", "repozen.main:app", "--host", "0.0.0.0", "--port", "8000"]
