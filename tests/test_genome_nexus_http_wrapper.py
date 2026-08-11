from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
APP_PATH = (
    REPOSITORY_ROOT
    / "services"
    / "genome_nexus"
    / "app.py"
)
SERVICE_DIRECTORY = APP_PATH.parent


class FakeHTTPException(Exception):
    def __init__(self, *, status_code: int, detail: object) -> None:
        super().__init__(str(detail))
        self.status_code = status_code
        self.detail = detail


class FakeFastAPI:
    def get(self, _path: str):
        return lambda function: function

    def post(self, _path: str):
        return lambda function: function


def load_wrapper_module():
    fastapi = types.ModuleType("fastapi")
    fastapi.FastAPI = FakeFastAPI
    fastapi.HTTPException = FakeHTTPException

    pydantic = types.ModuleType("pydantic")
    pydantic.BaseModel = type("BaseModel", (), {})

    module_name = "genome_nexus_http_app_under_test"
    spec = importlib.util.spec_from_file_location(module_name, APP_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load wrapper module: {APP_PATH}")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"fastapi": fastapi, "pydantic": pydantic}):
        spec.loader.exec_module(module)
    return module


class GenomeNexusHttpWrapperTest(unittest.TestCase):
    def setUp(self) -> None:
        self.app = load_wrapper_module()
        self.temporary_directory = TemporaryDirectory()
        self.addCleanup(self.temporary_directory.cleanup)

        self.studies_root = Path(self.temporary_directory.name).resolve()
        self.study_dir = self.studies_root / "example-study"
        self.curated_dir = self.study_dir / "curated"
        self.curated_dir.mkdir(parents=True)
        self.input_path = self.curated_dir / "minimal_mutations.maf"
        self.input_path.write_text("Chromosome\n1\n", encoding="utf-8")
        self.app.STUDIES_ROOT = self.studies_root
        self.app.ANNOTATION_TIMEOUT_SECONDS = 600

    def test_default_studies_root_matches_shared_container_path(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            app = load_wrapper_module()

        self.assertEqual(app.STUDIES_ROOT, Path("/opt/studies"))

    def test_service_dependencies_are_pinned(self) -> None:
        dockerfile = (SERVICE_DIRECTORY / "Dockerfile").read_text(encoding="utf-8")
        requirements = (SERVICE_DIRECTORY / "requirements.txt").read_text(
            encoding="utf-8"
        )
        direct_requirements = (SERVICE_DIRECTORY / "requirements.in").read_text(
            encoding="utf-8"
        )

        self.assertEqual(
            dockerfile.splitlines()[0],
            "FROM genomenexus/gn-annotation-pipeline:1.0.7@sha256:"
            "294705a9a80b27ec85a32ccd84e5b664170b2d2a5f60dda44fdb9b9815145858",
        )
        self.assertNotIn("gn-annotation-pipeline:latest", dockerfile)
        self.assertEqual(
            direct_requirements.splitlines(),
            ["fastapi==0.141.1", "uvicorn==0.52.1"],
        )
        locked_requirements = [
            line
            for line in requirements.splitlines()
            if line and not line.startswith("#")
        ]
        self.assertIn("fastapi==0.141.1", locked_requirements)
        self.assertIn("uvicorn==0.52.1", locked_requirements)
        self.assertTrue(all("==" in line for line in locked_requirements))

    @staticmethod
    def request(**overrides: str) -> SimpleNamespace:
        values = {
            "study_id": "example-study",
            "genome_build": "GRCh38",
            "input_file": "curated/minimal_mutations.maf",
            "output_file": "curated/data_mutations.txt",
        }
        values.update(overrides)
        return SimpleNamespace(**values)

    def successful_process(self, command: list[str], **_kwargs: object):
        output_path = Path(command[command.index("--output-filename") + 1])
        output_path.write_text("#version\nChromosome\n1\n", encoding="utf-8")
        return SimpleNamespace(returncode=0, stdout="annotated", stderr="")

    def test_grch38_uses_full_annotation_command_and_scoped_environment(self) -> None:
        with patch.object(
            self.app.subprocess,
            "run",
            side_effect=self.successful_process,
        ) as run:
            response = self.app.annotate(self.request())

        command = run.call_args.args[0]
        environment = run.call_args.kwargs["env"]
        expected_error_report = self.curated_dir / "annotations_errors.txt"

        self.assertEqual(command[:4], ["java", "-jar", "annotationPipeline.jar", "annotate"])
        self.assertIn("--error-report-location", command)
        self.assertIn(str(expected_error_report), command)
        self.assertIn("--output-format", command)
        self.assertIn("extended", command)
        self.assertIn("--add-original-genomic-location", command)
        self.assertIn("--note-column", command)
        self.assertEqual(
            environment["GENOMENEXUS_BASE"],
            "https://grch38.genomenexus.org",
        )
        self.assertEqual(run.call_args.kwargs["timeout"], 600)
        self.assertTrue(expected_error_report.is_file())
        self.assertEqual(response["genome_build"], "GRCh38")
        self.assertEqual(response["error_report_file"], str(expected_error_report))

    def test_grch37_removes_inherited_genome_nexus_base(self) -> None:
        with (
            patch.dict(os.environ, {"GENOMENEXUS_BASE": "wrong-build"}),
            patch.object(
                self.app.subprocess,
                "run",
                side_effect=self.successful_process,
            ) as run,
        ):
            self.app.annotate(self.request(genome_build="GRCh37"))

        self.assertNotIn("GENOMENEXUS_BASE", run.call_args.kwargs["env"])

    def test_relative_path_cannot_escape_study_directory(self) -> None:
        with self.assertRaises(FakeHTTPException) as raised:
            self.app.annotate(self.request(input_file="../../outside.maf"))

        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("escapes", str(raised.exception.detail))

    def test_absolute_path_is_rejected(self) -> None:
        with self.assertRaises(FakeHTTPException) as raised:
            self.app.annotate(self.request(output_file="/tmp/output.maf"))

        self.assertEqual(raised.exception.status_code, 400)
        self.assertIn("relative path", str(raised.exception.detail))

    def test_invalid_study_id_is_rejected(self) -> None:
        with self.assertRaises(FakeHTTPException) as raised:
            self.app.annotate(self.request(study_id="../example-study"))

        self.assertEqual(raised.exception.status_code, 400)

    def test_timeout_returns_gateway_timeout(self) -> None:
        timeout = subprocess.TimeoutExpired(
            cmd=["java"],
            timeout=600,
            output=b"partial stdout",
            stderr=b"partial stderr",
        )
        with patch.object(self.app.subprocess, "run", side_effect=timeout):
            with self.assertRaises(FakeHTTPException) as raised:
                self.app.annotate(self.request())

        self.assertEqual(raised.exception.status_code, 504)
        self.assertEqual(raised.exception.detail["timeout_seconds"], 600)
        self.assertEqual(raised.exception.detail["stdout"], "partial stdout")
        self.assertEqual(raised.exception.detail["stderr"], "partial stderr")


if __name__ == "__main__":
    unittest.main()
