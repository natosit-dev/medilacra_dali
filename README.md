# MediLacra DALI

"I don't do drugs. I am drugs." *Salvador Dali*

**Drug Allergy Labeling Investigations**

An open-source research workbench for investigating the relationship between clinical reality, clinical documentation, information quality, and clinical inference.

Part of the MediLacra ecosystem.

## Quick start

With Git and Conda installed:

```bash
git clone https://github.com/natosit-dev/medilacra_dali.git
cd medilacra_dali
conda create -n dali python=3.13 -y
conda activate dali
python -m pip install -r requirements-ui.txt -c constraints.txt
python -m pytest -xq
python -m streamlit run medi_lacra_app.py --server.address 127.0.0.1
```

Open [http://localhost:8501](http://localhost:8501) in your browser. Use synthetic data only. If you already have a suitable Python 3.13 environment, reuse it instead of creating another one.

## What is DALI?

Healthcare information is a representation of reality, not reality itself.

A patient may have a drug allergy that has never been documented. A documented allergy may actually be a nonallergic adverse reaction. A medication order may exist without an administration. An administration may exist without a recorded outcome.

These distinctions matter when clinical information is used to make decisions.

DALI provides an experimental environment in which we can generate synthetic clinical realities, simulate their documentation, deliberately alter the available information, and investigate the consequences.

By holding the underlying clinical reality constant while varying its representation, we can construct controlled experiments involving missing, incomplete, conflicting, duplicated, or inaccurate clinical information.

Drug allergy labeling is the initial research domain.

## Research questions

DALI is designed to support investigations into questions such as:

- What information is available to support a drug allergy label?
- What happens when reaction details or exposure outcomes are missing?
- Can a system distinguish an undocumented outcome from a documented absence of a reaction?
- How does conflicting terminology affect the interpretation of clinical records?
- What happens when a nonallergic adverse reaction is documented as an allergy?
- Does the meaning of clinical information survive transformation into standardized healthcare messages?
- What conclusions can reasonably be drawn from the available information, and what remains unknown?

DALI generates the experimental datasets needed to investigate these questions. It does not currently make clinical recommendations or adjudicate allergy labels.

## How it works

DALI separates three distinct layers of information.

```text
Synthetic Clinical Reality
          |
          v
Clinical Documentation
          |
          v
Experimental Representation
```

Each layer is independently identifiable, inspectable, and preserved.

### 1. Reality — What happened?

The reality generator constructs a synthetic clinical world containing patients, longitudinal encounters, medication exposures, allergy susceptibility, reactions, and outcomes.

These events and relationships exist independently of whether they are subsequently documented.

For example, a synthetic patient may have:

- An underlying drug allergy.
- A medication order and administration.
- An allergic reaction following administration.
- Resolution of that reaction.
- A subsequent exposure without a reaction during a defined observation window.

The generator preserves the relationships between these events.

An absence of reaction during a particular exposure does not automatically resolve the underlying allergy susceptibility.

### 2. Clinical Workflow — What was documented?

DALI generates a separate clinical representation of the synthetic reality.

This includes structured clinical records, medication documentation, allergy labels, coded assertions, timestamps, authorship, and narrative clinical notes.

Documentation has its own identity and provenance. It is not treated as interchangeable with the underlying reality.

The initial documentation dataset serves as a complete-information control within the modeled clinical scope.

### 3. Experiments — What information is available?

The experiment engine takes clinical documentation and applies explicitly configured information transformations.

Supported operations include:

| Operation | Description |
|---|---|
| Attach | Include an existing clinical record |
| Omit record | Withhold an entire record |
| Omit field | Remove a particular piece of information |
| Replace field | Modify a documented assertion |
| Duplicate record | Introduce redundant documentation |
| Add record | Introduce a new clinical assertion |

These operations can be combined into ordered experimental configurations.

The original reality and baseline documentation remain unchanged. Each experiment produces an independently identifiable clinical dataset and a separate record of its transformations.

Clinical notes affected by structured information changes are rendered from the available clinical records, rather than regenerated from hidden reality.

## An example experiment

Consider a synthetic patient with three medication exposures:

| Encounter | Underlying event |
|---|---|
| Encounter 1 | Medication administration followed by an allergic reaction |
| Encounter 2 | Different medication followed by a nonallergic adverse reaction |
| Encounter 3 | Subsequent exposure without a reaction during the modeled observation window |

DALI can generate several representations of this same clinical history.

| Experiment | Available information |
|---|---|
| Control | Complete baseline documentation |
| Missing reaction | Allergy label without reaction details |
| Missing outcome | Administration documented without its outcome |
| Conflicting coding | Inconsistent coded information |
| Duplicate allergy | Redundant allergy documentation |
| Unsupported allergy | Nonallergic reaction documented as an allergy |

The underlying clinical reality is identical across these experiments.

Only the information available to the recipient changes.

This provides a foundation for evaluating how clinical applications, information quality tools, interoperability systems, and clinical reasoning systems respond to differences in available evidence.

## The research workbench

DALI exposes four operator destinations: **Generate dataset**, **Inspect data**, **Research evidence**, and **Utilities**. Choose a workspace and run above the navigation, then choose a view. D.7.2 routes the existing tools without changing their engines; integrated mixed-cohort orchestration follows in D.7.3. See the approved [D.7 workbench plan](docs/CHECKPOINT-D7.md).

### Reality

Generate, inspect, and manage synthetic clinical realities.

- Configurable population generation.
- Controlled longitudinal clinical exercises.
- Patient and encounter exploration.
- Medication exposure and outcome histories.
- Named datasets.
- JSON configuration, import, and export.

### Clinical Workflow

Generate and review clinical documentation derived from a selected reality.

- Deterministic documentation generation.
- Longitudinal clinical chart review.
- Structured clinical record inspection.
- Narrative clinical notes.
- Named clinical datasets.
- Research and clinical-only exports.

### Experiments

Configure information transformations and inspect their effects.

- Preconfigured experimental scenarios.
- Manual mutation configuration.
- Advanced JSON editing.
- Ordered operation preview and approval.
- Side-by-side clinical chart comparison.
- Structured record differences.
- Experimental dataset export and restoration.

### Utilities

Inspect the application, its data, and its research evidence.

- Read-only SQL Viewer.
- Dynamic database schema discovery.
- Editable SQL query examples.
- Reference data inspection.
- Current and historical terminology catalogs.
- Dataset lineage inspection.
- Snapshot and persistence integrity verification.
- Research package inspection.
- Runtime and dependency diagnostics.

Utilities are observational. They do not generate or modify clinical datasets.

## Experimental evidence and provenance

DALI preserves the inputs, outputs, and recorded transformations associated with each experiment.

```text
Reality Dataset
    |
    +-- Clinical Dataset
            |
            +-- Control Experiment
            +-- Missing Reaction Experiment
            +-- Missing Outcome Experiment
            +-- Conflicting Coding Experiment
```

Datasets retain independent identifiers, checksums, source relationships, and applicable software and configuration provenance.

Friendly dataset names are separate from content identity.

Original datasets are preserved when new experimental representations are generated. Historical artifacts can be inspected without regenerating them using newer software.

### Research packages

Research packages provide portable collections of experimental data and supporting evidence.

Depending on the dataset type, these may contain:

- Original synthetic reality.
- Baseline clinical documentation.
- Experimental clinical documentation.
- Experiment configuration.
- Evaluation manifests.
- Structured CSV projections.
- Dataset identifiers and lineage.
- File inventories and SHA-256 checksums.

Research packages can be restored into another local DALI database without regenerating the original synthetic population.

### Clinical-only packages

Clinical-only packages contain the clinical representation intended for consumption by another system, without the underlying reality or experimental evaluation evidence.

This separation allows researchers to preserve knowledge of the experiment while withholding that knowledge from the system being evaluated.

The local DALI database itself is not an access-control or security boundary.

### What verification means

DALI provides artifact integrity checks, dataset lineage checks, persistence checks, and validation of stored mutation evidence.

These checks do not independently establish clinical validity, authenticity, clinical conformance, or the correctness of every historical transformation.

## Clinical scope

The initial implementation deliberately models a small clinical universe.

| Domain | Current scope |
|---|---|
| Medications | Amoxicillin, ibuprofen, acetaminophen |
| Care settings | Outpatient and emergency medicine |
| Patient histories | Single or multiple encounters |
| Allergy susceptibility | Persistent synthetic drug allergy state |
| Exposure events | Medication orders and administrations |
| Reactions | Allergic and nonallergic reactions |
| Outcomes | Allergic reaction, nonallergic reaction, or no reaction within a defined window |
| Documentation | Structured clinical records and narrative notes |
| Terminology | Selected RxNorm, SNOMED CT, LOINC, and UCUM bindings |

The limited scope is intentional. DALI is an experimental research environment, not an attempt to simulate the entire healthcare system.

Generation probabilities and clinical scenarios are synthetic test parameters, not epidemiological estimates or treatment recommendations.

## Getting started

DALI is designed to run locally without external clinical services, API credentials, or cloud infrastructure.

### Requirements

- Git
- Python 3.13
- Conda or another Python environment manager

Development and local validation have primarily been performed using WSL2 and Conda. The direct dependency versions observed in the accepted local regression run are recorded in `constraints.txt`; this is not a complete transitive lockfile.

### Installation

Use the [quick start](#quick-start) above for first-time installation. See the [usage and command-line reference](docs/USAGE.md) for updating an existing checkout and running individual research mechanisms.

### Run the regression suite

```bash
python -m pytest -xq
```

### Launch the application

```bash
python -m streamlit run medi_lacra_app.py --server.address 127.0.0.1
```

Open http://localhost:8501 in your browser.

Internet access is required for cloning and initial dependency installation. Ordinary local workbench use does not require internet access.

### First experiment

1. Open **Reality → Generate**.
2. Select a named workspace (or use Legacy mode for an existing database). Use **Create or register a workspace** in the sidebar to add a named workspace; its DuckDB path is shown as metadata.
3. Generate the default controlled exercise with three patients and three encounters per patient.
4. Inspect their longitudinal histories under **Reality → Explore**.
5. Open **Clinical Workflow → Generate** and create the baseline clinical documentation.
6. Review the generated records under **Clinical Workflow → Chart Review**.
7. Open **Experiments → Configure** and select an experimental preset.
8. Preview and apply the experiment.
9. Use **Experiments → Compare** to examine how the available clinical information has changed.
10. Export the experiment from **Experiments → Datasets**.
11. Use **Utilities** to inspect its lineage, terminology, database records, and package integrity.

The default controlled exercise produces 45 baseline clinical records:

| Record type | Count |
|---|---:|
| Allergy labels | 3 |
| Medication orders | 9 |
| Medication administrations | 9 |
| Reaction records | 6 |
| Exposure outcomes | 9 |
| Clinical notes | 9 |
| **Total** | **45** |

## Technical architecture

DALI is implemented primarily in Python using DuckDB for local persistence and Streamlit for presentation.

It reuses existing MediLacra entity generators, synthetic reference data, scenario routing, and persistence functionality.

| Component | Responsibility |
|---|---|
| Python | Generation, documentation, transformation, validation |
| DuckDB | Local dataset persistence and analytical inspection |
| Streamlit | Research workbench |
| Faker | Synthetic demographic generation |
| JSON | Configuration, canonical snapshots, structured evidence |
| CSV | Analytical data projections |
| ZIP | Portable research and clinical packages |
| pytest | Automated regression testing |

The underlying generation, documentation, mutation, and persistence mechanisms are also accessible through command-line interfaces.

The graphical workbench is not required to execute the core research mechanisms.

## Development status

DALI is under active development.

The initial reality, documentation, and experimental transformation layers have been implemented, along with the four workbench categories.

The December 2, 2026 regression execution at commit `b2263c79859a4b9ceeec71e93d5b77ceb5d99a49` completed successfully:

- 91 automated tests passed.
- Python 3.13.18.
- DuckDB 2.0.1.
- Streamlit 1.67.0.

Controlled information mutations and portable experiment restoration have also been demonstrated through local execution and examination of exported artifacts.

### Roadmap

| Checkpoint | Scope | Status |
|---|---|---|
| A | Clinical documentation generation | Implemented |
| B | Experimental transformations and research workbench | Accepted |
| C | Controlled clinical scenario completion | Accepted engineering baseline |
| D | FHIR R4 transformation and local HAPI readback | D.4–D.6 accepted engineering baseline |\n| D.7 | Integrated dataset workbench, named runs and operator navigation | Implementation underway; not accepted |
| E | Reproducible 100-patient research dataset and handoff | Planned |

Current capabilities include saved FHIR R4 transaction Bundles, Matchbox transformation evidence, local HAPI submission/readback and independently verified D.4–D.6 corpus runs. The integrated population export and final 100-patient deliverable remain future work; see [D.7](docs/CHECKPOINT-D7.md) and the [implementation log](docs/D7-IMPLEMENTATION-LOG.md).

Subsequent research may incorporate PIQI assessment, CQL, SMART on FHIR, clinical reconciliation applications, and other downstream evaluation mechanisms.

These are not part of the current implementation.

See [the build plan](docs/BUILD-PLAN.md) for detailed scope, decisions, and implementation checkpoints.

## Relationship to MediLacra

MediLacra is a collection of experimental healthcare data generation, interoperability, and information quality tools.

DALI extends this work into controlled clinical information experimentation.

Its relationship to the wider ecosystem can be understood as:

| Project | Research concern |
|---|---|
| MediLacra | Synthetic healthcare reality and data generation |
| MediLacra DALI | Clinical documentation and controlled information variation |
| MediLacra FHIR Engine | Healthcare information representation and exchange |
| PIQITT | Information quality assessment and semantic preservation |

DALI builds on the principle that healthcare information should be evaluated not merely as a syntactically valid message, but as a representation of events, relationships, and assertions about reality.

## Limitations

- All generated patient information is synthetic.
- Clinical scenarios are bounded and are not clinically representative populations.
- Generation from identical configurations is not yet fully deterministic; preserved snapshots provide reproducible experimental inputs.
- Terminology bindings are intentionally limited, and external release versions are not yet pinned.
- The documentation model does not simulate the complete lifecycle of a clinical chart.
- DALI can construct FHIR R4 transaction Bundles and verify selected local Matchbox/HAPI behavior; it does not provide an implemented clinical assessment or CDS engine.
- Integrity verification is not equivalent to clinical validity.
- The application is a trusted local research workbench, not a production or multi-tenant clinical system.

Do not load real patient information or clinical credentials into DALI.

## License

GNU Affero General Public License v3.0.

DALI incorporates existing MediLacra functionality. The original imported source and its provenance are preserved in the repository history and documented in the [baseline manifest](docs/baseline-manifest.json).

## Repository

https://github.com/natosit-dev/medilacra_dali
