FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SEMGREP_SEND_METRICS=off

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl tar \
    && rm -rf /var/lib/apt/lists/*

# Install optional static-analysis & secret-scanning binaries cleanly.
ARG GITLEAKS_VERSION=8.21.2
RUN ARCH=$(dpkg --print-architecture) \
    && if [ "$ARCH" = "amd64" ]; then GL_ARCH="x64"; else GL_ARCH="arm64"; fi \
    && curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_${GL_ARCH}.tar.gz" \
       -o /tmp/gitleaks.tar.gz \
    && tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks \
    && rm -f /tmp/gitleaks.tar.gz \
    && chmod 0755 /usr/local/bin/gitleaks

RUN groupadd --gid 10001 repozen \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin repozen

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/repozen /app/backend/repozen
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic

WORKDIR /app/backend
RUN pip install --upgrade pip && pip install . semgrep

RUN mkdir -p /app/data/uploads /app/data/repos /app/data/tmp \
    && chown -R repozen:repozen /app

USER repozen

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, redis; redis.Redis.from_url(os.environ['REPOZEN_REDIS_URL']).ping()"

CMD ["repozen-worker"]
