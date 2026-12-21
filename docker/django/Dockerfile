# https://hub.docker.com/_/python
FROM python:3.9

RUN apt-get update && apt-get --yes install \
	curl \
	gettext \
	gettext-base \
	postgresql-client \
	libgdal-dev \
	ca-certificates \
	&&  apt-get clean && rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# odk_cli (https://github.com/BLSQ/odk-cli): builds and edits an instance's XML from its answers as ODK
# Collect would (`iaso.odk.instance_editor`, used by /api/v2/instances/). Its release binary (GitHub releases), checked
# against the checksum pinned here - same URL and checksum in docker/django/Dockerfile and docker/prod/Dockerfile.
# linux/amd64 only: elsewhere, /api/v2/instances/ refuses every instance (400 NOT_CHECKED).
ARG ODK_CLI_URL=https://github.com/BLSQ/odk-cli/releases/download/v1.0.8/odk_cli-linux-amd64
ARG ODK_CLI_SHA256=8977dbc6865384d000bd381f3ac596f11b45a2f7c3704834aed76b8f5bafed0c
RUN if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
        curl -fsSL -o /usr/local/bin/odk_cli "${ODK_CLI_URL}" \
        && echo "${ODK_CLI_SHA256}  /usr/local/bin/odk_cli" | sha256sum -c - \
        && chmod +x /usr/local/bin/odk_cli; \
    else \
        echo "odk_cli: no $(dpkg --print-architecture) binary, /api/v2/instances/ will refuse instances (NOT_CHECKED)"; \
    fi

WORKDIR /opt/app

# install python dependencies
COPY pyproject.toml uv.lock /opt/app/

# install pinned uv version
COPY --from=ghcr.io/astral-sh/uv:0.13.4 /uv /uvx /bin/

# make uv use the system python and install everything in the system, not in a .venv
ENV UV_PROJECT_ENVIRONMENT=/usr/local
ENV UV_PYTHON_PREFERENCE=only-system
RUN uv sync --python "$(which python3)" --locked

# preinstall the duckdb extensions, otherwise downloaded in every new container (~5 s, see the script)
COPY scripts/install_duckdb_extensions.py /opt/app/scripts/install_duckdb_extensions.py
RUN python scripts/install_duckdb_extensions.py

# Uncomment to debug snt-malaria budgeting
# ENV PYTHONPATH="/opt/snt-malaria-budgeting:${PYTHONPATH}"

# don't copy app we mount everything afterwards for hot reloading anyway
#COPY . /opt/app

ENTRYPOINT ["/opt/app/entrypoint.sh"]
