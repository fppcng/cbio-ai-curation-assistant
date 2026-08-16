---
name: abstractor-study-download
description: Use this skill when asked to download or reuse local study source artifacts from PMC using a PMID or PMCID, without redownloading files that already exist.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# cBioPortal study download

## When to use
Use this skill when the user asks to download study artifacts for a paper identified by PMID or PMCID.

## Core rules
- Treat the returned `result.study_id` as the only stable handoff to downstream steps.
- Use the download report JSON printed by the package command as the source of truth for status, resolved identifiers, artifacts, warnings, and reuse details.
- After a successful or partial download, use `cbio-curation workspace describe --study-id <study_id>` when you need canonical workspace paths.
- Do not infer workspace paths from repository layout or construct them manually in agent reasoning.
- Use `CBIO_CURATION_ASSISTANT_HOME` exactly as inherited from the environment. Never assign or override it in a command invocation.
- If the configured study workspace is not writable, report the configuration error and stop. Do not fall back to another storage root.

## Procedure
1. Run the installed package CLI:
```bash
cbio-curation study-download \
  --identifier "<identifier_value>" \
  --identifier-type "<pmid|pmcid>"
```
2. Parse the JSON envelope printed by `study-download`; it is the deterministic download report. Command data is under `result`, warnings are under `warnings`, and error details are under `error`.
3. If the report has `status: error`, surface `error.message` and stop unless the user asks for debugging.
4. If the report has `status: partial_success`, surface the warnings explicitly instead of claiming a full download.
5. If you need canonical workspace paths for follow-up inspection, run discovery using the returned `result.study_id`:
```bash
cbio-curation workspace describe \
  --study-id <study_id>
```
6. Use the workspace discovery envelope under `result` only for paths; use the download report for what was downloaded, reused, missing, or warned.

## What the package workflow owns
The `cbio-curation study-download` workflow deterministically handles:
- PMID/PMCID normalization and PMID-to-PMCID resolution
- canonical storage-root resolution from `CBIO_CURATION_ASSISTANT_HOME`
- workspace initialization through the shared workspace module
- reuse of existing source artifacts when present locally
- XML download
- supplementary download
- article PDF attempt when available
- deterministic download report JSON generation and persistence
- printing the deterministic download report JSON to stdout
- structured error payloads for deterministic agent recovery

The skill does not implement the workflow and must not invoke a skill-local
script. Do not restate those implementation details in agent reasoning unless
they are directly relevant to a failure or debugging step.

## Reporting requirements
Base the user-facing summary on the deterministic download report printed by the package command:
- `result.resolved_identifier` for the input identifier, normalized identifier, PMID, and PMCID.
- `result.study_id` for the stable downstream handoff.
- `status` for whether the run succeeded or partially succeeded. Reuse is a successful result, not a separate status.
- `result.artifact_details.xml`, `result.artifact_details.article_pdf`, and `result.artifact_details.supplementary` for artifact presence, absolute paths, counts, and reuse flags.
- `result.artifact_details.supplementary.expected_count`, `present_count`,
  `missing_count`, and `complete` for supplement completeness. Always report
  present versus expected when supplements were discovered.
- `result.artifact_details.supplementary.failures` for the names, categories,
  and attempt counts of missing supplements. Name failed files explicitly.
- `result.reused` for whether XML, supplementary files, and article PDF were reused.
- `warnings` for any caveats; if empty, say no warnings were reported.
- Workspace paths only from `workspace describe`, when path reporting is necessary.

The CLI result is intentionally compact. Full per-candidate source URLs, paths,
and error details are persisted in `result.download_manifest`. Read that file
only when the user requests diagnostics or the compact failure summary is not
enough. Do not enumerate every successful supplement unless the user asks.

## Important limits
- Do not claim success for files that are not present on disk.
- Do not let a study workspace key from an earlier run leak into the current reply.
- `study_id_suggestion` is metadata, not the storage folder key.
