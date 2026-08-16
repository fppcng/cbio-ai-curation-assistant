# Minimal MAF Workflow

## Minimal MAF required by Genome Nexus

The Genome Nexus HTTP service requires these columns:
- `Chromosome`
- `Start_Position`
- `End_Position`
- `Reference_Allele`
- `Tumor_Seq_Allele2`
- `Tumor_Sample_Barcode`

Rules:
- Keep one variant per row.
- Match `Tumor_Sample_Barcode` to the final study sample IDs.
- Do not put `NA` in `Reference_Allele`.
- Do not invent protein changes, transcript annotations, dbSNP IDs, Entrez IDs, or other mutation annotations.
- Use an explicit genome build. If it is unknown, stop instead of guessing.

## Additional source mutation columns

The source mutation data may contain mutation-level columns beyond the standard MAF fields required or produced by Genome Nexus.

Preserve an additional source column when:
- it contains row-level information associated with the mutation;
- its values are explicitly provided by the source; and
- the column is not produced or normalized by Genome Nexus.

Rules:
- Preserve every eligible source column in the final `data_mutations.txt`.
- Preserve its original column name, per-row values, and association with the corresponding mutation exactly.
- Do not rename, reinterpret, normalize, or infer values for these source columns.
- Do not include source versions of fields that Genome Nexus produces or normalizes.
- Genome Nexus annotations are authoritative for fields that it produces or normalizes.
- Do not preserve aggregate, sample-level, or study-level information as mutation-row passthrough columns.
- Do not silently drop clinically or analytically meaningful mutation-level source annotations that satisfy these rules.
- Before reporting success, verify the eligible source columns and their values in the final `data_mutations.txt`. If any required column or value cannot be preserved or verified, report the problem and do not claim that the mutation file is ready.

## Germline Mutations
- Preserve source-supported somatic and germline mutation rows. Never silently drop germline rows.
- Set `Mutation_Status` to `Somatic` or `Germline` only when the source supports that classification
- Retain matched-normal identifiers, alleles, and read counts when they are available.
