"""Normalization and resolution of PubMed publication identifiers."""

from __future__ import annotations

import re
from collections.abc import Callable

from cbio_curation_assistant.integrations.pmc.models import (
    ResolvedStudyIdentifier,
)


def normalize_pmcid(value: str) -> str:
    """Return a PMCID in PMC123456 format."""
    raw = value.strip()
    if not raw:
        raise ValueError("PMCID is empty.")

    match = re.search(r"(?:PMC)?(\d+)", raw, flags=re.IGNORECASE)
    if not match:
        raise ValueError(f"Could not parse PMCID from '{value}'.")

    return f"PMC{match.group(1)}"


def pmcid_numeric(pmcid: str) -> str:
    return normalize_pmcid(pmcid).replace("PMC", "")


def resolve_study_identifier_to_pmcid(
    identifier: str,
    *,
    identifier_type: str,
    pmid_resolver: Callable[[str], str] | None = None,
) -> ResolvedStudyIdentifier:
    """Resolve a user-supplied PMID or PMCID to a normalized PMCID.

    The caller must state which of the two it is, because a bare number such
    as ``"123456"`` is a valid PMID and a valid PMCID alike. A PMCID is
    normalized locally; a PMID is resolved through ``pmid_resolver``, which
    defaults to the NCBI ID Converter API.
    """
    value = (identifier or "").strip()
    resolved_type = identifier_type.strip().upper()

    if resolved_type == "PMCID":
        normalized_identifier = normalize_pmcid(value)
        return ResolvedStudyIdentifier(
            input_identifier=value,
            identifier_type="PMCID",
            normalized_identifier=normalized_identifier,
            pmcid=normalized_identifier,
        )

    if resolved_type == "PMID":
        normalized_identifier = re.sub(r"\D", "", value)
        if not normalized_identifier:
            raise ValueError("PMID must contain digits.")
        if pmid_resolver is None:
            from cbio_curation_assistant.integrations.pmc.client import (
                pmid_to_pmcid,
            )

            pmid_resolver = pmid_to_pmcid
        return ResolvedStudyIdentifier(
            input_identifier=value,
            identifier_type="PMID",
            normalized_identifier=normalized_identifier,
            pmcid=pmid_resolver(normalized_identifier),
        )

    raise ValueError("Identifier type must be either 'pmid' or 'pmcid'.")


__all__ = [
    "normalize_pmcid",
    "pmcid_numeric",
    "resolve_study_identifier_to_pmcid",
]
