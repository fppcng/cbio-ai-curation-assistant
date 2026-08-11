ARG HERMES_VERSION=v2026.7.7.2

FROM nousresearch/hermes-agent:${HERMES_VERSION}

USER root

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        curl \
        libreoffice-writer-nogui \
    && rm -rf /var/lib/apt/lists/*

ENV CBIO_CURATION_ASSISTANT_HOME=/opt \
    UV_NO_CACHE=1 \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/opt/.venv/bin:${PATH}"

WORKDIR /opt

# Install locked Python dependencies before copying the source for better caching.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --python /usr/bin/python3

COPY cbioportal_core_validator/pyproject.toml \
    cbioportal_core_validator/uv.lock \
    cbioportal_core_validator/
RUN uv sync \
    --project /opt/cbioportal_core_validator \
    --frozen \
    --python /opt/.venv/bin/python

COPY cbio_curation_assistant/ cbio_curation_assistant/
COPY cbioportal_core_validator/scripts/ cbioportal_core_validator/scripts/
RUN uv sync --frozen --python /usr/bin/python3

# Hermes syncs bundled skills from this directory into $HERMES_HOME on startup.
COPY hermes_skills/ /opt/cbio_skills/

# Seed Hermes with the project default configuration.
# On first startup, Hermes copies this template to /opt/data/config.yaml
# if no user config exists yet. The copy in /opt/data is then persisted
# in the Docker volume and can be modified by the user via Hermes CLI for further personalization.
COPY config.yaml /opt/hermes/cli-config.yaml.example

# Bootstrap runtime Hermes configuration after Hermes has seeded config.yaml.
# Workaround for gateway not expanding ${HERMES_LLM_MODEL}.
COPY bootstrap-hermes-config.sh \
     /etc/cont-init.d/01b-cbio-config-bootstrap

RUN chmod +x /etc/cont-init.d/01b-cbio-config-bootstrap

RUN /opt/.venv/bin/cbio-curation --help >/dev/null \
    && libreoffice --version

ENV UV_OFFLINE=1

WORKDIR /opt/studies
