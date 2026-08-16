"""PMC payload validation, downloading, and supplement collection."""

from __future__ import annotations

import http.cookiejar
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping
from urllib.error import HTTPError
from urllib.parse import unquote, urlparse
from urllib.request import HTTPCookieProcessor, Request, build_opener

import requests

from cbio_curation_assistant.integrations.pmc.archives import (
    extract_supported_files,
    is_archive,
    is_supported_file,
)
from cbio_curation_assistant.integrations.pmc.client import (
    HTTP_HEADERS,
    NCBI_TIMEOUT_SECONDS,
    classify_pmc_error,
    fetch_pmc_article_html,
    fetch_pmc_xml,
    lookup_oa_package_url,
)
from cbio_curation_assistant.integrations.pmc.discovery import (
    discover_supplement_candidates,
)
from cbio_curation_assistant.integrations.pmc.identifiers import (
    normalize_pmcid,
)
from cbio_curation_assistant.integrations.pmc.models import (
    SupplementCandidate,
    SupplementDownloadResult,
    SupplementOutcome,
)
from cbio_curation_assistant.integrations.pmc.proof_of_work import (
    parse_proof_of_work_challenge,
    set_proof_of_work_cookie,
    solve_proof_of_work_nonce,
)
from cbio_curation_assistant.supplements.formats import (
    ARCHIVE_EXTENSIONS,
    SUPPORTED_SUPPLEMENT_EXTENSIONS,
)


PMC_DOWNLOAD_RETRY_ATTEMPTS = 3
PMC_DOWNLOAD_RETRY_BASE_DELAY_SECONDS = 1.0


@dataclass(frozen=True, slots=True)
class _FileDownloadAttempt:
    path: Path | None
    attempts: int
    error: Exception | None = None


def filename_extension(name: str) -> str:
    lower = name.lower()
    for compound_suffix in (".tar.gz", ".tar.bz2", ".tar.xz"):
        if lower.endswith(compound_suffix):
            return compound_suffix
    return Path(lower).suffix.lower()


def looks_like_html_payload(content: bytes) -> bool:
    prefix = content[:4096].lstrip().lower()
    return (
        prefix.startswith(b"<!doctype html")
        or prefix.startswith(b"<html")
        or prefix.startswith(b"<head")
        or prefix.startswith(b"<body")
        or b"<title>preparing to download" in prefix
        or b"pow_challenge" in prefix
    )


def validate_downloaded_content(
    filename: str,
    content_type: str,
    content: bytes,
) -> None:
    if not content:
        raise ValueError(f"Downloaded content for {filename} was empty.")

    normalized_content_type = (content_type or "").lower()
    if (
        "text/html" in normalized_content_type
        or looks_like_html_payload(content)
    ):
        raise ValueError(f"PMC returned an HTML page instead of {filename}.")

    extension = filename_extension(filename)
    if extension == ".pdf" and not content.startswith(b"%PDF-"):
        raise ValueError(
            f"Downloaded content for {filename} was not a PDF."
        )
    if (
        extension in {".zip", ".docx", ".xlsx"}
        and not content.startswith(b"PK")
    ):
        raise ValueError(
            f"Downloaded content for {filename} was not a ZIP-based document."
        )
    if (
        extension in {".gz", ".tgz", ".tar.gz"}
        and not content.startswith(b"\x1f\x8b")
    ):
        raise ValueError(
            f"Downloaded content for {filename} was not a gzip archive."
        )
    if extension == ".bz2" and not content.startswith(b"BZh"):
        raise ValueError(
            f"Downloaded content for {filename} was not a bzip2 archive."
        )
    if (
        extension in {".xz", ".tar.xz"}
        and not content.startswith(b"\xfd7zXZ\x00")
    ):
        raise ValueError(
            f"Downloaded content for {filename} was not an xz archive."
        )


def safe_filename(filename: str, fallback: str) -> str:
    name = unquote(filename or "").strip()
    name = os.path.basename(name)
    name = re.sub(r"[^A-Za-z0-9._ -]+", "_", name).strip(" .")
    return name or fallback


def filename_from_headers(
    url: str,
    disposition: str,
    index: int,
) -> str:
    match = re.search(
        r'filename="?([^";]+)"?',
        disposition,
        flags=re.IGNORECASE,
    )
    if match:
        return safe_filename(match.group(1), f"supplement_{index}")

    parsed_name = os.path.basename(urlparse(url).path)
    return safe_filename(parsed_name, f"supplement_{index}")


def filename_from_response(
    url: str,
    response: requests.Response,
    index: int,
) -> str:
    return filename_from_headers(
        url,
        response.headers.get("content-disposition", ""),
        index,
    )


def _write_downloaded_content(
    output_dir: Path,
    filename: str,
    index: int,
    content: bytes,
) -> Path:
    """Write one validated payload without exposing a partial destination."""
    output_dir.mkdir(parents=True, exist_ok=True)
    path = output_dir / filename
    if path.exists():
        stem = path.stem
        suffix = path.suffix
        path = output_dir / f"{stem}_{index}{suffix}"

    descriptor, temporary_name = tempfile.mkstemp(
        dir=output_dir,
        prefix=f".{path.name}.",
        suffix=".part",
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, path)
    except Exception:
        temporary_path.unlink(missing_ok=True)
        raise
    return path


def download_with_proof_of_work(
    url: str,
    output_dir: Path,
    index: int,
) -> Path:
    cookie_jar = http.cookiejar.CookieJar()
    opener = build_opener(HTTPCookieProcessor(cookie_jar))
    request = Request(url, headers=HTTP_HEADERS)

    try:
        response = opener.open(request, timeout=NCBI_TIMEOUT_SECONDS)
    except HTTPError as exc:
        response = exc

    content = response.read()
    content_type = response.headers.get("content-type", "").lower()
    filename = filename_from_headers(
        url,
        response.headers.get("content-disposition", ""),
        index,
    )

    if "text/html" in content_type:
        html = content.decode("utf-8", errors="replace")
        proof = parse_proof_of_work_challenge(html)
        if proof:
            challenge, difficulty, cookie_name, cookie_path = proof
            nonce = solve_proof_of_work_nonce(challenge, difficulty)
            set_proof_of_work_cookie(
                cookie_jar,
                url,
                cookie_name,
                f"{challenge},{nonce}",
                cookie_path,
            )

            response = opener.open(
                Request(url, headers=HTTP_HEADERS),
                timeout=NCBI_TIMEOUT_SECONDS,
            )
            content = response.read()
            content_type = response.headers.get(
                "content-type",
                "",
            ).lower()
            filename = filename_from_headers(
                url,
                response.headers.get("content-disposition", ""),
                index,
            )

    validate_downloaded_content(filename, content_type, content)

    return _write_downloaded_content(output_dir, filename, index, content)


def is_pmc_download_host(url: str) -> bool:
    hostname = (urlparse(url).hostname or "").lower()
    return hostname in {
        "pmc.ncbi.nlm.nih.gov",
        "www.ncbi.nlm.nih.gov",
        "ftp.ncbi.nlm.nih.gov",
    }


def is_retryable_pmc_download_error(exc: Exception) -> bool:
    return classify_pmc_error(exc).retryable


def download_file_once(
    url: str,
    output_dir: Path,
    index: int,
) -> Path:
    try:
        response = requests.get(
            url,
            headers=HTTP_HEADERS,
            timeout=NCBI_TIMEOUT_SECONDS,
        )
        response.raise_for_status()
    except Exception:
        if is_pmc_download_host(url):
            return download_with_proof_of_work(url, output_dir, index)
        raise

    content_type = response.headers.get("content-type", "").lower()
    filename = filename_from_response(url, response, index)
    if (
        "text/html" in content_type
        and Path(filename).suffix.lower()
        in (SUPPORTED_SUPPLEMENT_EXTENSIONS | ARCHIVE_EXTENSIONS)
    ):
        if is_pmc_download_host(url):
            return download_with_proof_of_work(url, output_dir, index)
        raise ValueError(
            f"PMC returned an HTML challenge page instead of {filename}."
        )

    validate_downloaded_content(
        filename,
        content_type,
        response.content,
    )

    return _write_downloaded_content(
        output_dir,
        filename,
        index,
        response.content,
    )


def _attempt_download_file(
    url: str,
    output_dir: Path,
    index: int,
) -> _FileDownloadAttempt:
    attempts = PMC_DOWNLOAD_RETRY_ATTEMPTS if is_pmc_download_host(url) else 1
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        try:
            return _FileDownloadAttempt(
                path=download_file_once(url, output_dir, index),
                attempts=attempt,
            )
        except Exception as exc:
            last_error = exc
            if attempt >= attempts or not is_retryable_pmc_download_error(exc):
                return _FileDownloadAttempt(
                    path=None,
                    attempts=attempt,
                    error=exc,
                )
            time.sleep(PMC_DOWNLOAD_RETRY_BASE_DELAY_SECONDS * attempt)

    assert last_error is not None
    return _FileDownloadAttempt(path=None, attempts=attempts, error=last_error)


def download_file(url: str, output_dir: Path, index: int) -> Path:
    result = _attempt_download_file(url, output_dir, index)
    if result.path is not None:
        return result.path
    assert result.error is not None
    raise result.error


def download_oa_package_files(
    pmcid: str,
    output_dir: Path,
) -> list[Path]:
    package_url = lookup_oa_package_url(pmcid)
    if not package_url:
        return []

    package_path = download_file(package_url, output_dir, 0)
    extracted = extract_supported_files(package_path, output_dir)
    return [
        path
        for path in extracted
        if path.name.lower() != f"{normalize_pmcid(pmcid).lower()}.pdf"
    ]


def validate_local_supplement(path: Path) -> bool:
    """Return whether a local supported supplement is safe to reuse."""
    if not path.is_file() or not is_supported_file(path):
        return False
    try:
        with path.open("rb") as handle:
            prefix = handle.read(4096)
        validate_downloaded_content(path.name, "", prefix)
    except (OSError, ValueError):
        return False
    return True


def _valid_local_supplements(output_dir: Path) -> list[Path]:
    if not output_dir.exists():
        return []
    return sorted(
        path.resolve()
        for path in output_dir.rglob("*")
        if validate_local_supplement(path)
    )


def _match_local_candidate(
    candidate: SupplementCandidate,
    local_paths: list[Path],
    used_paths: set[Path],
    known_paths: Mapping[str, str | Path],
) -> Path | None:
    known = known_paths.get(candidate.source_url)
    if known is not None:
        known_path = Path(known).resolve()
        if known_path not in used_paths and validate_local_supplement(known_path):
            return known_path

    expected = candidate.expected_filename.lower()
    for path in local_paths:
        if path not in used_paths and path.name.lower() == expected:
            return path
    return None


def _paths_from_download(path: Path, output_dir: Path) -> list[Path]:
    if is_archive(path):
        return [
            candidate.resolve()
            for candidate in extract_supported_files(path, output_dir)
            if validate_local_supplement(candidate)
        ]
    if validate_local_supplement(path):
        return [path.resolve()]
    return []


def download_pmc_supplements(
    identifier: str,
    identifier_type: str,
    output_dir: str,
    *,
    xml_text: str | None = None,
    article_html: str | None = None,
    known_paths: Mapping[str, str | Path] | None = None,
) -> SupplementDownloadResult:
    """
    Download PMC supplementary files.

    Partial failures are returned as per-candidate outcomes instead of being
    discarded when another candidate succeeds.
    """
    from cbio_curation_assistant.integrations.pmc.client import pmid_to_pmcid

    if identifier_type == "PMID":
        pmcid = pmid_to_pmcid(identifier)
    elif identifier_type == "PMCID":
        pmcid = normalize_pmcid(identifier)
    else:
        raise ValueError("identifier_type must be 'PMID' or 'PMCID'.")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    diagnostics: list[str] = []
    xml_available = xml_text is not None
    html_available = article_html is not None

    if xml_text is None:
        try:
            xml_text = fetch_pmc_xml(pmcid)
            xml_available = True
        except Exception as exc:
            diagnostics.append(f"PMC XML discovery failed: {exc}")
            xml_text = ""

    if article_html is None:
        try:
            article_html = fetch_pmc_article_html(pmcid)
            html_available = True
        except Exception as exc:
            diagnostics.append(f"PMC HTML discovery failed: {exc}")
            article_html = ""

    candidates = discover_supplement_candidates(
        pmcid,
        xml_text=xml_text or None,
        article_html=article_html or None,
    )
    known = known_paths or {}
    local_paths = _valid_local_supplements(out_dir)
    used_paths: set[Path] = set()
    outcomes_by_url: dict[str, SupplementOutcome] = {}

    for candidate in candidates:
        matched = _match_local_candidate(candidate, local_paths, used_paths, known)
        if matched is None:
            continue
        used_paths.add(matched)
        outcomes_by_url[candidate.source_url] = SupplementOutcome(
            candidate=candidate,
            status="reused",
            paths=(str(matched),),
        )

    missing_candidates = [
        candidate
        for candidate in candidates
        if candidate.source_url not in outcomes_by_url
    ]
    oa_paths: list[Path] = []
    oa_error: Exception | None = None
    if missing_candidates or (not candidates and not local_paths):
        try:
            oa_paths = [
                path.resolve()
                for path in download_oa_package_files(pmcid, out_dir)
                if validate_local_supplement(path)
            ]
        except Exception as exc:
            oa_error = exc

    if oa_paths:
        local_paths = _valid_local_supplements(out_dir)
        oa_path_set = set(oa_paths)
        for candidate in missing_candidates:
            matched = _match_local_candidate(candidate, local_paths, used_paths, known)
            if matched is None:
                continue
            used_paths.add(matched)
            outcomes_by_url[candidate.source_url] = SupplementOutcome(
                candidate=candidate,
                status="downloaded" if matched in oa_path_set else "reused",
                paths=(str(matched),),
                attempts=1 if matched in oa_path_set else 0,
            )

    for index, candidate in enumerate(candidates, start=1):
        if candidate.source_url in outcomes_by_url:
            continue
        attempt = _attempt_download_file(candidate.source_url, out_dir, index)
        if attempt.path is None:
            assert attempt.error is not None
            classification = classify_pmc_error(attempt.error)
            outcomes_by_url[candidate.source_url] = SupplementOutcome(
                candidate=candidate,
                status="failed",
                attempts=attempt.attempts,
                error_category=classification.category,
                error_detail=str(attempt.error),
            )
            continue

        paths = _paths_from_download(attempt.path, out_dir)
        if not paths:
            outcomes_by_url[candidate.source_url] = SupplementOutcome(
                candidate=candidate,
                status="unsupported",
                attempts=attempt.attempts,
                error_category="unsupported_payload",
                error_detail="Downloaded payload contained no supported files.",
            )
            continue
        used_paths.update(paths)
        outcomes_by_url[candidate.source_url] = SupplementOutcome(
            candidate=candidate,
            status="downloaded",
            paths=tuple(str(path) for path in paths),
            attempts=attempt.attempts,
        )

    outcomes = [outcomes_by_url[candidate.source_url] for candidate in candidates]
    for path in oa_paths:
        if path in used_paths:
            continue
        candidate = SupplementCandidate(
            source_url="PMC OA package",
            expected_filename=path.name,
            discovered_from=("oa_package",),
        )
        outcomes.append(
            SupplementOutcome(
                candidate=candidate,
                status="downloaded",
                paths=(str(path),),
                attempts=1,
            )
        )

    if oa_error is not None and any(not outcome.present for outcome in outcomes):
        diagnostics.append(f"PMC OA package failed: {oa_error}")

    return SupplementDownloadResult(
        pmcid=pmcid,
        discovery_complete=xml_available or html_available,
        outcomes=tuple(outcomes),
        diagnostics=tuple(diagnostics),
    )


__all__ = [
    "PMC_DOWNLOAD_RETRY_ATTEMPTS",
    "PMC_DOWNLOAD_RETRY_BASE_DELAY_SECONDS",
    "download_file",
    "download_oa_package_files",
    "download_pmc_supplements",
    "validate_local_supplement",
    "validate_downloaded_content",
]
