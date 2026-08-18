---
name: curator-cbioportal-dataset-generation
description: Generate and validate a complete cBioPortal study dataset from study publications and supplementary files. Use this skill when the user asks to generate a complete cBioPortal dataset.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# When to use
Use when the user asks for a complete cBioPortal dataset starting from a study id.

# cBioPortal Dataset Generation
- This is an orchestration skill. It coordinates the acquisition, extraction, generation, and validation steps required to produce a cBioPortal study dataset.

## Required references and delegated skills
- Read the documentation under `${HERMES_SKILL_DIR}/references` before starting the curation workflow.
- Use delegated skills as the authoritative source for clinical, mutation, structural-variant, and other file types that have a dedicated skill.
- Do not use the generic references to override file-specific delegated skills.
- Read `references/validator-and-clinical-pitfalls.md` before final validation.
- Treat these references as cross-cutting guidance for the complete dataset.
- Follow the delegated skills for detailed, file-specific generation instructions. Each delegated skill is responsible for the interpretation, mapping, transformation, and validation rules associated with the file types it generates.
- For cBioPortal file types that do not have a delegated skill, follow `cBioPortal_Data_Curation_SOP` and `cBioPortal_File_Formats` directly.
- Do not duplicate, replace, or override file-specific instructions from delegated skills unless they conflict with an explicit cBioPortal requirement documented in the references. Report any such conflict instead of resolving it silently.

## Main rules
- Generate the most complete valid study that the available source evidence supports.
- Do not invent missing values, unsupported identifiers, nonexistent molecular modalities, or source relationships that cannot be established from the available evidence.
- If a required cBioPortal file cannot be produced, report the missing evidence or unsupported requirement explicitly instead of fabricating its contents.
- If the source data supports only a partial study, generate the supported files and clearly document the remaining gaps.
- Do not fabricate required fields solely to satisfy the cBioPortal schema or validator.
- Do not claim that the study is complete unless all expected generated files are present, internally consistent, and successfully validated.
- Preserve assumptions, warnings, inferred decisions, validation errors, and unresolved issues throughout the workflow so they can be reported clearly to the user at the end.
- Treat file-generation steps as conditional applicability checks, not unconditional output requirements
- For each file type, use the available source evidence and the delegated skill to determine whether its minimum requirements are satisfied. Generate only supported files and report omitted or unsupported outputs.
- The order of independent file-generation steps is flexible, but respect actual dependencies between outputs and run final validation only after all supported files have been finalized.

## Workspace context policy
- Treat workspace discovery as study initialization, not as a prerequisite to repeat before every delegated step.
- After the first successful workspace discovery, persist a compact `workspace_paths.json` under `result.workspace.reports`. Preserve `schema_version` and `status`, record the current `CBIO_CURATION_ASSISTANT_HOME`, and keep a `result` object containing only `study_id`, `workspace`, `manifests.study`, and canonical paths under `artifacts`. Do not cache `availability`, because artifact existence changes during curation.
- Pass the absolute path of `workspace_paths.json` together with the `study_id` to every delegated skill. Delegated skills must reuse that context instead of rerunning workspace discovery.
- Check whether an artifact currently exists at its cached canonical path when needed. Creating or removing an artifact does not by itself invalidate the cached workspace paths.
- Rerun workspace discovery and replace `workspace_paths.json` only when the cached context is absent or invalid, the requested study or `CBIO_CURATION_ASSISTANT_HOME` changed, the study manifest changed, or a cached canonical path fails.

## Supplementary file filtering
Ignore all supplementary files with extension `.pdf`, `.doc`, or `.docx`.

- Do not open, parse, convert, OCR, summarize, or delegate these files.
- Do not use their contents for curation decisions.
- Exclude them from supplementary completeness and source-column coverage checks.
- They may remain listed in the download manifest, but mark them as intentionally ignored.
- This rule applies only to files inside the supplementary directory; it does not apply to the main
article XML or PDF.
- Continue processing all supported tabular supplementary files, including `.xlsx`, `.xls`, `.csv`,
`.tsv`, and `.txt`.

## Workflow
1. Establish the requested study workspace and run workspace discovery once:
```bash
cbio-curation workspace describe \
  --study-id <study_id>
```
- If workspace discovery fails because the study manifest does not exist, do not infer or create workspace paths manually.
- If the available identifier is a PMID or PMCID, use `cbio-study-download`, take the returned `result.study_id`, and run workspace discovery with that value.
- If no PMID or PMCID is available, report that the workspace cannot be initialized and ask the user for a publication identifier.
2. Persist the stable discovery paths as `result.workspace.reports/workspace_paths.json` according to the workspace context policy. Use only those absolute canonical paths; do not infer paths from repository layout.
3. Read the documentation under `${HERMES_SKILL_DIR}/references` for general understanding of the task, then apply the mandatory tabular-ingestion gate before delegating work on tabular sources.
4. Ensure study source artifacts are available at their cached canonical paths.
  - If source artifacts are missing, use the `cbio-study-download` skill. Keep the existing workspace context unless the download changes the study id, assistant home, manifest, or a canonical path.
5. Ensure the preliminary report agent JSON exists at its cached canonical path.
  - If it is missing, use the `cbio-preliminary-report-generation` skill, then verify the file directly at that path. Do not rerun workspace discovery merely to refresh artifact availability.
6. Before excluding any supplementary file or delegating file-specific generation, perform a lightweight direct scan of every available supplementary artifact.
  - For each tabular file, inspect every non-empty table or worksheet, including its physical column headers and first non-empty data rows.
  - Use this scan to identify clinical, sample, mutation, copy-number, structural-variant, expression, assay, or other potentially curatable content.
  - Do not omit a supplementary file based only on its filename, the preliminary report, or a generic worksheet name. Delegate it to the appropriate file-specific skill whenever its headers or initial rows indicate potentially relevant data.
7. Generate clinical files using the `curator-clinical-files-creation` skill.
8. Generate mutation files using the `curator-mutation-data-file-creation` skill.
9. Generate structural variant files using the `curator-structural-variant-files-creation` skill.
10. Generate gene panel data using the `gene-panel-data-creation` skill.
11. Generate discrete copy number files using the `discrete-copy-number-data-creation` skill.
12. Generate any additional cBioPortal files supported by the available evidence.
  - Use delegated skills when they exist for the file type.
  - Otherwise follow `cBioPortal_Data_Curation_SOP` and `cBioPortal_File_Formats` directly.
13. Save all generated cBioPortal data and metadata files under `result.workspace.curated`.
14. Validate the generated dataset through the installed package CLI:
```bash
cbio-curation validate-study \
  --study-id "<study_id>"
```
  - The command runs the bundled validator in its locked, isolated environment.
  - Interpret validator results carefully: a warning-only run may return a non-zero exit code, so use the validator summary text as well as the exit status.
  - Do not claim successful validation unless the validator output has been reviewed.
  - If environment preparation or validator execution fails, report the blocker explicitly. Do not install validator dependencies into the main project environment or invoke the validator script directly.
15. Report the final outcome to the user.
  - List the generated files.
  - List omitted or unsupported files.
  - List assumptions, warnings, and unresolved issues.
  - Distinguish source-supported values from inferred decisions.
  - Distinguish generated outputs from successfully validated outputs.
  - State clearly whether the study is complete, partial, or invalid.

## Output expectations
- The workflow should produce:
  - a reusable `workspace_paths.json` under `result.workspace.reports`
  - a cBioPortal dataset under `result.workspace.curated`
  - validator artifacts reported by the `validate-study` command
