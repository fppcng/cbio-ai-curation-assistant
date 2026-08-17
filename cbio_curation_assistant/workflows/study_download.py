"""Download a fresh PMC study snapshot into the canonical workspace."""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from cbio_curation_assistant.integrations.pmc import (
    PMCRequestError,
    ResolvedStudyIdentifier,
    SupplementDownloadResult,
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
from cbio_curation_assistant.workspace.layout import StudyWorkspace
from cbio_curation_assistant.workspace.lifecycle import initialize_workspace


DOWNLOAD_RESULT_VERSION = 4


@dataclass(frozen=True, slots=True)
class StudyDownloadResult:
    """Fresh download result used by the CLI and persisted manifest."""

    study_id: str
    workspace: StudyWorkspace
    resolved_identifier: ResolvedStudyIdentifier
    supplementary: SupplementDownloadResult
    warnings: tuple[str, ...] = ()

    @property
    def status(self) -> Literal["success", "partial_success"]:
        return "partial_success" if self.warnings else "success"

    def _artifact(self, path: Path) -> dict[str, Any]:
        return {
            "path": str(path.resolve()),
            "relative_path": self.workspace.relative_to_root(path),
            "present": path.is_file(),
        }

    def to_dict(self) -> dict[str, Any]:
        supplementary_paths = tuple(
            dict.fromkeys(Path(path).resolve() for path in self.supplementary.paths)
        )
        return {
            "manifest_version": DOWNLOAD_RESULT_VERSION,
            "study_id": self.study_id,
            "resolved_identifier": self.resolved_identifier.to_dict(),
            "workspace": {
                "assistant_home": str(self.workspace.assistant_home),
                "study_root": str(self.workspace.root.resolve()),
                "source_dir": str(self.workspace.source_dir.resolve()),
                "study_manifest": str(self.workspace.manifest_path.resolve()),
                "download_manifest": str(
                    self.workspace.download_manifest_path.resolve()
                ),
            },
            "artifacts": {
                "xml": self._artifact(self.workspace.article_xml_path),
                "article_pdf": self._artifact(self.workspace.article_pdf_path),
                "supplementary": {
                    "directory": str(self.workspace.supplementary_dir.resolve()),
                    "files": [
                        self._artifact(path) for path in supplementary_paths
                    ],
                    "expected_count": self.supplementary.expected_count,
                    "present_count": self.supplementary.present_count,
                    "missing_count": self.supplementary.missing_count,
                    "discovery_complete": self.supplementary.discovery_complete,
                    "complete": self.supplementary.complete,
                    "outcomes": [
                        outcome.to_dict() for outcome in self.supplementary.outcomes
                    ],
                },
            },
        }

    def to_manifest_dict(self) -> dict[str, Any]:
        return {
            **self.to_dict(),
            "status": self.status,
            "warnings": list(self.warnings),
        }


def _article_pdf_name(pmcid: str) -> str:
    return f"{normalize_pmcid(pmcid)}.pdf"


def _find_article_pdf(directory: Path, pmcid: str) -> Path | None:
    if not directory.exists():
        return None
    expected = _article_pdf_name(pmcid).lower()
    return next(
        (
            path.resolve()
            for path in sorted(directory.rglob("*.pdf"))
            if path.is_file() and path.name.lower() == expected
        ),
        None,
    )


def _download_supplements(
    pmcid: str,
    output_dir: Path,
    xml_text: str,
    warnings: list[str],
) -> SupplementDownloadResult:
    try:
        result = download_pmc_supplements(
            identifier=pmcid,
            identifier_type="PMCID",
            output_dir=str(output_dir),
            xml_text=xml_text,
        )
    except Exception as exc:
        warnings.append(f"Supplementary download failed: {exc}")
        return SupplementDownloadResult(
            pmcid=pmcid,
            discovery_complete=False,
            outcomes=(),
            diagnostics=(str(exc),),
        )

    failures = [outcome for outcome in result.outcomes if not outcome.present]
    if failures:
        missing = ", ".join(
            f"{outcome.candidate.expected_filename} "
            f"({outcome.error_category or outcome.status} after "
            f"{outcome.attempts} attempts)"
            for outcome in failures
        )
        warnings.append(
            "Supplementary incomplete: "
            f"{result.present_count}/{result.expected_count} present; "
            f"missing {missing}."
        )
    if not result.discovery_complete:
        diagnostics = "; ".join(result.diagnostics)
        warnings.append(
            "Supplementary discovery was incomplete"
            + (f": {diagnostics}" if diagnostics else ".")
        )
    return result


def _download_article_pdf(
    destination: Path,
    supplementary_dir: Path,
    pmcid: str,
    warnings: list[str],
) -> Path | None:
    supplementary_pdf = _find_article_pdf(supplementary_dir, pmcid)
    if supplementary_pdf is not None:
        shutil.copy2(supplementary_pdf, destination)
        return destination.resolve()

    try:
        package_url = lookup_oa_package_url(pmcid)
    except PMCRequestError as exc:
        warnings.append(f"Article PDF lookup failed: {format_pmc_error(exc)}")
        return None

    if package_url:
        try:
            with tempfile.TemporaryDirectory() as temporary_name:
                temporary_dir = Path(temporary_name)
                package_path = download_file(package_url, temporary_dir, 0)
                extract_supported_files(package_path, temporary_dir)
                package_pdf = _find_article_pdf(temporary_dir, pmcid)
                if package_pdf is not None:
                    shutil.copy2(package_pdf, destination)
                    return destination.resolve()
                warnings.append("PMC OA package did not contain an article PDF.")
        except PMCRequestError as exc:
            warnings.append(
                f"Article PDF download failed: {format_pmc_error(exc)}"
            )
        except Exception as exc:
            warnings.append(f"Article PDF download failed: {exc}")
        return None

    try:
        article_html = fetch_pmc_article_html(pmcid)
        direct_pdf_url = discover_article_pdf_url(pmcid, article_html)
        if not direct_pdf_url:
            warnings.append(
                "PMC OA package and direct article PDF are not available."
            )
            return None
        with tempfile.TemporaryDirectory() as temporary_name:
            downloaded_pdf = download_file(
                direct_pdf_url,
                Path(temporary_name),
                0,
            )
            shutil.copy2(downloaded_pdf, destination)
            return destination.resolve()
    except PMCRequestError as exc:
        warnings.append(f"Article PDF lookup failed: {format_pmc_error(exc)}")
    except Exception as exc:
        warnings.append(f"Article PDF download failed: {exc}")
    return None


def _replace_source_workspace(workspace: StudyWorkspace, xml_text: str) -> None:
    """Remove the previous managed source snapshot and write the fresh XML."""
    if workspace.source_dir.exists():
        shutil.rmtree(workspace.source_dir)
    workspace.article_dir.mkdir(parents=True)
    workspace.supplementary_dir.mkdir(parents=True)
    workspace.article_xml_path.write_text(xml_text, encoding="utf-8")


def persist_study_download_result(
    path: Path,
    result: StudyDownloadResult,
) -> Path:
    path.write_text(
        json.dumps(result.to_manifest_dict(), indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path.resolve()


def run_study_download(
    *,
    identifier: str,
    identifier_type: str,
    assistant_home: str | Path | None = None,
) -> StudyDownloadResult:
    """Download a fresh snapshot, replacing all managed source artifacts."""
    resolved = resolve_study_identifier_to_pmcid(
        identifier,
        identifier_type=identifier_type,
    )
    workspace = StudyWorkspace.from_study_id(
        resolved.pmcid,
        assistant_home=assistant_home,
    )
    initialize_workspace(workspace)

    xml_text = fetch_pmc_xml(resolved.pmcid)
    _replace_source_workspace(workspace, xml_text)

    warnings: list[str] = []
    supplementary = _download_supplements(
        resolved.pmcid,
        workspace.supplementary_dir,
        xml_text,
        warnings,
    )
    _download_article_pdf(
        workspace.article_pdf_path,
        workspace.supplementary_dir,
        resolved.pmcid,
        warnings,
    )

    result = StudyDownloadResult(
        study_id=workspace.study_id,
        workspace=workspace,
        resolved_identifier=resolved,
        supplementary=supplementary,
        warnings=tuple(warnings),
    )
    persist_study_download_result(workspace.download_manifest_path, result)
    return result


__all__ = [
    "DOWNLOAD_RESULT_VERSION",
    "StudyDownloadResult",
    "persist_study_download_result",
    "run_study_download",
]
