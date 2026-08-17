---
name: cbio-preliminary-report-generation
description: Use this skill when asked to generate a preliminary report for a study from local paper and other supplementary files.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# Preliminary Study Exploration Report

## When to use
Use this skill when the user asks or you need to generate a cBioPortal preliminary report from local study artifacts that already exist on disk.

## What is a cBioPortal preliminary report
The preliminary report is an exploration of the study publication and its supplementary files. It provides an initial, structured overview of the available source material before detailed cBioPortal curation begins.

## What is the role of the preliminary report
The report is intended to help curators and specialist skills:
  - identify the publication source and supplementary files available for the study;
  - review key study metadata extracted from the publication;
  - locate supplementary tables that may contain clinical or molecular data;
  - prioritize files and sheets for direct inspection;
  - identify likely cBioPortal data types, missing requirements, and potential curation gaps.

The report is an exploration aid, not a final curation result. Its classifications and metadata suggestions are preliminary and must be verified against the original publication and supplementary files. It does not establish that a file can be imported into cBioPortal, does not replace source-level inspection, and does not certify that the resulting study dataset is complete or valid.

The generated PDF is intended for human review. The curation JSON exposes the same exploration results in a structured form.

## Procedure to create the cBioPortal preliminary report
1. Run the package command:
```bash
cbio-curation curation-report \
  --study-id <study_id>
```
2. Use the printed JSON envelope as the source of truth.
3. If the command fails, report `error.message`.
4. On success, verify the files listed in `result.outputs` and report the generated artifacts and warnings.

The package command owns the complete report-generation workflow. Do not reimplement any part of it.
