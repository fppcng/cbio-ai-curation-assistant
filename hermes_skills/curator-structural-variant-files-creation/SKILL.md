---
name: curator-structural-variant-files-creation
description: Create `data_sv.txt` and `meta_sv.txt` structural variant files for a cBioPortal study from local study artifacts that contain real per-sample structural variant or fusion calls.
required_environment_variables:
  - name: CBIO_CURATION_ASSISTANT_HOME
    prompt: Absolute path to the cBioPortal AI Curation Assistant workspace root
---

# Structural Variant File Creation

## When to use
Use this skill when the user asks to generate structural variant or fusion files for a cBioPortal study, or when a full study curation workflow needs `data_sv.txt` and `meta_sv.txt` and the local study artifacts contain source-supported per-sample structural variant calls.

## Required references
Read:
- `references/structural_variant_file_formats.md`

## Comments, notes and annotations in source files
When a source file is an Excel workbook, inspect any cell comments, notes, or annotations that are present. Treat them as potentially important evidence for interpreting sheet structure, column meaning, filters, exclusions, and call semantics.

## Main rules

### Source evidence and study consistency
- Only create `data_sv.txt` and `meta_sv.txt` from real per-sample structural variant or fusion rows present in local tables, spreadsheets, manifests, or reportable study artifacts.
- Do not fabricate structural variant rows from narrative mentions, cohort summaries, pathway diagrams, assay descriptions, or gene-level statements without sample-level calls.
- Do not create empty placeholder files just because structural variants are expected by the study design.
- `Sample_Id` values must match the study clinical sample identifiers when `data_clinical_sample.txt` is available.
- Use one study-level genome build only. Do not mix `GRCh37` and `GRCh38` within the same file.
- Populate required and optional columns only from source-supported values. Do not infer breakpoints, exons, transcript IDs, read counts, frame effect, or event class unless the source supports them.
- Set `SV_Status` only from supported study context or supplementary files. If the source does not support a required status for a row, do not emit that row.
- If the available evidence is insufficient for a valid structural variant file, report the gap explicitly instead of generating a speculative file.

### Comments and custom fields
- Local curation policy: `Comments` must be absent or empty in every `data_sv.txt` row.
- Never serialize source fields, provenance, identifiers, classifications, or key-value pairs into `Comments`.
- Map source values to standard cBioPortal fields whenever possible.
- Otherwise emit each meaningful row-level source field as a separate `<NAMESPACE>.<attribute>` column and declare the namespace in `meta_sv.txt`.
- If a value cannot be mapped safely, report it as unresolved; do not place it in `Comments` and do not silently discard it.

### Source-column coverage and value fidelity
- Before writing `data_sv.txt`, record a `standard`, `custom`, or justified `excluded` decision for every non-empty source column.
- Preserve every meaningful source-supported SV value; use a standard field when available and a namespaced custom field otherwise.
- Do not replace a specific source value, or a value deterministically derivable from source fields, with a generic constant.

### Row identity and deduplication
- Do not collapse rows solely because their genes and breakpoint coordinates match. Treat differences in orientation, source event identifier, connection type, homology, or read support as meaningful unless the source establishes equivalence.
- Deduplicate only with a source-supported criterion. Report the criterion and the source identifiers of every retained and removed row.

### Pitfall: repeated breakpoint headers

- Structural-variant tables frequently contain two physical columns with the same header, such as two columns both named `Breakpoint`, `Position`, `Chromosome`, or `Gene`. Never assume that repeated headers are redundant.
- Preserve physical column identity before constructing row dictionaries; inspect columns by position rather than using duplicate header text as a dictionary key.
- For a two-ended structural-variant record:
  - map the first physical endpoint column to Site1;
  - map the second physical endpoint column to Site2;
  - preserve both original values independently;
  - record the physical source-column identifier used for each endpoint;
  - verify both endpoints against the original source row.
- Do not create Site1 and Site2 from the same dictionary key, fallback value, or
  physical source column unless the source explicitly contains one shared
  endpoint value and documents that interpretation.
- The following conditions MUST fail semantic validation:
  - a source row with different breakpoint values produces identical output
    endpoints;
  - an interchromosomal source event becomes intrachromosomal;
  - the first or second endpoint cannot be traced to its original physical source column;
  - Site1 or Site2 is populated through an unresolved duplicate header;
  - all output events unexpectedly have identical Site1 and Site2 coordinates.
- A repeated gene pair does not justify breakpoint deduplication.

## Workflow
1. Reuse the `workspace_paths.json` supplied by the calling workflow after verifying its supported `schema_version`, successful `status`, matching `result.study_id`, current assistant home, and existing `result.manifests.study`. Run workspace discovery only as a fallback when no valid context was supplied or a cached canonical path fails:
```bash
cbio-curation workspace describe \
  --study-id <study_id>
```
Do not rerun discovery merely because workspace artifacts were created or removed; check their cached canonical paths directly.
2. Use only absolute paths from the supplied or newly discovered workspace context. Do not infer paths from repository layout.
3. Ensure study source artifacts are available by inspecting the cached `result.workspace.source` path and the expected artifact paths directly.
  - If the required publication or supplementary files are missing, use the `cbio-study-download` skill. Keep the existing workspace context unless the study id, assistant home, manifest, or a canonical path changes.
4. Ensure the preliminary report agent JSON exists at the cached `result.artifacts.curation_report_agent` path.
  - If it is missing, use the `cbio-preliminary-report-generation` skill, then verify the file directly at the same cached path.
5. Read the preliminary report agent JSON to identify promising supplementary files.
6. Read candidate supplementary files directly from the discovered source/supplementary paths to determine whether they contain real per-sample rows that satisfy the minimum evidence requirements. Do not make that decision from the preliminary report alone.
7. Determine whether the source contains real per-sample rows that satisfy the minimum evidence requirements. If not, do not create the structural variant files; report that the study does not currently support source-grounded SV curation.
8. Normalize sample identifiers against `data_clinical_sample.txt` under `result.workspace.curated` when that file already exists.
  - Do not silently rewrite sample identifiers to values that cannot be traced back to the source or clinical sample file.
  - If the source uses a trivially different delimiter form (for example `-` in one sheet and `_` in the clinical sample file) and the mapping is one-to-one, normalize it explicitly and report that normalization.
9. Determine the study genome build from the study metadata or the source artifacts before writing `NCBI_Build`.
  - If the source rows would require mixed builds or the build cannot be determined for rows that need it, report the issue instead of guessing.
10. Create `data_sv.txt` under `result.workspace.curated`.
  - Include the required columns for every emitted row.
  - Add optional columns only when they are directly supported by the source data.
11. Create `meta_sv.txt` under `result.workspace.curated` with cBioPortal-compliant structural variant metadata.
  - Use `genetic_alteration_type: STRUCTURAL_VARIANT`
  - Use `datatype: SV`
  - Use `stable_id: structural_variants`
  - Use `show_profile_in_analysis_tab: true`
  - Use `data_filename: data_sv.txt`
  - Set `cancer_study_identifier` to the same value used by the study metadata
  - Use a clear profile name and description such as `Structural variants` and `Structural Variant Data for <study_id>`
12. Review the generated files for consistency before claiming success.
  - Confirm tab-delimited formatting.
  - Confirm required headers are present.
  - Confirm `Sample_Id` values match the study sample universe.
  - Confirm no row relies on unsupported inferred values for required fields.
  - Confirm every non-empty source column has a recorded mapping decision and every meaningful value is preserved in its mapped output field.
  - Reconcile source and output row counts using only documented, source-supported deduplication decisions.
  - Remove or blank obviously invalid pseudo-gene values before writing `Site1_Hugo_Symbol` / `Site2_Hugo_Symbol` (for example numeric placeholders or Excel-mangled non-symbol artifacts) unless you can map them confidently to a real supported gene symbol.

## Output
Report these outcomes using paths derived from `result.workspace.curated`:
- `data_sv.txt` when source-supported structural variant rows were generated
- `meta_sv.txt` when a structural variant profile was generated
- whether the study had sufficient evidence for structural variant curation
- the source-column mapping and any deduplication decisions, including retained and removed source identifiers
- any omitted rows, unsupported columns, study-level assumptions, and remaining validation risks

## Important limits
- Do not confuse structural variant evidence with copy-number, mutation, or expression evidence.
- Do not claim that a fusion panel, assay, or manuscript discussion implies reportable sample-level structural variant calls.
- Do not create `meta_sv.txt` without a corresponding valid `data_sv.txt`.
