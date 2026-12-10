# ── Stage 1: JS / Vite build ──────────────────────────────────────────────────
FROM node:22.23.4-bookworm-slim AS npmbuilder

# Set environment variables
ENV PROJECT_ROOT=/opt
ENV NODE_OPTIONS="--max-old-space-size=4096"

# Set working directory
WORKDIR /opt/app

# update certificates
RUN apt-get update && apt-get install --only-upgrade -y ca-certificates

# Copy package files
COPY ../../package.json package-lock.json ./
RUN npm install -g npm@11.19.0 && \
    rm -rf node_modules && \
    npm cache clean --force && \
    npm ci

# Copy project code
COPY ../../hat/ ./hat/
COPY ../../plugins/ ./plugins/

# Copy frontend build configuration files
COPY ../../tsconfig.json ./

# Build frontend assets (Vite)
RUN npm run build:prod

# MCP catalog UI (Vite). Served from iaso/mcp/frontend/dist at /mcp/app/.
COPY ../../iaso/mcp/frontend/package.json ../../iaso/mcp/frontend/package-lock.json ./iaso/mcp/frontend/
WORKDIR /opt/app/iaso/mcp/frontend
RUN npm ci
COPY ../../iaso/mcp/frontend/ ./
RUN npm run build
WORKDIR /opt/app

# ── Stage 2: Python dependency builder ────────────────────────────────────────
# Only the resulting /.venv is carried forward.
FROM python:3.9-bookworm AS pybuilder

# Set working directory
WORKDIR /opt/app

# Install system dependencies
RUN apt-get update && apt-get install --yes --no-install-recommends \
    libgdal-dev ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# Install python dependencies + gunicorn
COPY ../../pyproject.toml ./
COPY ../../uv.lock ./

# install pinned uv version
COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

# Use python from the system, not from uv
# https://docs.astral.sh/uv/reference/environment/#uv_python_preference
ENV UV_PYTHON_PREFERENCE=only-system
ENV UV_NO_DEV=1
RUN uv sync --python "$(which python3)" --group prod --locked

# Strip the venv: remove caches and debug symbols
RUN find ./.venv -type d -name "__pycache__" -exec rm -rf {} + && \
    find ./.venv -type f -name "*.pyc" -delete && \
    find ./.venv -type f -name "*.pyo" -delete && \
    find ./.venv -type f -name "*.dist-info" -type d -exec rm -rf {} + 2>/dev/null || true && \
    find ././.venv -type f -name "*.so" -exec strip --strip-debug {} + 2>/dev/null || true


# ── Stage 3: Production image ─────────────────────────────────────────────────
# Slim image with runtime-only libraries.
FROM python:3.9-slim-bookworm AS prod

# Create non-root user early so COPY --chown can use it (avoids chown layer duplication)
RUN groupadd --gid 1001 appuser && \
    useradd --uid 1001 --gid appuser --shell /bin/bash --create-home appuser

# Runtime-only dependencies:
#  - libgdal32: GDAL shared library on bookworm (runtime, no headers)
#  - libpq5: PostgreSQL client library (for psycopg2)
#  - postgresql-client: psql CLI (used in wait_for_dbs.sh)
#  - gettext-base: envsubst (used for config templating)
#  - gettext: compilemessages needs msgfmt at build, but also useful at runtime
#  - libmagic1: used by python-magic
RUN apt-get update && apt-get install --yes --no-install-recommends \
    libgdal32 \
    libpq5 \
    postgresql-client \
    gettext \
    gettext-base \
    curl \
    libmagic1 \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# odk_cli (https://github.com/BLSQ/odk-cli): builds and edits an instance's XML from its answers as ODK
# Collect would (`iaso.odk.instance_editor`, used by /api/v2/instances/). Its release binary (GitHub releases), checked
# against the checksum pinned here - same URL and checksum in docker/django/Dockerfile and docker/prod/Dockerfile.
# linux/amd64 only: elsewhere, /api/v2/instances/ refuses every instance (400 NOT_CHECKED).
ARG ODK_CLI_URL=https://github.com/BLSQ/odk-cli/releases/download/v1.0.7/odk_cli-linux-amd64
ARG ODK_CLI_SHA256=f463d3b04a1669dfff9a5fb5d1975c579d0224e26d2b27bc72766b426fc61ae2
RUN if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
        curl -fsSL -o /usr/local/bin/odk_cli "${ODK_CLI_URL}" \
        && echo "${ODK_CLI_SHA256}  /usr/local/bin/odk_cli" | sha256sum -c - \
        && chmod +x /usr/local/bin/odk_cli; \
    else \
        echo "odk_cli: no $(dpkg --print-architecture) binary, /api/v2/instances/ will refuse instances (NOT_CHECKED)"; \
    fi

WORKDIR /opt/app

# remove pip
RUN python -m pip uninstall --yes pip && rm -rf /usr/local/lib/python3.9/ensurepip

# Copy the virtualenv from builder
COPY --from=pybuilder --chown=appuser:appuser /opt/app/.venv .venv
ENV VIRTUAL_ENV=/opt/app/.venv
ENV PATH="$VIRTUAL_ENV/bin:$PATH"

# Copy built frontend assets
COPY --from=npmbuilder --chown=appuser:appuser /opt/app/hat/assets /opt/app/hat/assets

# Copy project code (all owned by appuser, no separate chown layer needed)
COPY --chown=appuser:appuser ../../hat ./hat
COPY --chown=appuser:appuser ../../iaso ./iaso
# Overlay the built MCP UI (local dist/ is dockerignored)
COPY --from=npmbuilder --chown=appuser:appuser /opt/app/iaso/mcp/frontend/dist /opt/app/iaso/mcp/frontend/dist
COPY --chown=appuser:appuser ../../setuper ./setuper
COPY --chown=appuser:appuser ../../beanstalk_worker ./beanstalk_worker
COPY --chown=appuser:appuser ../../dynamic_fields ./dynamic_fields
COPY --chown=appuser:appuser ../../django_sql_dashboard_export ./django_sql_dashboard_export
COPY --chown=appuser:appuser ../../plugins ./plugins
COPY --chown=appuser:appuser ../../scripts ./scripts
COPY --chown=appuser:appuser ../../README.md manage.py entrypoint.sh tsconfig.json pyproject.toml ./

# Create dir for uploaded files
RUN mkdir media && chown appuser:appuser media

# Collect static files, compile translations
RUN SECRET_KEY=NOT_SO_SECRET python manage.py collectstatic --noinput && \
    SECRET_KEY=NOT_SO_SECRET python manage.py compilemessages

# Update permissions on collected static files
RUN chown -R appuser:appuser ./static

# Switch to non-root user
USER appuser

# Preinstall the duckdb extensions in appuser's home, otherwise downloaded at the first export of every new container
RUN python scripts/install_duckdb_extensions.py

EXPOSE 8081

ENTRYPOINT ["/opt/app/entrypoint.sh"]
CMD ["start_gunicorn"]
