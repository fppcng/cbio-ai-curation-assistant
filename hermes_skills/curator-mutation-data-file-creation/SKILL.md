---
name: curator-mutation-data-file-creation
description: Create `data_mutations.txt` and `meta_mutations.txt` for a cBioPortal study.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
  - name: GENOME_NEXUS_HTTP_URL
    prompt: Base URL of the pre-started Genome Nexus HTTP service
---

# Mutation Data File Creation
Use this skill when the user wants `data_mutations.txt` and `meta_mutations.txt` generated from local mutation tables that are not already a complete cBioPortal MAF.

## Required references
Read:
- `references/minimal-maf-workflow.md`
- `references/mutation-sanity-checks.md`
- `references/mutation_data_SOP.md`
- `references/mutations_data_file_formats.md`

## Main rules
- Only create `data_mutations.txt` from real per-sample variant rows with genomic coordinates and alleles.
- Do not create `data_mutations.txt` from sources that do not provide sample-level, row-level mutation calls with sufficient information to identify the genomic variant. In particular, do not create mutation data from:
  - narrative descriptions alone
  - gene-level mutation summaries or frequencies
  - mutation counts without individual variant records
  - clinical or sequencing availability flags
  - pathway, drug-response, enrichment, or association results
Such information may support study interpretation, but it must not be converted into mutation calls.
- Genome Nexus is authoritative for mutation annotation fields that it produces or normalizes.
- Source-supported mutation-level columns that are not produced or normalized by Genome Nexus must be present in the final `data_mutations.txt` with their original column names and per-row values.
- Before reporting success, verify that every such source column and value remains associated with the same mutation row in the final `data_mutations.txt`. Do not claim that the file is ready if any required source column or value was lost or changed.

## Workflow

1. Reuse the `workspace_paths.json` supplied by the calling workflow after verifying its supported `schema_version`, successful `status`, matching `result.study_id`, current assistant home, and existing `result.manifests.study`. Run workspace discovery only as a fallback when no valid context was supplied or a cached canonical path fails:
```bash
cbio-curation workspace describe \
  --study-id <study_id>
```
Do not rerun discovery merely because workspace artifacts were created or removed; check their cached canonical paths directly. Use only absolute paths from the supplied or newly discovered workspace context. The curated study directory is `result.workspace.curated` in that context.

2. Confirm the explicit reference build (`GRCh37` or `GRCh38`) and normalize source sample IDs against the study clinical sample file under `result.workspace.curated` before writing mutation rows.

3. Create `minimal_mutations.maf` under `result.workspace.curated` following the instructions in `references/minimal-maf-workflow.md`.

4. Annotate `minimal_mutations.maf` using Genome Nexus through the installed package CLI:
```bash
cbio-curation genome-nexus \
  "<study_id>" <GRCh37|GRCh38>
```
The command sends the request to the pre-started Genome Nexus HTTP service at `GENOME_NEXUS_HTTP_URL`. You must not invoke Java or Docker directly and must not clone or rebuild Genome Nexus as part of an individual study workflow.

5. Inspect the Genome Nexus JSON envelope. On `success`, use the canonical paths in `result.input_file`, `result.output_file`, `result.error_report`, and `result.log_file`. On `partial_success`, inspect the candidate paths under `result` and do not treat them as canonical outputs.

6. Apply the mutation sanity checks from `references/mutation-sanity-checks.md` before claiming the file is ready.

7. Create `meta_mutations.txt` in the cached curated study directory, alongside `data_mutations.txt`, using the metadata instructions in `references/mutations_data_file_formats.md`. This file is created separately and is not returned by the Genome Nexus command. Verify that it exists before reporting success.

## Output
For a successful run, report:
- `minimal_mutations.maf` from `result.input_file` in the Genome Nexus response
- `data_mutations.txt` from `result.output_file` in the Genome Nexus response
- `annotations_errors.txt` from `result.error_report` in the Genome Nexus response
- `genome_nexus.log` from `result.log_file` in the Genome Nexus response
- `meta_mutations.txt` from `result.workspace.curated` in the workspace context
- any failed or partial Genome Nexus annotations
- any remaining mutation-specific warnings
- separate somatic, germline, and unclassified mutation counts
- any unresolved germline public-release concern
