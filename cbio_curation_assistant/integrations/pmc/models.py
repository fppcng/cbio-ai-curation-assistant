"""Shared models and errors for the PubMed Central integration."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal


@dataclass
class DownloadedSupplement:
    path: str
    filename: str
    source_url: str


@dataclass(frozen=True, slots=True)
class SupplementCandidate:
    """One logical supplementary artifact declared by PMC."""

    source_url: str
    expected_filename: str
    discovered_from: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_url": self.source_url,
            "expected_filename": self.expected_filename,
            "discovered_from": list(self.discovered_from),
        }


SupplementStatus = Literal["reused", "downloaded", "failed", "unsupported"]


@dataclass(frozen=True, slots=True)
class SupplementOutcome:
    """Final result for one discovered supplementary artifact."""

    candidate: SupplementCandidate
    status: SupplementStatus
    paths: tuple[str, ...] = ()
    attempts: int = 0
    error_category: str | None = None
    error_detail: str | None = None

    @property
    def present(self) -> bool:
        return self.status in {"reused", "downloaded"} and bool(self.paths)

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.candidate.to_dict(),
            "status": self.status,
            "paths": list(self.paths),
            "attempts": self.attempts,
            "error_category": self.error_category,
            "error_detail": self.error_detail,
        }


@dataclass(frozen=True, slots=True)
class SupplementDownloadResult:
    """Lossless result of supplement discovery, reuse, and download."""

    pmcid: str
    discovery_complete: bool
    outcomes: tuple[SupplementOutcome, ...]
    diagnostics: tuple[str, ...] = ()

    @property
    def expected_count(self) -> int:
        return len(self.outcomes)

    @property
    def present_count(self) -> int:
        return sum(outcome.present for outcome in self.outcomes)

    @property
    def missing_count(self) -> int:
        return self.expected_count - self.present_count

    @property
    def complete(self) -> bool:
        return self.discovery_complete and self.missing_count == 0

    @property
    def paths(self) -> tuple[str, ...]:
        seen: set[str] = set()
        paths: list[str] = []
        for outcome in self.outcomes:
            for path in outcome.paths:
                if path in seen:
                    continue
                seen.add(path)
                paths.append(path)
        return tuple(paths)


@dataclass(frozen=True)
class ResolvedStudyIdentifier:
    input_identifier: str
    identifier_type: Literal["PMID", "PMCID"]
    normalized_identifier: str
    pmcid: str

    @property
    def pmid(self) -> str | None:
        return (
            self.normalized_identifier
            if self.identifier_type == "PMID"
            else None
        )

    def to_dict(self) -> dict[str, str | None]:
        return {
            "input_identifier": self.input_identifier,
            "identifier_type": self.identifier_type,
            "normalized_identifier": self.normalized_identifier,
            "pmid": self.pmid,
            "pmcid": self.pmcid,
        }


@dataclass(frozen=True)
class PMCErrorClassification:
    category: str
    retryable: bool
    status_code: int | None = None


class PMCRequestError(RuntimeError):
    def __init__(
        self,
        operation: str,
        classification: PMCErrorClassification,
        detail: str,
    ) -> None:
        self.operation = operation
        self.category = classification.category
        self.retryable = classification.retryable
        self.status_code = classification.status_code
        self.detail = detail
        super().__init__(f"{operation} failed [{self.category}]: {detail}")


def format_pmc_error(error: PMCRequestError) -> str:
    """Render a stable human-readable detail for agent-facing errors."""
    if error.status_code is not None:
        return f"{error.category} (HTTP {error.status_code}): {error.detail}"
    return f"{error.category}: {error.detail}"


__all__ = [
    "DownloadedSupplement",
    "format_pmc_error",
    "PMCErrorClassification",
    "PMCRequestError",
    "ResolvedStudyIdentifier",
    "SupplementCandidate",
    "SupplementDownloadResult",
    "SupplementOutcome",
    "SupplementStatus",
]
