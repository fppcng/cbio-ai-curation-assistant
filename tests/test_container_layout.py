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
        self.assertEqual(compose.count(":/opt/studies"), 2)
        self.assertNotIn("/opt/data/workspace/studies", compose)

    def test_hermes_skills_use_installed_cli(self) -> None:
        skill_files = tuple((REPOSITORY_ROOT / "hermes_skills").rglob("*.md"))
        self.assertTrue(skill_files)

        for skill_file in skill_files:
            with self.subTest(skill_file=skill_file):
                content = skill_file.read_text(encoding="utf-8")
                self.assertNotIn("uv run --project", content)

        download_skill = (
            REPOSITORY_ROOT / "hermes_skills/abstractor-study-download/SKILL.md"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "Never assign or override it in a command invocation.", download_skill
        )
        self.assertIn("Do not fall back to another storage root.", download_skill)


if __name__ == "__main__":
    unittest.main()
