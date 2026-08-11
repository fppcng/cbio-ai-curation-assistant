from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from cbio_curation_assistant.cli.environment import (
    CliEnvironmentError,
    DEFAULT_GENOME_NEXUS_HTTP_TIMEOUT_SECONDS,
    GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME,
    GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME,
    genome_nexus_http_timeout_seconds,
    genome_nexus_http_url,
)


class CliEnvironmentTest(unittest.TestCase):
    def test_genome_nexus_http_url_is_trimmed_and_normalized(self) -> None:
        with patch.dict(
            os.environ,
            {GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME: "  http://genome-nexus:8000/  "},
            clear=True,
        ):
            resolved = genome_nexus_http_url()

        self.assertEqual(resolved, "http://genome-nexus:8000")

    def test_genome_nexus_http_url_is_required(self) -> None:
        with (
            patch.dict(os.environ, {}, clear=True),
            self.assertRaisesRegex(
                CliEnvironmentError,
                "GENOME_NEXUS_HTTP_URL is required",
            ),
        ):
            genome_nexus_http_url()

    def test_genome_nexus_http_url_rejects_invalid_base_urls(self) -> None:
        invalid_urls = (
            "genome-nexus:8000",
            "ftp://genome-nexus:8000",
            "http:///missing-host",
            "http://genome-nexus:invalid-port",
            "http://genome-nexus:8000?query=value",
            "http://genome-nexus:8000#fragment",
        )
        for configured in invalid_urls:
            with self.subTest(configured=configured):
                with (
                    patch.dict(
                        os.environ,
                        {GENOME_NEXUS_HTTP_URL_ENV_VAR_NAME: configured},
                        clear=True,
                    ),
                    self.assertRaises(CliEnvironmentError),
                ):
                    genome_nexus_http_url()

    def test_genome_nexus_http_timeout_has_safe_default(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            timeout = genome_nexus_http_timeout_seconds()

        self.assertEqual(timeout, DEFAULT_GENOME_NEXUS_HTTP_TIMEOUT_SECONDS)

    def test_genome_nexus_http_timeout_accepts_positive_integer(self) -> None:
        with patch.dict(
            os.environ,
            {GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME: "900"},
            clear=True,
        ):
            timeout = genome_nexus_http_timeout_seconds()

        self.assertEqual(timeout, 900)

    def test_genome_nexus_http_timeout_rejects_invalid_values(self) -> None:
        for configured in ("", "0", "-1", "1.5", "invalid"):
            with self.subTest(configured=configured):
                with (
                    patch.dict(
                        os.environ,
                        {
                            GENOME_NEXUS_HTTP_TIMEOUT_SECONDS_ENV_VAR_NAME: configured
                        },
                        clear=True,
                    ),
                    self.assertRaisesRegex(
                        CliEnvironmentError,
                        "GENOME_NEXUS_HTTP_TIMEOUT_SECONDS must be a positive integer",
                    ),
                ):
                    genome_nexus_http_timeout_seconds()


if __name__ == "__main__":
    unittest.main()
