"""Shared file handling for the HTTP-only Genome Nexus workflow."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Final

from cbio_curation_assistant.cbioportal.mutations import MafInspection, inspect_maf
from cbio_curation_assistant.workspace.lifecycle import load_workspace


MINIMAL_MAF_FILENAME: Final[str] = "minimal_mutations.maf"
OUTPUT_MAF_FILENAME: Final[str] = "data_mutations.txt"
ERROR_REPORT_FILENAME: Final[str] = "annotations_errors.txt"
LOG_FILENAME: Final[str] = "genome_nexus.log"


class PipelineError(RuntimeError):
    """Expected annotation failure with a user-readable message."""


def canonical_paths(workspace: str | Path) -> dict[str, Path]:
    """Return the canonical mutation file layout inside a workspace directory."""
    workspace_path = Path(workspace)
    return {
        "input": workspace_path / MINIMAL_MAF_FILENAME,
        "output": workspace_path / OUTPUT_MAF_FILENAME,
        "error_report": workspace_path / ERROR_REPORT_FILENAME,
        "log": workspace_path / LOG_FILENAME,
    }


def resolve_workspace(
    study_id: str,
    *,
    assistant_home: str | Path | None = None,
) -> Path:
    """Resolve the canonical curated directory for an initialized study."""
    return load_workspace(study_id, assistant_home=assistant_home).curated_dir


def validate_output_paths(paths: Iterable[Path]) -> None:
    """Reject output paths that are directories rather than replaceable files."""
    existing = [path for path in paths if path.exists()]
    for path in existing:
        if path.is_dir():
            raise PipelineError(f"Expected a file but found a directory: {path}")


def create_attempt_directory(workspace: str | Path) -> Path:
    """Create a persistent directory for one isolated annotation attempt."""
    workspace_path = Path(workspace)
    attempts_root = workspace_path.parent / "validation" / "attempts"
    attempts_root.mkdir(parents=True, exist_ok=True)
    return Path(tempfile.mkdtemp(prefix="genome_nexus_", dir=attempts_root))


def promote_attempt_outputs(
    attempt_paths: dict[str, Path],
    canonical_output_paths: dict[str, Path],
    attempt_dir: Path,
) -> None:
    """Promote validated outputs, restoring previous files on any failure."""
    keys = ("output", "error_report", "log")
    backup_dir = attempt_dir / "previous_outputs"
    backup_dir.mkdir()
    backups: dict[str, Path] = {}
    promoted: list[str] = []

    try:
        for key in keys:
            target = canonical_output_paths[key]
            if target.exists():
                backup = backup_dir / target.name
                os.replace(target, backup)
                backups[key] = backup

        for key in keys:
            source = attempt_paths[key]
            target = canonical_output_paths[key]
            os.replace(source, target)
            promoted.append(key)
    except Exception:
        for key in reversed(promoted):
            target = canonical_output_paths[key]
            source = attempt_paths[key]
            if target.exists():
                os.replace(target, source)
        for key, backup in backups.items():
            if backup.exists():
                os.replace(backup, canonical_output_paths[key])
        if backup_dir.exists() and not any(backup_dir.iterdir()):
            backup_dir.rmdir()
        raise

    shutil.rmtree(backup_dir)


def read_genome_nexus_version(output_path: str | Path) -> str | None:
    """Read the remote Genome Nexus version recorded in an annotated MAF."""
    try:
        with Path(output_path).open("r", encoding="utf-8-sig") as output:
            for line in output:
                if not line.startswith("#"):
                    break
                key, separator, value = line[1:].partition(":")
                if separator and key.strip() == "genome_nexus_version":
                    normalized = value.strip()
                    return normalized or None
    except OSError as exc:
        raise PipelineError(
            f"Could not inspect Genome Nexus output metadata: {output_path}. {exc}"
        ) from exc
    return None


__all__ = [
    "ERROR_REPORT_FILENAME",
    "LOG_FILENAME",
    "MINIMAL_MAF_FILENAME",
    "MafInspection",
    "OUTPUT_MAF_FILENAME",
    "PipelineError",
    "canonical_paths",
    "create_attempt_directory",
    "inspect_maf",
    "promote_attempt_outputs",
    "read_genome_nexus_version",
    "resolve_workspace",
    "validate_output_paths",
]
