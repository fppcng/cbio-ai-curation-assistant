"""Command adapter for the package-owned Genome Nexus workflow."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from cbio_curation_assistant.cli.environment import (
    genome_nexus_http_timeout_seconds,
    genome_nexus_http_url,
)
from cbio_curation_assistant.cli.result import (
    CommandResult,
    command_error,
    command_result,
)
from cbio_curation_assistant.workflows.mutation_annotation import (
    canonical_paths,
    create_attempt_directory,
    inspect_maf,
    promote_attempt_outputs,
    read_genome_nexus_version,
    resolve_workspace,
    validate_output_paths,
)

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cbio-curation genome-nexus",
        description="Annotate the canonical minimal MAF in a study workspace.",
    )
    parser.add_argument(
        "study_id",
        help="Canonical study workspace key used to resolve the curated workspace.",
    )
    parser.add_argument(
        "genome_build",
        choices=("GRCh37", "GRCh38"),
        help="Reference assembly. It must be explicitly known.",
    )
    return parser


def _relative_to_study(path: Path, workspace: Path) -> str:
    return path.relative_to(workspace.parent).as_posix()


def _http_error_message(response: Any, curl_stderr: str) -> str:
    if isinstance(response, dict) and "detail" in response:
        detail = response["detail"]
        if isinstance(detail, dict) and detail.get("message"):
            return str(detail["message"])
        return str(detail)
    if curl_stderr.strip():
        return curl_stderr.strip()
    return "Genome Nexus HTTP request failed."


def _attempt_result(attempt_dir: Path | None) -> dict[str, str | None] | None:
    if attempt_dir is None:
        return None
    paths = canonical_paths(attempt_dir)
    return {
        "attempt_directory": str(attempt_dir),
        "candidate_output_file": (
            str(paths["output"]) if paths["output"].is_file() else None
        ),
        "candidate_error_report": (
            str(paths["error_report"]) if paths["error_report"].is_file() else None
        ),
        "attempt_log_file": str(paths["log"]) if paths["log"].is_file() else None,
    }


def _write_http_log(
    path: Path,
    *,
    endpoint: str,
    curl_returncode: int,
    curl_stderr: str,
    response: Any,
) -> None:
    path.write_text(
        json.dumps(
            {
                "endpoint": endpoint,
                "curl_returncode": curl_returncode,
                "curl_stderr": curl_stderr,
                "response": response,
            },
            indent=2,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )


def _run_http_annotation(args: argparse.Namespace) -> CommandResult[object]:
    """Run annotation through the shared Genome Nexus HTTP sidecar."""
    attempt_dir: Path | None = None
    try:
        base_url = genome_nexus_http_url()
        http_timeout_seconds = genome_nexus_http_timeout_seconds()

        workspace = resolve_workspace(args.study_id).resolve()
        paths = canonical_paths(workspace)
        input_summary = inspect_maf(paths["input"], require_status=False)
        validate_output_paths(
            (paths["output"], paths["error_report"], paths["log"])
        )

        attempt_dir = create_attempt_directory(workspace)
        attempt_paths = canonical_paths(attempt_dir)
        shutil.copy2(paths["input"], attempt_paths["input"])

        endpoint = f"{base_url}/annotate"
        request_payload = {
            "study_id": args.study_id,
            "genome_build": args.genome_build,
            "input_file": _relative_to_study(attempt_paths["input"], workspace),
            "output_file": _relative_to_study(attempt_paths["output"], workspace),
        }
        completed = subprocess.run(
            [
                "curl",
                "--fail-with-body",
                "--silent",
                "--show-error",
                "--max-time",
                str(http_timeout_seconds),
                "--request",
                "POST",
                endpoint,
                "--header",
                "Content-Type: application/json",
                "--data-binary",
                json.dumps(request_payload),
            ],
            capture_output=True,
            text=True,
            check=False,
        )

        try:
            response: Any = json.loads(completed.stdout)
        except json.JSONDecodeError:
            response = {"body": completed.stdout}
        _write_http_log(
            attempt_paths["log"],
            endpoint=endpoint,
            curl_returncode=completed.returncode,
            curl_stderr=completed.stderr,
            response=response,
        )

        if completed.returncode != 0:
            return command_error(
                "genome-nexus",
                {
                    "type": "GenomeNexusHttpError",
                    "message": _http_error_message(response, completed.stderr),
                },
                result=_attempt_result(attempt_dir),
            )
        if not isinstance(response, dict) or response.get("status") != "success":
            return command_error(
                "genome-nexus",
                {
                    "type": "GenomeNexusHttpError",
                    "message": "Genome Nexus returned an invalid success response.",
                },
                result=_attempt_result(attempt_dir),
            )
        if not attempt_paths["output"].is_file():
            return command_error(
                "genome-nexus",
                {
                    "type": "GenomeNexusHttpError",
                    "message": (
                        "Genome Nexus succeeded, but its output is not visible in the "
                        "shared study volume."
                    ),
                },
                result=_attempt_result(attempt_dir),
            )
        if not attempt_paths["error_report"].is_file():
            attempt_paths["error_report"].write_text("", encoding="utf-8")

        output_summary = inspect_maf(attempt_paths["output"], require_status=True)
        count_mismatch = input_summary.records != output_summary.records
        warnings: list[str] = []
        if count_mismatch:
            warnings.append(
                "Genome Nexus output record count does not match the input record count."
            )
        if output_summary.failed_annotations:
            warnings.append(
                f"Genome Nexus reported {output_summary.failed_annotations} "
                "failed annotations."
            )

        result: dict[str, Any] = {
            "genome_build": args.genome_build,
            "workspace": str(workspace),
            "input_file": str(paths["input"]),
            "input_records": input_summary.records,
            "output_records": output_summary.records,
            "successful_annotations": output_summary.successful_annotations,
            "failed_annotations": output_summary.failed_annotations,
            "annotation_status_counts": output_summary.annotation_status_counts,
            "record_count_mismatch": count_mismatch,
            "genome_nexus_http_url": base_url,
            "genome_nexus_version": read_genome_nexus_version(
                attempt_paths["output"]
            ),
        }
        if count_mismatch or output_summary.failed_annotations:
            result.update(_attempt_result(attempt_dir) or {})
            result["canonical_output_file"] = (
                str(paths["output"]) if paths["output"].is_file() else None
            )
            result["canonical_outputs_preserved"] = any(
                path.exists()
                for path in (paths["output"], paths["error_report"], paths["log"])
            )
            return command_result(
                "genome-nexus",
                status="partial_success",
                result=result,
                warnings=warnings,
            )

        promote_attempt_outputs(attempt_paths, paths, attempt_dir)
        shutil.rmtree(attempt_dir)
        attempt_dir = None
        result.update(
            {
                "output_file": str(paths["output"]),
                "error_report": str(paths["error_report"]),
                "log_file": str(paths["log"]),
            }
        )
        return command_result("genome-nexus", status="success", result=result)
    except Exception as exc:
        return command_error(
            "genome-nexus",
            exc,
            result=_attempt_result(attempt_dir),
        )


def run(argv: Sequence[str]) -> CommandResult[object]:
    """Parse arguments and translate the workflow state into a command result."""
    args = _build_parser().parse_args(argv)
    return _run_http_annotation(args)


__all__ = ["run"]
