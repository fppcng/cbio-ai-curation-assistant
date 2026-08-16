"""Download PMC study artifacts into the canonical curation workspace."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping

from cbio_curation_assistant.integrations.pmc import (
    PMCRequestError,
    ResolvedStudyIdentifier,
    SupplementCandidate,
    SupplementDownloadResult,
    SupplementOutcome,
    discover_article_pdf_url,
    download_file,
    download_pmc_supplements,
    extract_supported_files,
    fetch_pmc_article_html,
    fetch_pmc_xml,
    format_pmc_error,
    lookup_oa_package_url,
    normalize_pmcid,
    resolve_study_identifier_to_pmcid,
)
from cbio_curation_assistant.supplements.formats import (
    SUPPORTED_SUPPLEMENT_EXTENSIONS,
)
from cbio_curation_assistant.workspace.configuration import resolve_assistant_home
from cbio_curation_assistant.workspace.layout import StudyWorkspace
from cbio_curation_assistant.workspace.lifecycle import initialize_workspace
from cbio_curation_assistant.workspace.manifest import workspace_manifest_paths


DOWNLOAD_RESULT_VERSION = 2


@dataclass(frozen=True, slots=True)
class DownloadedArtifact:
    """Snapshot of one expected downloaded artifact."""

    path: Path
    relative_path: str
    present: bool
    reused: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": str(self.path),
            "relative_path": self.relative_path,
            "present": self.present,
            "reused": self.reused,
        }


@dataclass(frozen=True, slots=True)
class DownloadWorkspacePaths:
    assistant_home: Path
    study_root: Path
    source_dir: Path
    study_manifest: Path
    download_manifest: Path

    def to_dict(self) -> dict[str, str]:
        return {
            "assistant_home": str(self.assistant_home),
            "study_root": str(self.study_root),
            "source_dir": str(self.source_dir),
            "study_manifest": str(self.study_manifest),
            "download_manifest": str(self.download_manifest),
        }


@dataclass(frozen=True, slots=True)
class SupplementaryOutcomeRecord:
    source_url: str
    expected_filename: str
    discovered_from: tuple[str, ...]
    status: str
    files: tuple[DownloadedArtifact, ...]
    attempts: int
    error_category: str | None = None
    error_detail: str | None = None

    @property
    def present(self) -> bool:
        return self.status in {"reused", "downloaded"} and bool(self.files)

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            "source_url": self.source_url,
            "expected_filename": self.expected_filename,
            "discovered_from": list(self.discovered_from),
            "status": self.status,
            "files": [file.to_dict() for file in self.files],
            "attempts": self.attempts,
            "error_category": self.error_category,
            "error_detail": self.error_detail,
        }

    def to_failure_summary(self) -> dict[str, Any]:
        return {
            "filename": self.expected_filename,
            "category": self.error_category,
            "attempts": self.attempts,
        }


@dataclass(frozen=True, slots=True)
class SupplementaryArtifacts:
    directory: Path
    relative_directory: str
    present: bool
    reused: bool
    files: tuple[DownloadedArtifact, ...]
    discovery_complete: bool
    outcomes: tuple[SupplementaryOutcomeRecord, ...]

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

    def to_dict(self) -> dict[str, Any]:
        failures = [
            outcome.to_failure_summary()
            for outcome in self.outcomes
            if not outcome.present
        ]
        return {
            "directory": str(self.directory),
            "relative_directory": self.relative_directory,
            "present": self.present,
            "reused": self.reused,
            "count": len(self.files),
            "files": [artifact.to_dict() for artifact in self.files],
            "expected_count": self.expected_count,
            "present_count": self.present_count,
            "missing_count": self.missing_count,
            "complete": self.complete,
            "discovery_complete": self.discovery_complete,
            "reused_count": sum(
                outcome.status == "reused" for outcome in self.outcomes
            ),
            "downloaded_count": sum(
                outcome.status == "downloaded" for outcome in self.outcomes
            ),
            "failures": failures,
        }

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            **self.to_dict(),
            "outcomes": [
                outcome.to_manifest_dict() for outcome in self.outcomes
            ],
        }


@dataclass(frozen=True, slots=True)
class ArtifactReuse:
    xml: bool
    supplementary: bool
    article_pdf: bool

    def to_dict(self) -> dict[str, bool]:
        return {
            "xml": self.xml,
            "supplementary": self.supplementary,
            "article_pdf": self.article_pdf,
        }


@dataclass(frozen=True, slots=True)
class StudyDownloadResult:
    """Workflow result and persisted download-manifest source."""

    schema_version: int
    study_id: str
    study_manifest: str
    download_manifest: str
    workspace: DownloadWorkspacePaths
    managed_paths: Mapping[str, str]
    resolved_identifier: ResolvedStudyIdentifier
    xml: DownloadedArtifact
    article_pdf: DownloadedArtifact
    supplementary: SupplementaryArtifacts
    reused: ArtifactReuse
    warnings: tuple[str, ...] = ()

    @property
    def status(self) -> Literal["success", "partial_success"]:
        return "partial_success" if self.warnings else "success"

    def _resolved_identifier_dict(self) -> dict[str, str | None]:
        return self.resolved_identifier.to_dict()

    def _base_dict(self, supplementary_details: dict[str, Any]) -> dict[str, Any]:
        return {
            "manifest_version": self.schema_version,
            "study_id": self.study_id,
            "study_manifest": self.study_manifest,
            "download_manifest": self.download_manifest,
            "workspace": self.workspace.to_dict(),
            "managed_paths": dict(self.managed_paths),
            "resolved_identifier": self._resolved_identifier_dict(),
            "artifacts": {
                "xml_path": self.xml.relative_path,
                "article_pdf_path": (
                    self.article_pdf.relative_path if self.article_pdf.present else None
                ),
                "supplementary_paths": [
                    artifact.relative_path for artifact in self.supplementary.files
                ],
                "xml_present": self.xml.present,
                "article_pdf_present": self.article_pdf.present,
                "supplementary_count": len(self.supplementary.files),
            },
            "artifact_details": {
                "xml": self.xml.to_dict(),
                "article_pdf": self.article_pdf.to_dict(),
                "supplementary": supplementary_details,
            },
            "reused": self.reused.to_dict(),
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize a compact agent-facing workflow result."""
        return self._base_dict(self.supplementary.to_dict())

    def to_manifest_dict(self) -> dict[str, Any]:
        """Serialize the stable persisted download-manifest schema."""
        return {
            "schema_version": self.schema_version,
            **self._base_dict(self.supplementary.to_manifest_dict()),
            "status": self.status,
            "success": self.status == "success",
            "warnings": list(self.warnings),
        }


def _resolve_study_workspace(
    study_id: str,
    *,
    assistant_home: str | Path | None = None,
) -> StudyWorkspace:
    resolved_assistant_home = resolve_assistant_home(assistant_home)
    return StudyWorkspace.from_study_id(
        study_id,
        assistant_home=resolved_assistant_home,
    )


def _resolve_download_identifier(
    identifier: str,
    identifier_type: str,
) -> ResolvedStudyIdentifier:
    return resolve_study_identifier_to_pmcid(
        identifier,
        identifier_type=identifier_type,
    )


def _article_pdf_name(pmcid: str) -> str:
    return f"{normalize_pmcid(pmcid)}.pdf"


def _is_supported_supplement(path: Path, pmcid: str) -> bool:
    return (
        path.is_file()
        and path.suffix.lower() in SUPPORTED_SUPPLEMENT_EXTENSIONS
        and path.name.lower() != _article_pdf_name(pmcid).lower()
    )


def _list_existing_supplements(directory: Path, pmcid: str) -> list[Path]:
    if not directory.exists():
        return []
    return sorted(
        path.resolve()
        for path in directory.rglob("*")
        if _is_supported_supplement(path, pmcid)
    )


def _find_article_pdf(directory: Path, pmcid: str) -> Path | None:
    if not directory.exists():
        return None

    expected = _article_pdf_name(pmcid).lower()
    for path in sorted(directory.rglob("*.pdf")):
        if path.is_file() and path.name.lower() == expected:
            return path.resolve()
    return None


def _ensure_xml(article_xml_path: Path, pmcid: str) -> tuple[Path, bool]:
    if article_xml_path.exists():
        return article_xml_path.resolve(), True

    xml_text = fetch_pmc_xml(pmcid)
    article_xml_path.write_text(xml_text, encoding="utf-8")
    return article_xml_path.resolve(), False


def _ensure_supplementary_files(
    pmcid: str,
    supplementary_dir: Path,
    xml_text: str,
    known_paths: Mapping[str, Path],
    warnings: list[str],
) -> SupplementDownloadResult:
    try:
        result = download_pmc_supplements(
            identifier=pmcid,
            identifier_type="PMCID",
            output_dir=str(supplementary_dir),
            xml_text=xml_text,
            known_paths=known_paths,
        )
    except Exception as exc:
        existing = _list_existing_supplements(supplementary_dir, pmcid)
        warnings.append(f"Supplementary download failed: {exc}")
        return SupplementDownloadResult(
            pmcid=pmcid,
            discovery_complete=False,
            outcomes=tuple(
                SupplementOutcome(
                    candidate=SupplementCandidate(
                        source_url=f"local:{path.name}",
                        expected_filename=path.name,
                        discovered_from=("local",),
                    ),
                    status="reused",
                    paths=(str(path),),
                )
                for path in existing
            ),
            diagnostics=(str(exc),),
        )

    failures = [outcome for outcome in result.outcomes if not outcome.present]
    if failures:
        details = ", ".join(
            f"{outcome.candidate.expected_filename} "
            f"({outcome.error_category or outcome.status} after "
            f"{outcome.attempts} attempts)"
            for outcome in failures
        )
        warnings.append(
            "Supplementary incomplete: "
            f"{result.present_count}/{result.expected_count} present; "
            f"missing {details}."
        )
    if not result.discovery_complete:
        detail = f" First diagnostic: {result.diagnostics[0]}" if result.diagnostics else ""
        warnings.append(f"Supplementary discovery was incomplete.{detail}")
    return result


def _ensure_article_pdf(
    article_pdf_path: Path,
    supplementary_dir: Path,
    pmcid: str,
    warnings: list[str],
) -> tuple[Path | None, bool]:
    if article_pdf_path.exists():
        return article_pdf_path.resolve(), True

    supplemental_copy = _find_article_pdf(supplementary_dir, pmcid)
    if supplemental_copy is not None:
        shutil.copy2(supplemental_copy, article_pdf_path)
        return article_pdf_path.resolve(), False

    try:
        package_url = lookup_oa_package_url(pmcid)
    except PMCRequestError as exc:
        warnings.append(f"Article PDF lookup failed: {format_pmc_error(exc)}")
        return None, False

    if not package_url:
        try:
            article_html = fetch_pmc_article_html(pmcid)
            direct_pdf_url = discover_article_pdf_url(pmcid, article_html)
        except PMCRequestError as exc:
            warnings.append(f"Article PDF lookup failed: {format_pmc_error(exc)}")
            return None, False

        if not direct_pdf_url:
            warnings.append(
                "PMC OA package is not available. Article PDF was not downloaded."
            )
            return None, False

        try:
            prefix = f"{normalize_pmcid(pmcid).lower()}_pdf_"
            with tempfile.TemporaryDirectory(prefix=prefix) as tmp_dir_name:
                tmp_dir = Path(tmp_dir_name)
                downloaded_pdf = download_file(direct_pdf_url, tmp_dir, 0)
                shutil.copy2(downloaded_pdf, article_pdf_path)
                return article_pdf_path.resolve(), False
        except PMCRequestError as exc:
            warnings.append(f"Article PDF download failed: {format_pmc_error(exc)}")
            return None, False
        except Exception as exc:
            warnings.append(f"Article PDF download failed: {exc}")
            return None, False

    try:
        prefix = f"{normalize_pmcid(pmcid).lower()}_oa_"
        with tempfile.TemporaryDirectory(prefix=prefix) as tmp_dir_name:
            tmp_dir = Path(tmp_dir_name)
            package_path = download_file(package_url, tmp_dir, 0)
            extract_supported_files(package_path, tmp_dir)
            candidate = _find_article_pdf(tmp_dir, pmcid)
            if candidate is None:
                warnings.append("PMC OA package did not contain an article PDF.")
                return None, False
            shutil.copy2(candidate, article_pdf_path)
            return article_pdf_path.resolve(), False
    except PMCRequestError as exc:
        warnings.append(f"Article PDF download failed: {format_pmc_error(exc)}")
        return None, False
    except Exception as exc:
        warnings.append(f"Article PDF download failed: {exc}")
        return None, False


def _build_file_record(
    workspace: StudyWorkspace,
    path: Path,
    *,
    reused: bool,
) -> DownloadedArtifact:
    return DownloadedArtifact(
        path=path.resolve(),
        relative_path=workspace.relative_to_root(path),
        present=path.is_file(),
        reused=reused,
    )


def _load_known_supplement_paths(
    workspace: StudyWorkspace,
) -> dict[str, Path]:
    """Load v2 source mappings without trusting paths outside the workspace."""
    path = workspace.download_manifest_path
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        outcomes = payload["artifact_details"]["supplementary"]["outcomes"]
    except (OSError, ValueError, KeyError, TypeError):
        return {}

    known: dict[str, Path] = {}
    for outcome in outcomes:
        if not isinstance(outcome, dict):
            continue
        source_url = outcome.get("source_url")
        files = outcome.get("files")
        if not isinstance(source_url, str) or not isinstance(files, list) or not files:
            continue
        first = files[0]
        if not isinstance(first, dict):
            continue
        relative_path = first.get("relative_path")
        if not isinstance(relative_path, str):
            continue
        try:
            known[source_url] = workspace.resolve_relative_path(relative_path)
        except Exception:
            continue
    return known


def _build_supplementary_records(
    workspace: StudyWorkspace,
    result: SupplementDownloadResult,
) -> tuple[tuple[DownloadedArtifact, ...], tuple[SupplementaryOutcomeRecord, ...]]:
    files_by_path: dict[Path, DownloadedArtifact] = {}
    outcome_records: list[SupplementaryOutcomeRecord] = []

    for outcome in result.outcomes:
        file_records: list[DownloadedArtifact] = []
        for raw_path in outcome.paths:
            path = Path(raw_path).resolve()
            reused = outcome.status == "reused"
            record = files_by_path.get(path)
            if record is None:
                record = _build_file_record(workspace, path, reused=reused)
                files_by_path[path] = record
            file_records.append(record)
        outcome_records.append(
            SupplementaryOutcomeRecord(
                source_url=outcome.candidate.source_url,
                expected_filename=outcome.candidate.expected_filename,
                discovered_from=outcome.candidate.discovered_from,
                status=outcome.status,
                files=tuple(file_records),
                attempts=outcome.attempts,
                error_category=outcome.error_category,
                error_detail=outcome.error_detail,
            )
        )

    return tuple(files_by_path.values()), tuple(outcome_records)


def _build_result_payload(
    *,
    workspace: StudyWorkspace,
    resolved: ResolvedStudyIdentifier,
    warnings: list[str],
    xml_reused: bool,
    supplementary_result: SupplementDownloadResult,
    article_pdf_reused: bool,
) -> StudyDownloadResult:
    xml_record = _build_file_record(
        workspace,
        workspace.article_xml_path,
        reused=xml_reused,
    )
    article_pdf_record = _build_file_record(
        workspace,
        workspace.article_pdf_path,
        reused=article_pdf_reused,
    )
    supplementary_files, supplementary_outcomes = _build_supplementary_records(
        workspace,
        supplementary_result,
    )
    supplementary_reused = bool(supplementary_outcomes) and all(
        outcome.status == "reused" for outcome in supplementary_outcomes
    )

    return StudyDownloadResult(
        schema_version=DOWNLOAD_RESULT_VERSION,
        study_id=workspace.study_id,
        study_manifest=workspace.relative_to_root(workspace.manifest_path),
        download_manifest=workspace.relative_to_root(workspace.download_manifest_path),
        workspace=DownloadWorkspacePaths(
            assistant_home=workspace.assistant_home,
            study_root=workspace.root.resolve(),
            source_dir=workspace.source_dir.resolve(),
            study_manifest=workspace.manifest_path.resolve(),
            download_manifest=workspace.download_manifest_path.resolve(),
        ),
        managed_paths=workspace_manifest_paths(workspace),
        resolved_identifier=resolved,
        xml=xml_record,
        article_pdf=article_pdf_record,
        supplementary=SupplementaryArtifacts(
            directory=workspace.supplementary_dir.resolve(),
            relative_directory=workspace.relative_to_root(workspace.supplementary_dir),
            present=workspace.supplementary_dir.is_dir(),
            reused=supplementary_reused,
            files=supplementary_files,
            discovery_complete=supplementary_result.discovery_complete,
            outcomes=supplementary_outcomes,
        ),
        reused=ArtifactReuse(
            xml=xml_reused,
            supplementary=supplementary_reused,
            article_pdf=article_pdf_reused,
        ),
        warnings=tuple(warnings),
    )


def persist_study_download_result(
    path: Path,
    result: StudyDownloadResult,
) -> Path:
    """Persist the stable download-manifest representation."""
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        json.dumps(result.to_manifest_dict(), indent=2, ensure_ascii=False)
        + os.linesep
    )
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.",
        suffix=".part",
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    return path.resolve()


def run_study_download(
    *,
    identifier: str,
    identifier_type: str,
    assistant_home: str | Path | None = None,
) -> StudyDownloadResult:
    """Download or reuse all available source artifacts for one PMC study."""
    resolved = _resolve_download_identifier(identifier, identifier_type)
    workspace = _resolve_study_workspace(
        resolved.pmcid,
        assistant_home=assistant_home,
    )
    initialize_workspace(workspace)

    warnings: list[str] = []
    _, xml_reused = _ensure_xml(workspace.article_xml_path, resolved.pmcid)
    xml_text = workspace.article_xml_path.read_text(encoding="utf-8")
    known_paths = _load_known_supplement_paths(workspace)
    supplementary_result = _ensure_supplementary_files(
        pmcid=resolved.pmcid,
        supplementary_dir=workspace.supplementary_dir,
        xml_text=xml_text,
        known_paths=known_paths,
        warnings=warnings,
    )
    _, article_pdf_reused = _ensure_article_pdf(
        article_pdf_path=workspace.article_pdf_path,
        supplementary_dir=workspace.supplementary_dir,
        pmcid=resolved.pmcid,
        warnings=warnings,
    )

    result = _build_result_payload(
        workspace=workspace,
        resolved=resolved,
        warnings=warnings,
        xml_reused=xml_reused,
        supplementary_result=supplementary_result,
        article_pdf_reused=article_pdf_reused,
    )
    persist_study_download_result(workspace.download_manifest_path, result)
    return result


__all__ = [
    "ArtifactReuse",
    "DOWNLOAD_RESULT_VERSION",
    "DownloadedArtifact",
    "DownloadWorkspacePaths",
    "StudyDownloadResult",
    "SupplementaryArtifacts",
    "SupplementaryOutcomeRecord",
    "persist_study_download_result",
    "run_study_download",
]
