"""Command adapter for Clinical Data Dictionary search and validation."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from cbio_curation_assistant.cbioportal.clinical_dictionary import (
    DEFAULT_LIMIT,
    DEFAULT_MINIMUM_SCORE,
    ClinicalDictionaryAttribute,
    load_clinical_dictionary,
    load_default_clinical_dictionary,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.clinical_files import (
    read_clinical_header,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.models import (
    ClinicalMappingReport,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.queries import (
    ClinicalMappingQuery,
    parse_clinical_mapping_queries,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.report_builder import (
    build_clinical_mapping_report,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.validation import (
    validate_clinical_mapping_report,
)
from cbio_curation_assistant.cbioportal.clinical_mapping.worklist import (
    apply_clinical_mapping_decisions,
    build_clinical_mapping_worklist,
    clinical_mapping_decision_summary,
)
from cbio_curation_assistant.cli.json_io import (
    load_json_object,
    write_compact_json_object,
    write_json_object,
)
from cbio_curation_assistant.cli.renderers.clinical_dictionary import (
    print_search_report,
    print_validation_result,
)
from cbio_curation_assistant.cli.result import (
    CommandOutcome,
    EXIT_ERROR,
    EXIT_SUCCESS,
    command_result,
)


def _add_dictionary_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "-d",
        "--dictionary",
        type=Path,
        help="Optional path to a custom Clinical Data Dictionary JSON file.",
    )


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cbio-curation clinical-dictionary",
        description=(
            "Search and validate mappings against the Clinical Data Dictionary."
        ),
    )
    subparsers = parser.add_subparsers(
        dest="clinical_dictionary_command",
        required=True,
    )

    search_parser = subparsers.add_parser(
        "search",
        description=(
            "Return neutral dictionary candidates for source clinical columns. "
            "The optional search query must describe source meaning, not a "
            "preselected cBioPortal header."
        ),
    )
    search_input = search_parser.add_mutually_exclusive_group(required=True)
    search_input.add_argument(
        "-s",
        "--source-column",
        help="Original column name from the source data.",
    )
    search_input.add_argument(
        "-i",
        "--input",
        type=Path,
        help="JSON file containing a queries list for batch search.",
    )
    search_parser.add_argument(
        "-q",
        "--search-query",
        help="Optional source-derived reformulation used to improve retrieval.",
    )
    search_parser.add_argument(
        "--source-file",
        help="Optional source filename recorded in a single-query report.",
    )
    search_parser.add_argument(
        "--source-sheet",
        help="Optional source sheet recorded in a single-query report.",
    )
    search_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Optional path where the bare mapping report is written.",
    )
    search_parser.add_argument(
        "--worklist-output",
        type=Path,
        help=(
            "Optional path where a compact, deduplicated agent review worklist "
            "is written."
        ),
    )
    search_parser.add_argument(
        "-l",
        "--limit",
        default=DEFAULT_LIMIT,
        type=int,
        help="Maximum number of candidates per source column.",
    )
    search_parser.add_argument(
        "-m",
        "--minimum-score",
        default=DEFAULT_MINIMUM_SCORE,
        type=float,
        help="Minimum ranking score for returned candidates.",
    )
    search_rendering = search_parser.add_mutually_exclusive_group()
    search_rendering.add_argument(
        "--json",
        action="store_true",
        help="Print the mapping report in the shared JSON envelope.",
    )
    search_rendering.add_argument(
        "--summary-json",
        action="store_true",
        help=(
            "Print only report paths and counts in the shared JSON envelope. "
            "Requires --output."
        ),
    )
    _add_dictionary_argument(search_parser)

    apply_parser = subparsers.add_parser(
        "apply-decisions",
        description=(
            "Merge a compact decisions sidecar into a canonical clinical "
            "dictionary mapping report."
        ),
    )
    apply_parser.add_argument("--report", required=True, type=Path)
    apply_parser.add_argument("-i", "--input", required=True, type=Path)
    apply_parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Optional output report path. Defaults to overwriting --report.",
    )
    apply_parser.add_argument(
        "--summary-json",
        action="store_true",
        help="Print applied and remaining decision counts as JSON.",
    )

    validate_parser = subparsers.add_parser(
        "validate",
        description=(
            "Validate mapping decisions and canonical metadata against generated "
            "clinical files."
        ),
    )
    validate_parser.add_argument("--report", required=True, type=Path)
    validate_parser.add_argument("--sample-file", required=True, type=Path)
    validate_parser.add_argument("--patient-file", type=Path)
    validate_parser.add_argument(
        "--json",
        action="store_true",
        help="Print validation results in the shared JSON envelope.",
    )
    _add_dictionary_argument(validate_parser)
    return parser


def _load_dictionary(
    dictionary_path: Path | None,
) -> list[ClinicalDictionaryAttribute]:
    return (
        load_clinical_dictionary(dictionary_path)
        if dictionary_path is not None
        else load_default_clinical_dictionary()
    )


def _load_batch_queries(
    input_path: Path,
) -> tuple[str | None, tuple[ClinicalMappingQuery, ...]]:
    payload = load_json_object(
        input_path,
        description="Clinical dictionary batch input",
    )
    return parse_clinical_mapping_queries(payload)


def _single_query(
    args: argparse.Namespace,
) -> tuple[None, tuple[ClinicalMappingQuery, ...]]:
    return None, (
        ClinicalMappingQuery(
            id="query_1",
            source_file=args.source_file,
            source_sheet=args.source_sheet,
            source_column=args.source_column,
            search_query=args.search_query,
        ),
    )


def _run_search(args: argparse.Namespace) -> CommandOutcome:
    if args.summary_json and args.output is None:
        raise ValueError("--summary-json requires --output.")
    if args.worklist_output is not None and args.output is None:
        raise ValueError("--worklist-output requires --output.")
    if (
        args.output is not None
        and args.worklist_output is not None
        and args.output.resolve() == args.worklist_output.resolve()
    ):
        raise ValueError("--output and --worklist-output must be different paths.")

    study_id, queries = (
        _load_batch_queries(args.input)
        if args.input is not None
        else _single_query(args)
    )
    report = build_clinical_mapping_report(
        study_id=study_id,
        queries=queries,
        dictionary=_load_dictionary(args.dictionary),
        limit=args.limit,
        minimum_score=args.minimum_score,
    )
    worklist = (
        build_clinical_mapping_worklist(report)
        if args.worklist_output is not None
        else None
    )
    if args.output is not None:
        write_json_object(args.output, report.to_dict())
    if args.worklist_output is not None and worklist is not None:
        write_compact_json_object(args.worklist_output, worklist)

    if args.json:
        return command_result(
            "clinical-dictionary.search",
            status="success",
            result={
                "report_path": (
                    str(args.output.resolve()) if args.output is not None else None
                ),
                "report": report,
            },
        )
    if args.summary_json:
        candidate_counts = [
            len(mapping.candidates) for mapping in report.mappings
        ]
        return command_result(
            "clinical-dictionary.search",
            status="success",
            result={
                "report_path": str(args.output.resolve()),
                "worklist_path": (
                    str(args.worklist_output.resolve())
                    if args.worklist_output is not None
                    else None
                ),
                "query_count": len(report.mappings),
                "candidate_count": sum(candidate_counts),
                "queries_without_candidates": sum(
                    count == 0 for count in candidate_counts
                ),
                "awaiting_decision": len(report.mappings),
            },
        )
    print_search_report(report, args.output)
    return EXIT_SUCCESS


def _run_apply_decisions(args: argparse.Namespace) -> CommandOutcome:
    report = ClinicalMappingReport.from_dict(
        load_json_object(
            args.report,
            description="Clinical dictionary mapping report",
        )
    )
    decisions_payload = load_json_object(
        args.input,
        description="Clinical dictionary decisions input",
    )
    updated_report, applied_count = apply_clinical_mapping_decisions(
        report,
        decisions_payload,
    )
    output_path = args.output if args.output is not None else args.report
    if output_path.resolve() == args.input.resolve():
        raise ValueError("Decision input and report output must be different paths.")
    write_json_object(output_path, updated_report.to_dict())
    result = {
        "report_path": str(output_path.resolve()),
        "applied_decision_count": applied_count,
        **clinical_mapping_decision_summary(updated_report),
    }
    if args.summary_json:
        return command_result(
            "clinical-dictionary.apply-decisions",
            status="success",
            result=result,
        )
    print(f"Clinical dictionary decisions applied: {applied_count}")
    print(f"Mappings awaiting decision: {result['undecided_count']}")
    print(f"Mapping report: {output_path.resolve()}")
    return EXIT_SUCCESS


def _run_validate(args: argparse.Namespace) -> CommandOutcome:
    report = ClinicalMappingReport.from_dict(
        load_json_object(
            args.report,
            description="Clinical dictionary mapping report",
        )
    )
    clinical_headers = {"sample": read_clinical_header(args.sample_file)}
    if args.patient_file is not None:
        clinical_headers["patient"] = read_clinical_header(args.patient_file)

    result = validate_clinical_mapping_report(
        report,
        dictionary=_load_dictionary(args.dictionary),
        clinical_headers=clinical_headers,
    )
    if args.json:
        return command_result(
            "clinical-dictionary.validate",
            status="success" if result.valid else "error",
            result=result,
            error=(
                None
                if result.valid
                else {
                    "type": "ClinicalDictionaryValidationError",
                    "message": "Clinical dictionary mapping validation failed.",
                }
            ),
        )
    print_validation_result(result)
    return EXIT_SUCCESS if result.valid else EXIT_ERROR


def run(argv: Sequence[str]) -> CommandOutcome:
    """Dispatch Clinical Data Dictionary search and validation."""
    args = _build_parser().parse_args(argv)
    if args.clinical_dictionary_command == "search":
        return _run_search(args)
    if args.clinical_dictionary_command == "apply-decisions":
        return _run_apply_decisions(args)
    if args.clinical_dictionary_command == "validate":
        return _run_validate(args)
    raise ValueError(
        f"Unsupported clinical dictionary command: {args.clinical_dictionary_command}"
    )


__all__ = ["run"]
