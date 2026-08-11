from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel


app = FastAPI()

STUDIES_ROOT = Path(os.environ.get("STUDIES_ROOT", "/opt/studies")).resolve()


def _positive_timeout_from_environment() -> int:
    configured = os.environ.get("GENOME_NEXUS_TIMEOUT_SECONDS", "600")
    try:
        timeout = int(configured)
    except ValueError as exc:
        raise RuntimeError(
            "GENOME_NEXUS_TIMEOUT_SECONDS must be a positive integer."
        ) from exc
    if timeout <= 0:
        raise RuntimeError(
            "GENOME_NEXUS_TIMEOUT_SECONDS must be a positive integer."
        )
    return timeout


ANNOTATION_TIMEOUT_SECONDS = _positive_timeout_from_environment()
GRCH38_BASE_URL = "https://grch38.genomenexus.org"
ERROR_REPORT_FILENAME = "annotations_errors.txt"
STUDY_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class AnnotationRequest(BaseModel):
    study_id: str
    genome_build: Literal["GRCh37", "GRCh38"]
    input_file: str
    output_file: str


@app.get("/health")
def health():
    return {"status": "ok"}


def _normalize_study_id(study_id: str) -> str:
    normalized = study_id.strip().lower()
    if (
        not normalized
        or normalized in {".", ".."}
        or STUDY_ID_PATTERN.fullmatch(normalized) is None
    ):
        raise HTTPException(status_code=400, detail="Invalid study_id.")
    return normalized


def _resolve_inside(base: Path, relative_path: str, *, field_name: str) -> Path:
    requested = Path(relative_path)
    if not relative_path.strip() or requested.is_absolute():
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} must be a non-empty relative path.",
        )

    base_resolved = base.resolve()
    candidate = (base_resolved / requested).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"{field_name} escapes the study directory.",
        ) from exc
    return candidate


def _subprocess_environment(genome_build: str) -> dict[str, str]:
    environment = os.environ.copy()
    if genome_build == "GRCh38":
        environment["GENOMENEXUS_BASE"] = GRCH38_BASE_URL
    elif genome_build == "GRCh37":
        environment.pop("GENOMENEXUS_BASE", None)
    else:
        # Pydantic normally rejects this before the endpoint is called. Keep the
        # runtime guard for direct calls and future callers.
        raise HTTPException(status_code=400, detail="Unsupported genome_build.")
    return environment


def _subprocess_text(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return value


@app.post("/annotate")
def annotate(request: AnnotationRequest):
    study_id = _normalize_study_id(request.study_id)
    study_dir = (STUDIES_ROOT / study_id).resolve()
    try:
        study_dir.relative_to(STUDIES_ROOT)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid study directory.") from exc

    if not study_dir.is_dir():
        raise HTTPException(
            status_code=404,
            detail=f"Study directory not found: {study_id}",
        )

    input_path = _resolve_inside(
        study_dir,
        request.input_file,
        field_name="input_file",
    )
    output_path = _resolve_inside(
        study_dir,
        request.output_file,
        field_name="output_file",
    )
    error_report_path = output_path.with_name(ERROR_REPORT_FILENAME)

    if not input_path.is_file():
        raise HTTPException(
            status_code=404,
            detail=f"Input file not found: {request.input_file}",
        )
    if not output_path.parent.is_dir():
        raise HTTPException(
            status_code=400,
            detail=f"Output directory not found: {output_path.parent}",
        )
    if output_path.exists() and not output_path.is_file():
        raise HTTPException(
            status_code=400,
            detail=f"Output path is not a file: {request.output_file}",
        )
    if len({input_path, output_path, error_report_path}) != 3:
        raise HTTPException(
            status_code=400,
            detail="Input, output, and error report paths must be different.",
        )

    command = [
        "java",
        "-jar",
        "annotationPipeline.jar",
        "annotate",
        "--filename",
        str(input_path),
        "--output-filename",
        str(output_path),
        "--error-report-location",
        str(error_report_path),
        "--isoform-override",
        "mskcc",
        "--output-format",
        "extended",
        "--add-original-genomic-location",
        "--note-column",
    ]

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=ANNOTATION_TIMEOUT_SECONDS,
            env=_subprocess_environment(request.genome_build),
        )
    except subprocess.TimeoutExpired as exc:
        raise HTTPException(
            status_code=504,
            detail={
                "message": (
                    "Genome Nexus annotation timed out after "
                    f"{ANNOTATION_TIMEOUT_SECONDS} seconds."
                ),
                "timeout_seconds": ANNOTATION_TIMEOUT_SECONDS,
                "stdout": _subprocess_text(exc.stdout),
                "stderr": _subprocess_text(exc.stderr),
            },
        ) from exc

    if result.returncode != 0:
        raise HTTPException(
            status_code=500,
            detail={
                "returncode": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
            },
        )

    if not output_path.is_file():
        raise HTTPException(
            status_code=500,
            detail="Genome Nexus completed without creating the output file.",
        )
    if not error_report_path.exists():
        error_report_path.touch()

    return {
        "status": "success",
        "study_id": study_id,
        "genome_build": request.genome_build,
        "output_file": str(output_path),
        "error_report_file": str(error_report_path),
        "stdout": result.stdout,
        "stderr": result.stderr,
    }
