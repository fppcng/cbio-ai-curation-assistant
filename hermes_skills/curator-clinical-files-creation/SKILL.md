---
name: curator-clinical-files-creation
description: Create cBioPortal clinical data files from study publications, supplementary materials, and other available study artifacts. Use during the curation of a complete cBioPortal study or when the user specifically asks to generate, curate, or update only the clinical data files.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# Workflow
1. Reuse the `workspace_paths.json` supplied by the calling workflow after verifying its supported `schema_version`, successful `status`, matching `result.study_id`, current assistant home, and existing `result.manifests.study`. Run workspace discovery only as a fallback when no valid context was supplied or a cached canonical path fails:
```bash
cbio-curation workspace describe \
  --study-id <study_id>
```
Do not rerun discovery merely because workspace artifacts were created or removed; check their cached canonical paths directly. Use only absolute paths from the supplied or newly discovered workspace context, and do not infer paths from repository layout.
2. Use the workspace paths from that context throughout this workflow.
3. Read the documentation in `references/` to understand the required structure and formatting of cBioPortal clinical data files.
4. Read the preliminary report agent JSON from the cached `result.artifacts.curation_report_agent` path when available. Use it as supporting context, not as a substitute for inspecting the source files directly. If it is not present, generate it with the `cbio-preliminary-report-generation` skill, then verify the file directly at the same cached path.
5. Select the supplementary files that may contain clinical data based on:
  - the preliminary report agent JSON;
  - filenames;
  - file formats;
  - sheet, table, and column names.
6. Read the selected supplementary files directly from the discovered source/supplementary paths to determine their actual contents and whether they support generation of the clinical files. Do not decide that a file can or cannot be used based only on the preliminary report, filenames, or sheet names.
7. When the source is an Excel workbook, inspect any cell comments, notes, or annotations that are present. Treat them as potentially important source context for interpreting headers, values, exclusions, or sheet-level meaning.
8. Follow `references/clinical_dictionary_mapping.md`. In each selected sheet, inspect every non-empty source column and use its header, values, row granularity, annotations, and study context to decide whether it contains patient- or sample-level clinical information. Do not treat every column or every sheet as clinical, but do not omit a potential clinical fact merely because its header is unfamiliar or ambiguous.
9. Create one batch query for every source column determined to be clinically relevant, plus every required or derived output column. Preserve the original header; an optional `search_query` may clarify its meaning but must not propose a cBioPortal header. Run:
```bash
cbio-curation clinical-dictionary search \
  --input "<clinical_dictionary_queries.json>" \
  --limit 5 \
  --output "<result.workspace.reports>/clinical_dictionary_mapping.json" \
  --worklist-output "<result.workspace.reports>/clinical_dictionary_worklist.json" \
  --summary-json
```
Review all candidates in the compact worklist and create `clinical_dictionary_decisions.json` as described in the reference. Choose by meaning, not score alone. Do not print or read the full canonical mapping report merely to make decisions. Standard mappings use the selected dictionary header, metadata, and `attribute_type` placement; otherwise follow the custom-attribute rules below. Apply the decisions without replacing the canonical candidate evidence:
```bash
cbio-curation clinical-dictionary apply-decisions \
  --report "<result.workspace.reports>/clinical_dictionary_mapping.json" \
  --input "<result.workspace.reports>/clinical_dictionary_decisions.json" \
  --summary-json
```
Do not generate the clinical files until the application summary reports `undecided_count: 0`.
10. Generate clinical files under `result.workspace.curated`:
  - `meta_clinical_sample.txt`;
  - `data_clinical_sample.txt`;
  - `meta_clinical_patient.txt`, only when patient-level data is available.
  - `data_clinical_patient.txt`, only when patient-level data is available.
11. Validate the completed report against the generated files:
```bash
cbio-curation clinical-dictionary validate \
  --report "<result.workspace.reports>/clinical_dictionary_mapping.json" \
  --sample-file "<result.workspace.curated>/data_clinical_sample.txt" \
  --patient-file "<result.workspace.curated>/data_clinical_patient.txt" \
  --json
```
Omit `--patient-file` when no patient file exists. Do not finish until validation returns `status: success`.

## Clinical-column decisions
- Every queried clinical field must end with exactly one `standard`, `custom`, or `excluded` decision.
- Do not silently drop a field after determining that it contains clinical information.
- Use a custom STRING attribute when no standard attribute preserves the source meaning. Place it in `patient` when it describes the person, diagnosis, or patient-level clinical course and is invariant across that patient's samples. Place it in `sample` when it describes a tumor, specimen, biopsy, or sample-level analysis, or may vary between samples from the same patient.
- Use `excluded` only as a documented last resort when subsequent inspection shows that the field is administrative noise, duplicates an emitted field without adding information, or cannot be preserved safely even as STRING.
- Do not exclude a clinically meaningful field merely because no standard dictionary term exists or a standard mapping would require undocumented collapse.

## SOMATIC_STATUS Column
- Treat `SOMATIC_STATUS` as a strongly recommended project attribute, although it is not required by the base cBioPortal clinical-file format.
- It indicates whether the tumor sample has a matched normal sample from the same patient.
- Allowed values:
  - `Matched`: a matched normal sample was used for the analysis.
  - `Unmatched`: the tumor was analyzed without a matched normal sample.
- The value should be determined at the sample level using the publication methods, supplementary data, sample manifests, or matched-normal information in the mutation data. It must not be inferred solely from the presence of somatic mutations.
- If it cannot be determined, omit the column rather than fabricating values.
- Continue generating the remaining clinical files, but report the missing status, affected sample IDs, and mark the clinical result as partial.
