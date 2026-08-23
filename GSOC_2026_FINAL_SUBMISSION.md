# GSoC 2026 Final Submission

<table align="center">
  <tr>
    <td align="center">
      <img src="docs/GSoC-Horizontal.svg" alt="Google Summer of Code" height="44">
      &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;
      <img src="docs/cBioportalLogo2024.png" alt="cBioPortal" height="44">
      <br><br>
      <b>cBioPortal AI Curation Assistant</b>
      <br>
      Google Summer of Code 2026 with <a href="https://www.cbioportal.org/">cBioPortal</a>.
      <br><br>
      <a href="README.md"><b>Back to the project README</b></a>
    </td>
  </tr>
</table>

## Background

cBioPortal relies on a structured curation workflow to transform heterogeneous cancer study datasets into standardized formats for ingestion into the portal. However, a significant portion of the curation process still depends on manual interpretation of file format specifications and Standard Operating Procedures (SOPs).

Supplemental data files, including clinical attributes, timeline events, mutations, and other genomic events, often arrive in inconsistent formats and require extensive manual reformatting by curators before they can be validated and loaded into cBioPortal. New curators face a steep learning curve, often taking weeks to months to become proficient, while experienced curators frequently consult prior studies and documentation to resolve formatting inconsistencies and edge cases.

## Project summary

This project develops an AI curation assistant that takes a published cancer study and its supplementary material and transforms them into a validated cBioPortal study. The assistant is an AI agent, currently [Hermes](https://github.com/NousResearch/hermes-agent), equipped with a set of domain-specific curation skills, one per component of a cBioPortal dataset, that guide it through the curation process while leaving it responsible for interpreting the study materials and deciding how to proceed.

Everything that does not require interpretation is handled by deterministic Python tooling that the skills orchestrate: downloading study artifacts, querying the clinical dictionary and OncoTree, annotating mutations, and validating the generated dataset. This keeps the agent's reasoning focused on the parts of the task that require understanding the study and its supplementary files.

## Goals

The project was organized around the following requirements:

1. **Study acquisition**
Retrieve a study and all of its supplementary material from a public identifier, and organize it in a reproducible workspace with a manifest of what was downloaded.
2. **Study exploration**
Produce a preliminary report describing the publication and the content of its supplementary files, so that curation starts from an explicit picture of the available evidence.
3. **Skill-based curation**
Encode cBioPortal curation knowledge as one skill per dataset component, covering clinical, mutation, structural variant, discrete copy number, and gene panel data, plus OncoTree mapping, coordinated by an orchestration skill that produces a complete study.
4. **Deterministic tooling**
Implement every operation that does not require interpretation once, as reusable code exposed through a single stable command line interface, and reuse it across all skills instead of reimplementing it per workflow.
5. **Validation**
Validate the generated dataset with the official cBioPortal validator as part of the curation workflow, and report unresolved issues explicitly rather than fabricating data to satisfy the schema.
6. **Reproducible deployment and curator access**
Ship the assistant, its tools, and its services as a one-command deployment, usable from a terminal interface and from Slack.

## What was built

### Curation skills

The curation workflow is expressed as a set of skills under `hermes_skills/`.
Each skill owns one part of a cBioPortal dataset and is the authoritative source of the rules for that part.

| Skill | Responsibility |
| --- | --- |
| `curator-cbioportal-dataset-generation` | Orchestrate a complete study curation, delegate to the file-specific skills, and run final validation. |
| `cbio-study-download` | Resolve a PMID or PMCID, download the article and its supplementary files from PMC, and set up the study workspace. |
| `cbio-preliminary-report-generation` | Produce a preliminary exploration report of the study artifacts available on disk. |
| `curator-clinical-files-creation` | Create the clinical patient and sample files and their metadata. |
| `curator-mutation-data-file-creation` | Create `data_mutations.txt` and `meta_mutations.txt` from source mutation tables. |
| `curator-structural-variant-files-creation` | Create `data_sv.txt` and `meta_sv.txt` from source-supported fusion or structural variant calls. |
| `discrete-copy-number-data-creation` | Create discrete copy-number files in `DISCRETE` or `DISCRETE_LONG` format. |
| `gene-panel-data-creation` | Create gene panel definitions and the gene panel matrix. |
| `curator-oncotree-consultation` | Map source disease labels to OncoTree terminology. |

### Deterministic tooling

The shared Python package `cbio_curation_assistant/` exposes the deterministic operations behind a single stable CLI, `cbio-curation`, so skills use commands instead of reimplementing logic.

| Command | Purpose |
| --- | --- |
| `study-download` | Identifier resolution, PMC download, workspace setup, and manifest generation. |
| `workspace` | Workspace discovery and canonical paths for a study, reused as context by every delegated skill. |
| `clinical-dictionary` | Search and apply cBioPortal clinical attribute definitions for source columns. |
| `oncotree-search` | Query a packaged OncoTree snapshot. |
| `genome-nexus` | Re-annotate mutations through a dedicated Genome Nexus service. |
| `curation-report` | Build the preliminary study report, including a PDF rendering. |
| `validate-study` | Run the bundled cBioPortal core validator against the generated dataset. |

Supporting modules cover PMC access, supplementary file readers for Excel, CSV, TSV, Word, and PDF sources, publication metadata extraction, clinical attribute mapping, and report generation.
Reference data for OncoTree and for the clinical dictionary is packaged as versioned snapshots with provenance, so curation does not depend on a remote service being reachable at curation time.
The package is covered by a test suite under `tests/`.

### Deployment

The repository ships a Docker Compose deployment that starts the whole assistant with one command.
It includes the Hermes agent with the curation skills installed, the shared package and its CLI, the bundled cBioPortal validator in an isolated runtime, and a dedicated Genome Nexus sidecar used for mutation annotation.

The deployment is configured entirely from `.env`.
The LLM provider, model, base URL, and API mode are applied to the Hermes configuration at container start, so switching provider or model requires only recreating the container and never a rebuild.
Study data is bind-mounted so that generated cBioPortal files stay directly accessible on the host, while Hermes state lives in a persistent volume.

Curators can drive the assistant from the Hermes terminal UI or from Slack.
Slack setup is fully described in the README, including the app manifest, tokens, user allow list, and the scope pitfalls observed in practice.

## Repository map

| Path | Contents |
| --- | --- |
| `hermes_skills/` | The curation skills and their reference documentation. |
| `cbio_curation_assistant/` | The shared Python package and the `cbio-curation` CLI. |
| `cbioportal_core_validator/` | Isolated runtime for the bundled cBioPortal core validator. |
| `services/genome_nexus/` | The Genome Nexus sidecar used for mutation annotation. |
| `tests/` | Test suite for the shared package. |
| `compose.yaml`, `Dockerfile`, `bootstrap-hermes-config.sh` | The reproducible deployment. |
| `slack-manifest.json` | Slack app manifest with the scopes required by Hermes, useful for setting up the Slack app. |
| `README.md` | Installation, configuration, usage, and troubleshooting. |

## Getting started

Follow the [README](README.md) for the full setup.

## Acknowledgements

Thanks to the cBioPortal team and to Google Summer of Code for the opportunity to work on this project.

Thanks to my mentors Ramya Madupuri, Anusha Satrava and Augustin Luna for the invaluable support and guidance they gave me during the whole GSoC experience. 