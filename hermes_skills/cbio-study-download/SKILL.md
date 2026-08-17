---
name: cbio-study-download
description: Use this skill to download study source artifacts and data from PMC starting from a PMID or PMCID.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# cBioPortal study download

## Workflow ownership
`cbio-curation study-download` owns identifier resolution, workspace setup, fresh download, replacement of the managed source snapshot, and manifest generation. Do not reproduce these steps manually, inspect study directories yourself, or invoke skill-local scripts.

## Core rules
- Invoke `cbio-curation study-download` by default whenever this skill applies.
- Skip the command only when the user explicitly asks not to download, asks to
  keep or use existing files, or states that the download was already done.
- The command always downloads a fresh snapshot and overwrites the managed
  source artifacts. It does not inspect, reuse, or preserve previous source
  files.
- Use the JSON report as the source of truth for status, identifiers, artifacts,
  outcomes, and warnings.
- Use the current `result.study_id` as the only downstream study workspace key.
- Use only paths returned by the command; do not construct workspace paths.
- If the configured workspace is not writable, report the error and stop. Do not use another storage root.

## Procedure
1. Extract the identifier from the user request and determine its type:
  - Use `pmcid` for values prefixed with `PMC` or explicitly described as a PMCID.
  - Use `pmid` for values explicitly described as a PMID or provided as an unlabeled numeric publication identifier.
  - If the wording is conflicting or genuinely ambiguous, ask for
    clarification.
2. Check only the user's wording, without inspecting the filesystem:
  - If the user explicitly asks not to download, asks to keep/use existing
    files, or says the download was already done, do not invoke the command.
    Report that the existing files were left untouched.
  - Otherwise always run:

    ```bash
    cbio-curation study-download \
      --identifier "<identifier_value>" \
      --identifier-type "<pmid|pmcid>"
    ```
3. Parse the JSON printed to stdout. Read command data from `result`, caveats
   from `warnings`, and failure details from `error`.
4. Handle `status` as follows:
  - `error`: report `error.message` and stop unless debugging was requested.
  - `partial_success`: report the available results and surface every warning;
    make clear that the previous managed source snapshot was already replaced.
5. Use the returned `result.study_id` for downstream workflows.

## Reporting
Summarize the JSON report concisely:
- Report the resolved identifier, `result.study_id`, and final status.
- State that the command performed a fresh download and replaced the managed
  source snapshot.
- For XML and article PDF, report presence.
- For discovered supplements, report present versus expected and name any missing files.
- Surface all warnings.
- Mention artifact paths only when useful.
- Do not enumerate successful supplements unless requested.
