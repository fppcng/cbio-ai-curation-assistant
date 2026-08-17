from __future__ import annotations

import unittest
from pathlib import Path


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


class ContainerLayoutTest(unittest.TestCase):
    def test_container_project_mirrors_repository_root(self) -> None:
        dockerfile = (REPOSITORY_ROOT / "Dockerfile").read_text(encoding="utf-8")
        compose = (REPOSITORY_ROOT / "compose.yaml").read_text(encoding="utf-8")

        self.assertIn("ENV CBIO_CURATION_ASSISTANT_HOME=/opt \\", dockerfile)
        self.assertIn('PATH="/opt/.venv/bin:${PATH}"', dockerfile)
        self.assertIn("WORKDIR /opt", dockerfile)
        self.assertIn("--project /opt/cbioportal_core_validator", dockerfile)
        self.assertIn("--python /opt/.venv/bin/python", dockerfile)
        self.assertNotIn("/opt/cbio/", dockerfile)
        self.assertNotIn("/opt/data/workspace/studies", dockerfile)
        self.assertEqual(dockerfile.splitlines()[-1], "WORKDIR /opt/studies")
        self.assertIn("CBIO_CURATION_ASSISTANT_HOME: /opt", compose)
        self.assertIn('HERMES_UID: "${CBIO_HOST_UID:-1000}"', compose)
        self.assertIn('HERMES_GID: "${CBIO_HOST_GID:-1000}"', compose)
        self.assertEqual(
            compose.count("${CBIO_STUDIES_DIR:-./studies}:/opt/studies"),
            2,
        )
        self.assertNotIn("/opt/data/workspace/studies", compose)

    def test_hermes_bootstrap_reconciles_non_secret_model_configuration(self) -> None:
        bootstrap = (REPOSITORY_ROOT / "bootstrap-hermes-config.sh").read_text(
            encoding="utf-8"
        )
        environment_example = (REPOSITORY_ROOT / ".env.example").read_text(
            encoding="utf-8"
        )

        expected_settings = {
            "model.provider": "HERMES_LLM_PROVIDER",
            "model.default": "HERMES_LLM_MODEL",
            "model.base_url": "HERMES_LLM_BASE_URL",
            "model.api_mode": "HERMES_LLM_API_MODE",
        }
        for key, environment_variable in expected_settings.items():
            with self.subTest(key=key):
                self.assertIn(
                    f'set_model_config {key} "${environment_variable}"',
                    bootstrap,
                )

        self.assertNotIn("model.api_key", bootstrap)
        self.assertNotIn("HERMES_LLM_KEY", bootstrap)
        self.assertIn("HERMES_LLM_KEY=\n", environment_example)

    def test_hermes_skills_use_installed_cli(self) -> None:
        skill_files = tuple((REPOSITORY_ROOT / "hermes_skills").rglob("*.md"))
        self.assertTrue(skill_files)

        for skill_file in skill_files:
            with self.subTest(skill_file=skill_file):
                content = skill_file.read_text(encoding="utf-8")
                self.assertNotIn("uv run --project", content)

        download_skill = (
            REPOSITORY_ROOT / "hermes_skills/cbio-study-download/SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "`cbio-curation study-download` owns identifier resolution",
            download_skill,
        )
        self.assertIn(
            "Invoke `cbio-curation study-download` by default",
            download_skill,
        )
        self.assertIn("states that the download was already done", download_skill)
        self.assertIn("Do not use another storage root.", download_skill)


if __name__ == "__main__":
    unittest.main()
