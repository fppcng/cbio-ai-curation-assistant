from __future__ import annotations

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cbio_curation_assistant import cli
from cbio_curation_assistant.cli.commands import (
    curation_report as curation_report_command,
    genome_nexus as genome_nexus_command,
    study_download as study_download_command,
)
from cbio_curation_assistant.cbioportal.mutations import (
    MafValidationError,
    inspect_maf,
)
from cbio_curation_assistant.integrations.pmc import (
    PMCErrorClassification,
    PMCRequestError,
    ResolvedStudyIdentifier,
    SupplementCandidate,
    SupplementDownloadResult,
    SupplementOutcome,
)
from cbio_curation_assistant.supplements.models import SupplementaryClassification
import cbio_curation_assistant.workflows.curation_report.metadata as report_metadata
import cbio_curation_assistant.workflows.curation_report.runner as curation_report_workflow
from cbio_curation_assistant.workflows.curation_report.models import (
    AgentReportData,
    CurationReportInputs,
    PaperSource,
)
import cbio_curation_assistant.workflows.mutation_annotation as mutation_annotation_workflow
import cbio_curation_assistant.workflows.study_download as study_download_workflow


class StudyDownloadWorkflowTest(unittest.TestCase):
    def test_download_replaces_existing_source_and_persists_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            home = Path(tmp_dir)
            workspace = study_download_workflow.StudyWorkspace.from_study_id(
                "pmc123",
                assistant_home=home,
            )
            study_download_workflow.initialize_workspace(workspace)
            workspace.article_xml_path.write_text("old xml", encoding="utf-8")
            (workspace.supplementary_dir / "old.csv").write_text(
                "old,value\nS1,1\n",
                encoding="utf-8",
            )

            def download_supplements(
                pmcid: str,
                supplementary_dir: Path,
                xml_text: str,
                warnings: list[str],
            ) -> SupplementDownloadResult:
                path = supplementary_dir / "table.csv"
                path.write_text("sample,value\nS1,1\n", encoding="utf-8")
                return SupplementDownloadResult(
                    pmcid=pmcid,
                    discovery_complete=True,
                    outcomes=(
                        SupplementOutcome(
                            candidate=SupplementCandidate(
                                source_url="https://example.org/table.csv",
                                expected_filename="table.csv",
                                discovered_from=("xml",),
                            ),
                            status="downloaded",
                            paths=(str(path),),
                            attempts=1,
                        ),
                    ),
                )

            with (
                patch.object(
                    study_download_workflow,
                    "resolve_study_identifier_to_pmcid",
                    return_value=ResolvedStudyIdentifier(
                        input_identifier="PMC123",
                        identifier_type="PMCID",
                        normalized_identifier="PMC123",
                        pmcid="PMC123",
                    ),
                ),
                patch.object(
                    study_download_workflow,
                    "fetch_pmc_xml",
                    return_value="new xml",
                ),
                patch.object(
                    study_download_workflow,
                    "_download_supplements",
                    side_effect=download_supplements,
                ),
                patch.object(
                    study_download_workflow,
                    "_download_article_pdf",
                    return_value=None,
                ),
            ):
                result = study_download_workflow.run_study_download(
                    identifier="PMC123",
                    identifier_type="pmcid",
                    assistant_home=home,
                )

            persisted = json.loads(
                workspace.download_manifest_path.read_text(encoding="utf-8")
            )

            self.assertEqual(result.status, "success")
            self.assertEqual(result.study_id, "pmc123")
            self.assertEqual(
                workspace.article_xml_path.read_text(encoding="utf-8"),
                "new xml",
            )
            self.assertFalse((workspace.supplementary_dir / "old.csv").exists())
            self.assertTrue((workspace.supplementary_dir / "table.csv").is_file())
            self.assertEqual(persisted["manifest_version"], 4)
            self.assertEqual(
                persisted["artifacts"]["supplementary"]["outcomes"][0]["status"],
                "downloaded",
            )
            self.assertEqual(persisted, result.to_manifest_dict())

    def test_partial_supplement_result_adds_specific_warning(self) -> None:
        failure = SupplementOutcome(
            candidate=SupplementCandidate(
                source_url="https://example.org/missing.xlsx",
                expected_filename="missing.xlsx",
                discovered_from=("xml",),
            ),
            status="failed",
            attempts=3,
            error_category="pmc_challenge",
            error_detail="HTML challenge",
        )
        partial = SupplementDownloadResult(
            pmcid="PMC123",
            discovery_complete=True,
            outcomes=(failure,),
        )
        warnings: list[str] = []

        with (
            tempfile.TemporaryDirectory() as tmp_dir,
            patch.object(
                study_download_workflow,
                "download_pmc_supplements",
                return_value=partial,
            ),
        ):
            result = study_download_workflow._download_supplements(
                pmcid="PMC123",
                output_dir=Path(tmp_dir),
                xml_text="<article />",
                warnings=warnings,
            )

        self.assertFalse(result.complete)
        self.assertEqual(len(warnings), 1)
        self.assertIn("0/1 present", warnings[0])
        self.assertIn("missing.xlsx", warnings[0])
        self.assertIn("pmc_challenge after 3 attempts", warnings[0])

    def test_partial_download_still_replaces_previous_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            home = Path(tmp_dir)
            workspace = study_download_workflow.StudyWorkspace.from_study_id(
                "pmc123",
                assistant_home=home,
            )
            study_download_workflow.initialize_workspace(workspace)
            workspace.article_xml_path.write_text("old xml", encoding="utf-8")
            old_supplement = workspace.supplementary_dir / "old.csv"
            old_supplement.write_text("old,value\nS1,1\n", encoding="utf-8")

            def partial_supplements(
                pmcid: str,
                output_dir: Path,
                xml_text: str,
                warnings: list[str],
            ) -> SupplementDownloadResult:
                warnings.append("supplement failed")
                return SupplementDownloadResult(
                    pmcid=pmcid,
                    discovery_complete=False,
                    outcomes=(),
                )

            with (
                patch.object(
                    study_download_workflow,
                    "resolve_study_identifier_to_pmcid",
                    return_value=ResolvedStudyIdentifier(
                        input_identifier="PMC123",
                        identifier_type="PMCID",
                        normalized_identifier="PMC123",
                        pmcid="PMC123",
                    ),
                ),
                patch.object(
                    study_download_workflow,
                    "fetch_pmc_xml",
                    return_value="new xml",
                ),
                patch.object(
                    study_download_workflow,
                    "_download_supplements",
                    side_effect=partial_supplements,
                ),
                patch.object(
                    study_download_workflow,
                    "_download_article_pdf",
                    return_value=None,
                ),
            ):
                result = study_download_workflow.run_study_download(
                    identifier="PMC123",
                    identifier_type="pmcid",
                    assistant_home=home,
                )

            self.assertEqual(result.status, "partial_success")
            self.assertEqual(result.warnings, ("supplement failed",))
            self.assertEqual(
                workspace.article_xml_path.read_text(encoding="utf-8"),
                "new xml",
            )
            self.assertFalse(old_supplement.exists())

    def test_xml_failure_leaves_previous_source_untouched(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            home = Path(tmp_dir)
            workspace = study_download_workflow.StudyWorkspace.from_study_id(
                "pmc123",
                assistant_home=home,
            )
            study_download_workflow.initialize_workspace(workspace)
            workspace.article_xml_path.write_text("old xml", encoding="utf-8")

            with (
                patch.object(
                    study_download_workflow,
                    "resolve_study_identifier_to_pmcid",
                    return_value=ResolvedStudyIdentifier(
                        input_identifier="PMC123",
                        identifier_type="PMCID",
                        normalized_identifier="PMC123",
                        pmcid="PMC123",
                    ),
                ),
                patch.object(
                    study_download_workflow,
                    "fetch_pmc_xml",
                    side_effect=RuntimeError("XML unavailable"),
                ),
            ):
                with self.assertRaisesRegex(RuntimeError, "XML unavailable"):
                    study_download_workflow.run_study_download(
                        identifier="PMC123",
                        identifier_type="pmcid",
                        assistant_home=home,
                    )

            self.assertEqual(
                workspace.article_xml_path.read_text(encoding="utf-8"),
                "old xml",
            )

    def test_main_renders_pmc_errors_as_json(self) -> None:
        error = PMCRequestError(
            operation="download",
            classification=PMCErrorClassification(
                category="remote_not_found",
                retryable=False,
                status_code=404,
            ),
            detail="missing",
        )
        stdout = io.StringIO()
        with (
            patch.object(
                study_download_command,
                "run_study_download",
                side_effect=error,
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = cli.main(
                [
                    "study-download",
                    "--identifier",
                    "PMC123",
                    "--identifier-type",
                    "pmcid",
                ]
            )

        payload = json.loads(stdout.getvalue())
        self.assertEqual(code, 1)
        self.assertEqual(payload["status"], "error")
        self.assertEqual(payload["command"], "study-download")
        self.assertIn("HTTP 404", payload["error"]["message"])

    def test_main_returns_three_for_partial_success(self) -> None:
        download_result = SimpleNamespace(
            status="partial_success",
            warnings=("article PDF was unavailable",),
            to_dict=lambda: {"study_id": "pmc123"},
        )
        stdout = io.StringIO()
        with (
            patch.object(
                study_download_command,
                "run_study_download",
                return_value=download_result,
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = cli.main(
                [
                    "study-download",
                    "--identifier",
                    "PMC123",
                    "--identifier-type",
                    "pmcid",
                ]
            )

        payload = json.loads(stdout.getvalue())
        self.assertEqual(code, 3)
        self.assertEqual(payload["status"], "partial_success")
        self.assertEqual(payload["result"]["study_id"], "pmc123")
        self.assertEqual(payload["warnings"], ["article PDF was unavailable"])


class CurationReportWorkflowTest(unittest.TestCase):
    def test_orchestrator_builds_outputs_from_local_xml_and_supplements(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            xml_path = root / "article.xml"
            xml_path.write_text(
                "<article><body><p>text</p></body></article>", encoding="utf-8"
            )
            supplement = root / "table.csv"
            supplement.write_text("sample,value\nS1,1\n", encoding="utf-8")
            output_pdf = root / "report.pdf"
            output_json = root / "report.json"
            metadata = {
                "study_title": "Fixture Study",
                "cancer_type": "luad",
                "num_samples": "1",
                "reference_genome": "hg38",
                "study_id_suggestion": "luad_fixture_2024",
            }
            records = (
                SupplementaryClassification(
                    file="table.csv",
                    sheet="Sheet1",
                    classification="CLINICAL_SAMPLE",
                    cbio_target_file="data_clinical_sample.txt",
                    curability="YES",
                    priority="HIGH",
                    confidence=70,
                    verdict="fixture",
                    required_present=("sample_id",),
                ),
            )

            def save_pdf(meta: dict, summary: dict, path: str) -> str:
                Path(path).write_bytes(b"%PDF-fixture")
                return str(Path(path).resolve())

            with (
                patch.object(
                    report_metadata,
                    "extract_xml_metadata_with_llm",
                    return_value=metadata,
                ),
                patch.object(
                    curation_report_workflow,
                    "analyse_supplementary_files",
                    return_value=records,
                ),
                patch.object(
                    curation_report_workflow,
                    "save_curation_report_pdf",
                    side_effect=save_pdf,
                ),
                patch.object(
                    curation_report_workflow,
                    "build_curation_report_json",
                    return_value={"report_title": "Fixture"},
                ),
            ):
                result = curation_report_workflow.run_curation_report(
                    CurationReportInputs(
                        paper_source=PaperSource(
                            kind="xml",
                            path=xml_path,
                        ),
                        supplementary_paths=(supplement,),
                    ),
                    output_pdf_path=str(output_pdf),
                    output_json_path=str(output_json),
                )

            persisted = json.loads(output_json.read_text(encoding="utf-8"))
            self.assertIsInstance(
                result.agent_report,
                AgentReportData,
            )
            self.assertIsNotNone(result.outputs.agent_report_json)
            self.assertFalse(result.outputs.agent_report_json.is_file())

        self.assertEqual(result.inputs.paper_source.kind, "xml")
        self.assertEqual(result.summary.files_analysed, 1)
        self.assertEqual(result.summary.high_priority, 1)
        self.assertEqual(persisted, {"report_title": "Fixture"})
        self.assertTrue(result.outputs.pdf.is_absolute())

    def test_report_main_returns_structured_error_output(self) -> None:
        stdout = io.StringIO()
        with (
            patch.object(
                curation_report_command,
                "run_curation_report_for_study",
                side_effect=FileNotFoundError("missing"),
            ),
            patch.object(
                curation_report_command,
                "resolve_optional_llm_config",
                return_value=None,
            ),
            contextlib.redirect_stdout(stdout),
        ):
            code = cli.main(["curation-report", "--study-id", "pmc123"])

        self.assertEqual(code, 1)
        payload = json.loads(stdout.getvalue())
        self.assertEqual(payload["command"], "curation-report")
        self.assertEqual(payload["status"], "error")
        self.assertEqual(
            payload["error"],
            {"type": "FileNotFoundError", "message": "missing"},
        )


class GenomeNexusWorkflowTest(unittest.TestCase):
    @staticmethod
    def maf_text(*, include_status: bool = False, status: str = "SUCCESS") -> str:
        columns = [
            "Chromosome",
            "Start_Position",
            "End_Position",
            "Reference_Allele",
            "Tumor_Seq_Allele2",
            "Tumor_Sample_Barcode",
        ]
        values = ["17", "1", "1", "A", "T", "S1"]
        if include_status:
            columns.append("Annotation_Status")
            values.append(status)
        return "\t".join(columns) + "\n" + "\t".join(values) + "\n"

    def test_maf_inspection_counts_successful_and_failed_annotations(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "data_mutations.txt"
            path.write_text(
                self.maf_text(include_status=True, status="FAILED")
                + "17\t2\t2\tG\tC\tS2\tSUCCESS\n",
                encoding="utf-8",
            )
            summary = inspect_maf(path, require_status=True)

        self.assertEqual(summary.records, 2)
        self.assertEqual(summary.successful_annotations, 1)
        self.assertEqual(summary.failed_annotations, 1)
        self.assertEqual(
            summary.annotation_status_counts,
            {"FAILED": 1, "SUCCESS": 1},
        )

    def test_maf_inspection_rejects_missing_required_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            path = Path(tmp_dir) / "minimal.maf"
            path.write_text("Chromosome\tStart_Position\n17\t1\n", encoding="utf-8")
            with self.assertRaisesRegex(MafValidationError, "missing required"):
                inspect_maf(path, require_status=False)

    def test_cli_uses_http_service_with_two_required_arguments(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            study_root = Path(tmp_dir) / "pmc123"
            workspace = study_root / "curated"
            workspace.mkdir(parents=True)
            (workspace / mutation_annotation_workflow.MINIMAL_MAF_FILENAME).write_text(
                self.maf_text(),
                encoding="utf-8",
            )

            captured_payload: dict[str, str] = {}

            def run_curl(command: list[str], **_kwargs: object) -> SimpleNamespace:
                payload = json.loads(command[command.index("--data-binary") + 1])
                captured_payload.update(payload)
                output_path = study_root / payload["output_file"]
                output_path.write_text(
                    self.maf_text(include_status=True),
                    encoding="utf-8",
                )
                output_path.with_name(
                    mutation_annotation_workflow.ERROR_REPORT_FILENAME
                ).write_text("", encoding="utf-8")
                return SimpleNamespace(
                    returncode=0,
                    stdout=json.dumps(
                        {
                            "status": "success",
                            "study_id": "pmc123",
                            "genome_build": "GRCh38",
                        }
                    ),
                    stderr="",
                )

            with (
                patch.dict(
                    os.environ,
                    {"GENOME_NEXUS_HTTP_URL": "http://genome-nexus:8000"},
                    clear=True,
                ),
                patch.object(
                    genome_nexus_command,
                    "resolve_workspace",
                    return_value=workspace,
                ),
                patch.object(
                    genome_nexus_command.subprocess,
                    "run",
                    side_effect=run_curl,
                ) as curl,
            ):
                result = genome_nexus_command.run(
                    [
                        "pmc123",
                        "GRCh38",
                    ]
                )

            self.assertEqual(result.status, "success")
            assert isinstance(result.result, dict)
            self.assertEqual(
                result.result["genome_nexus_http_url"],
                "http://genome-nexus:8000",
            )
            self.assertEqual(
                set(captured_payload),
                {"study_id", "genome_build", "input_file", "output_file"},
            )
            self.assertEqual(captured_payload["study_id"], "pmc123")
            self.assertEqual(captured_payload["genome_build"], "GRCh38")
            curl_command = curl.call_args.args[0]
            self.assertEqual(
                curl_command[curl_command.index("--max-time") + 1],
                "630",
            )
            self.assertTrue(
                captured_payload["input_file"].startswith(
                    "validation/attempts/genome_nexus_"
                )
            )
            self.assertTrue(
                captured_payload["output_file"].endswith("/data_mutations.txt")
            )
            self.assertTrue(
                (workspace / mutation_annotation_workflow.OUTPUT_MAF_FILENAME).is_file()
            )
            curl.assert_called_once()

    def test_cli_rejects_removed_local_runner_options(self) -> None:
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), self.assertRaises(SystemExit) as raised:
            genome_nexus_command.run(
                ["pmc123", "GRCh37", "--runner", "docker"]
            )

        self.assertEqual(raised.exception.code, 2)
        self.assertIn("unrecognized arguments", stderr.getvalue())

    def test_cli_requires_http_service_url(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            result = genome_nexus_command.run(["pmc123", "GRCh37"])

        self.assertEqual(result.status, "error")
        self.assertEqual(
            result.error.message,
            "GENOME_NEXUS_HTTP_URL is required.",
        )

    def test_failed_promotion_rolls_back_all_canonical_outputs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            root = Path(tmp_dir)
            workspace = root / "curated"
            attempt_dir = root / "validation" / "attempts" / "attempt"
            workspace.mkdir()
            attempt_dir.mkdir(parents=True)
            canonical = mutation_annotation_workflow.canonical_paths(workspace)
            candidates = mutation_annotation_workflow.canonical_paths(attempt_dir)

            for key in ("output", "error_report", "log"):
                canonical[key].write_text(f"old {key}\n", encoding="utf-8")
                candidates[key].write_text(f"new {key}\n", encoding="utf-8")

            real_replace = mutation_annotation_workflow.os.replace
            failed_once = False

            def fail_during_promotion(source: object, target: object) -> None:
                nonlocal failed_once
                if Path(source) == candidates["error_report"] and not failed_once:
                    failed_once = True
                    raise OSError("promotion failed")
                real_replace(source, target)

            with patch.object(
                mutation_annotation_workflow.os,
                "replace",
                side_effect=fail_during_promotion,
            ):
                with self.assertRaisesRegex(OSError, "promotion failed"):
                    mutation_annotation_workflow.promote_attempt_outputs(
                        candidates,
                        canonical,
                        attempt_dir,
                    )

            for key in ("output", "error_report", "log"):
                self.assertEqual(
                    canonical[key].read_text(encoding="utf-8"),
                    f"old {key}\n",
                )
                self.assertEqual(
                    candidates[key].read_text(encoding="utf-8"),
                    f"new {key}\n",
                )


if __name__ == "__main__":
    unittest.main()
