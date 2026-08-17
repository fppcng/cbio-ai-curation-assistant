"""Compact agent worklists and decision application for clinical mappings."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from typing import Any

from cbio_curation_assistant.cbioportal.clinical_mapping.models import (
    ClinicalMappingDecision,
    ClinicalMappingReport,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.parsing import (
    require_nonempty_string,
)


WORKLIST_SCHEMA_VERSION = 1
DECISIONS_SCHEMA_VERSION = 1
WORKLIST_ATTRIBUTE_FIELDS = (
    "display_name",
    "description",
    "datatype",
    "attribute_type",
    "priority",
)
WORKLIST_SOURCE_FIELDS = ("file", "sheet", "column")
WORKLIST_CANDIDATE_FIELDS = ("column_header", "score")


def build_clinical_mapping_worklist(
    report: ClinicalMappingReport,
) -> dict[str, Any]:
    """Return a compact, deduplicated review projection of a mapping report."""
    attributes: dict[str, list[str]] = {}
    mappings: list[dict[str, Any]] = []

    for mapping in report.mappings:
        candidate_references: list[list[str | float | None]] = []
        for candidate in mapping.candidates:
            metadata = [
                str(getattr(candidate, field))
                for field in WORKLIST_ATTRIBUTE_FIELDS
            ]
            existing_metadata = attributes.get(candidate.column_header)
            if existing_metadata is not None and existing_metadata != metadata:
                raise ValueError(
                    "Clinical dictionary candidate metadata is inconsistent for "
                    f"header {candidate.column_header!r}."
                )
            attributes[candidate.column_header] = metadata
            candidate_references.append(
                [candidate.column_header, candidate.score]
            )

        mappings.append(
            {
                "id": mapping.id,
                "source": [
                    mapping.source.file,
                    mapping.source.sheet,
                    mapping.source.column,
                ],
                "query": mapping.search_query,
                "candidates": candidate_references,
            }
        )

    return {
        "schema_version": WORKLIST_SCHEMA_VERSION,
        "study_id": report.study_id,
        "attribute_fields": list(WORKLIST_ATTRIBUTE_FIELDS),
        "attributes": attributes,
        "source_fields": list(WORKLIST_SOURCE_FIELDS),
        "candidate_fields": list(WORKLIST_CANDIDATE_FIELDS),
        "mappings": mappings,
    }


def apply_clinical_mapping_decisions(
    report: ClinicalMappingReport,
    payload: Mapping[str, Any],
) -> tuple[ClinicalMappingReport, int]:
    """Apply a compact decisions sidecar to a canonical mapping report."""
    if payload.get("schema_version") != DECISIONS_SCHEMA_VERSION:
        raise ValueError(
            "Unsupported clinical dictionary decisions schema_version: "
            f"{payload.get('schema_version')!r}"
        )
    raw_decisions = payload.get("decisions")
    if not isinstance(raw_decisions, list) or not raw_decisions:
        raise ValueError(
            "Clinical dictionary decisions input requires a non-empty decisions list."
        )
    if not all(isinstance(item, dict) for item in raw_decisions):
        raise ValueError("Every clinical dictionary decision must be an object.")

    decisions: dict[str, ClinicalMappingDecision] = {}
    for index, item in enumerate(raw_decisions, start=1):
        mapping_id = require_nonempty_string(
            item.get("id"),
            field="id",
            context=f"Decision {index}",
        )
        if mapping_id in decisions:
            raise ValueError(
                f"Clinical dictionary decision ids must be unique: {mapping_id!r}."
            )
        raw_decision = item.get("decision")
        if not isinstance(raw_decision, dict):
            raise ValueError(
                f"Decision {mapping_id!r}: decision must be an object."
            )
        decision = ClinicalMappingDecision.from_dict(
            raw_decision,
            context=f"Decision {mapping_id!r}",
        )
        decisions[mapping_id] = decision

    mappings_by_id = {mapping.id: mapping for mapping in report.mappings}
    unknown_ids = sorted(set(decisions) - set(mappings_by_id))
    if unknown_ids:
        raise ValueError(
            "Clinical dictionary decisions reference unknown mapping ids: "
            + ", ".join(repr(mapping_id) for mapping_id in unknown_ids)
            + "."
        )

    updated_mappings = []
    for mapping in report.mappings:
        decision = decisions.get(mapping.id)
        if decision is None:
            updated_mappings.append(mapping)
            continue
        if decision.status == "standard":
            selected_header = decision.selected_column_header
            if selected_header is None:
                raise ValueError(
                    f"Decision {mapping.id!r}: standard decision requires "
                    "selected_column_header."
                )
            candidate_headers = {
                candidate.column_header for candidate in mapping.candidates
            }
            if selected_header not in candidate_headers:
                raise ValueError(
                    f"Decision {mapping.id!r}: selected attribute "
                    f"{selected_header!r} was not among the recorded candidates."
                )
        updated_mappings.append(replace(mapping, decision=decision))

    return replace(report, mappings=tuple(updated_mappings)), len(decisions)


def clinical_mapping_decision_summary(
    report: ClinicalMappingReport,
) -> dict[str, Any]:
    """Return compact decision counts for an updated mapping report."""
    decision_counts = {"standard": 0, "custom": 0, "excluded": 0}
    undecided_count = 0
    for mapping in report.mappings:
        if mapping.decision is None:
            undecided_count += 1
        else:
            decision_counts[mapping.decision.status] += 1
    return {
        "mapping_count": len(report.mappings),
        "decision_counts": decision_counts,
        "undecided_count": undecided_count,
    }


__all__ = [
    "DECISIONS_SCHEMA_VERSION",
    "WORKLIST_SCHEMA_VERSION",
    "apply_clinical_mapping_decisions",
    "build_clinical_mapping_worklist",
    "clinical_mapping_decision_summary",
]
