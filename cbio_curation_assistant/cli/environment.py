"""Environment resolution shared by CLI command adapters."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final
from urllib.parse import urlsplit

from cbio_curation_assistant.workspace.configuration import (
    ENV_VAR_NAME,
    resolve_assistant_home,
)


GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME: Final[str] = "GENOME_NEXUS_HTTP_URL"
GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME: Final[str] = (
    "GENOME_NEXUS_HTTP_TIMEOUT_SECONDS"
)
DEFAULT_GENOME_NEXUS_HTTP_TIMEOUT_SECONDS: Final[int] = 630


class CliEnvironmentError(RuntimeError):
    """Raised when required CLI process configuration is missing or invalid."""


def assistant_home() -> Path:
    """Resolve the configured assistant data root."""
    return resolve_assistant_home(os.environ.get(ENV_VAR_NAME))


def genome_nexus_http_url() -> str:
    """Return the configured, validated Genome Nexus HTTP base URL."""
    configured = os.environ.get(GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME, "").strip()
    if not configured:
        raise CliEnvironmentError(
            f"{GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME} is required."
        )

    try:
        parsed = urlsplit(configured)
        parsed.port
    except ValueError as exc:
        raise CliEnvironmentError(
            f"{GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME} must be a valid HTTP(S) URL."
        ) from exc

    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.netloc
        or parsed.query
        or parsed.fragment
    ):
        raise CliEnvironmentError(
            f"{GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME} must be a valid HTTP(S) base URL."
        )
    return configured.rstrip("/")


def genome_nexus_http_timeout_seconds() -> int:
    """Return the maximum duration of a Genome Nexus HTTP request."""
    configured = os.environ.get(
        GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME,
        str(DEFAULT_GENOME_NEXUS_HTTP_TIMEOUT_SECONDS),
    ).strip()
    try:
        timeout = int(configured)
    except ValueError as exc:
        raise CliEnvironmentError(
            f"{GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME} must be a positive "
            "integer."
        ) from exc
    if timeout <= 0:
        raise CliEnvironmentError(
            f"{GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME} must be a positive "
            "integer."
        )
    return timeout


__all__ = [
    "CliEnvironmentError",
    "DEFAULT_GENOME_NEXUS_HTTP_TIMEOUT_SECONDS",
    "GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME",
    "GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME",
    "assistant_home",
    "genome_nexus_http_timeout_seconds",
    "genome_nexus_http_url",
]
