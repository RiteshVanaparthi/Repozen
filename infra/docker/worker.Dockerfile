FROM python:3.12-slim@sha256:df5f432ededef71dda688441d1e57f631b2427541ac6cce5cf65da41745d3f76

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    SEMGREP_SEND_METRICS=off

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl tar \
    && rm -rf /var/lib/apt/lists/*

# Install optional static-analysis & secret-scanning binaries cleanly.
ARG GITLEAKS_VERSION=8.30.1
RUN ARCH=$(dpkg --print-architecture) \
    && if [ "$ARCH" = "amd64" ]; then \
         GL_ARCH="x64"; GL_SHA256="551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb"; \
       elif [ "$ARCH" = "arm64" ]; then \
         GL_ARCH="arm64"; GL_SHA256="e4a487ee7ccd7d3a7f7ec08657610aa3606637dab924210b3aee62570fb4b080"; \
       else \
         echo "Unsupported Gitleaks architecture: $ARCH" >&2; exit 1; \
       fi \
    && curl -fsSL "https://github.com/gitleaks/gitleaks/releases/download/v${GITLEAKS_VERSION}/gitleaks_${GITLEAKS_VERSION}_linux_${GL_ARCH}.tar.gz" \
       -o /tmp/gitleaks.tar.gz \
    && echo "${GL_SHA256}  /tmp/gitleaks.tar.gz" | sha256sum --check --status \
    && tar -xzf /tmp/gitleaks.tar.gz -C /usr/local/bin gitleaks \
    && rm -f /tmp/gitleaks.tar.gz \
    && chmod 0755 /usr/local/bin/gitleaks

RUN groupadd --gid 10001 repozen \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin repozen

COPY backend/pyproject.toml /app/backend/pyproject.toml
COPY backend/requirements.lock /app/backend/requirements.lock
COPY backend/requirements-semgrep.lock /app/backend/requirements-semgrep.lock
COPY backend/repozen /app/backend/repozen
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/alembic /app/backend/alembic

WORKDIR /app/backend
RUN pip install --require-hashes -r requirements.lock \
    && pip install --no-deps . \
    && pip check \
    && python -m venv /opt/semgrep-venv \
    && /opt/semgrep-venv/bin/pip install --no-cache-dir --require-hashes -r requirements-semgrep.lock \
    && /opt/semgrep-venv/bin/pip check \
    && ln -sf /opt/semgrep-venv/bin/semgrep /usr/local/bin/semgrep \
    && chmod -R a+rX /opt/semgrep-venv

RUN mkdir -p /app/data/uploads /app/data/repos /app/data/tmp \
    && chown -R repozen:repozen /app

USER repozen

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, redis; redis.Redis.from_url(os.environ['REPOZEN_REDIS_URL']).ping()"

CMD ["repozen-worker"]
