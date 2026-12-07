# Checkpoint D.7 — Integrated workbench

Version 1.0 | 2026-12-06 | Owner-approved product decisions; implementation not started.

## Purpose

Make the existing apparatus understandable and operable by its owner and collaborators. Inspired by Disco Inferno: a dataset-oriented control panel with explicit stages, scenario descriptions (Virgil), and inspectable outputs. Organize the machinery before adding more. Reuse before writing; no second source of truth; thin Streamlit client over ordinary Python functions. Keep CLI access.

Reality is not documentation; documentation is not attachment; attachment is not permitted projection; FHIR representation is not persisted receiver state; independent evidence is not clinical data. Custom Python generates documentation from synthetic reality and prepares permitted source data. Matchbox executes HL7 maps; Python coordinates and assembles transactions. HAPI JPA/PostgreSQL receives and persists FHIR. Preserve source omissions and the distinction between native, residual and introduced information.

## Baseline and acceptance closeout

PR #29 merged to main at `ddb0d51e3ad6d31dec337fecf02bf1a474fff872`, tree `e89095e8e6c0625520b496a4bbac67472b0361a1`, identical to accepted D.6 implementation commit `2c496554a8f4b3c4f59420f44eeead66ac298637`. [Post-merge regression 47673182761](https://github.com/natosit-dev/medilacra_dali/actions/runs/47673182761) verified completed/success on 2026-12-06. D.0–D.3 accepted feasibility, generic transformation, context and clinical mappings.

- D.4: C01 14 resources/12 types, 105 transaction assertions, 37 resolved reference instances. Canonical repeat payload identical; strict/workflow differ by exactly five configured defaults (MedicationRequest.intent, MedicationAdministration.status, two Observation.status values, DocumentReference.status). Workflow no structural errors; strict five required-element failures. Manual UI/archives accepted per owner handoff. [CI 47594204538](https://github.com/natosit-dev/medilacra_dali/actions/runs/47594204538).
- D.5: 32/32 scenarios across 10 underlying histories, 732 source assertions, 495 FHIR resource instances, 3,911 independent information checks, 3,798 envelope checks, 1,388 references; all 32 archives verified, nine deliberate negative controls passed. 30 workflow Bundles structurally valid; C03.05 and C06.13 expected invalid. Full corpus reproduced locally per handoff. [CI 47634672354](https://github.com/natosit-dev/medilacra_dali/actions/runs/47634672354).
- D.6: 30/30 eligible submissions, two invalid transactions and strict C01 blocked; 462 submitted instances, 404 distinct persisted resources, 3,647 independent readback assertions, 404 resources recovered and compared after container recreation with retained volume. Local/CI matched; standard regression 243 passed, six live suites separately exercised. [CI 47639081299](https://github.com/natosit-dev/medilacra_dali/actions/runs/47639081299), evidence artifact 15983078332.
- D.6 manual acceptance: extra C01 attachment added 12 resources (Organization and Location reused), inventory 404 -> 416. Same saved transaction resubmitted 5m51s later: all 14 entries 200 OK, no added resources, versions remained 1, contents/lastUpdated unchanged, distinct submission execution records. Initial ID `3114bfd9-5c9d-4038-97fa-d2450d967ecd`; repeat ID `61f85bd3-f65d-4279-8400-00bc16f85c59`; both Bundle SHA-256 `41c93297910e9ca95eb1b17d6c8ecac2307fb04d84c79520d16460047f910412`.

D.4–D.6 engineering acceptance complete. Local/manual facts recorded from owner handoff, not a fresh execution in this planning turn. Historical checkpoint documents may still say pending; retain their history and use this dated closeout. Clinical collaborator validation, authoritative terminology, arbitrary-consumer interpretation, production readiness remain distinct/unestablished.

## Owner-approved design (2026-12-06)

Raw UI requirements:
> instead of the duckdb location specified as free text on the sidebar, it should be a named workspace. The DB location should be metadata displayed below along with the other info.

> Inspired by Disco Inferno. End goal is to create a data set with FHIR bundles, JSON resources, any other relevant evidence in a ZIP. Should be able to specify the cohort size, scenarios to include + count of each, each scenario should have a clear definition from a Virgil like description widget, the 100 patient cohort we're building should be the default setting. From the default settings, there should be buttons to do the following:
> Create a new workspace/db
> Generate a synthetic reality
> From that synthetic reality, create clinical workflow documentation
> From the clinical documentation, create attachment(s) to submit to matchbox
> Submit to matchbox and receive the FHIR data
> Submit the FHIR data to HAPI and see validation results
> Export everything to a ZIP

> I think each workspace should be able to have multiple runs? All the configs should be metadata for each run. So you could have the same synthetic reality, change the configs, and have a separate run in the same workspace?

Owner agreed configurable patient count, differentiated HAPI outcomes, separate clinical/research ZIPs, and approved all twelve defaults below. The multiple-run clarification supersedes a single active mutable experiment.

| ID | Decision |
|---|---|
| D.7-01 | Named workspace folder containing DuckDB, configuration and artifacts; register existing locations without destructive migration. |
| D.7-02 | Versioned JSON cohort presets; eventual agreed 100-patient cohort default. Until allocation agreed, label development preset as such. |
| D.7-03 | Explicit integer counts by scenario; sum must equal target patient count; zero excludes. |
| D.7-04 | Distinct patients and bounded clinical variation per scenario, not merely changed IDs. |
| D.7-05 | Configurable seed recorded with effective configuration/executions; saved reality provides exact reuse. Current seed does not control all inherited randomness. |
| D.7-06 | Workflow mapping policy default; strict available. Existing receiver eligibility restrictions remain. |
| D.7-07 | Multiple runs per workspace; retain historical configurations/results and previous execution attempts; reuse upstream datasets by exact ID. |
| D.7-08 | Continue processing independent patients where possible; report individual failures. |
| D.7-09 | Explicit local synthetic-data HAPI receiver selection; distinguish cohorts and never automatically clear a receiver. |
| D.7-10 | Valid clinical Bundles by default; invalid experimental payloads retained in research evidence; account for exclusions. |
| D.7-11 | Clinical export can occur before HAPI submission; manifest records completed stages. |
| D.7-12 | Keep detailed existing tools accessible under secondary navigation. |

### Workspace -> run -> stage -> artifact

A workspace contains multiple experimental runs and may contain multiple persisted realities. A run references its selected inputs/outputs; multiple runs can share a reality, documentation or attachment when appropriate. Create or fork a run with editable draft configuration; retain exact effective configuration snapshots once executed. Configuration change after execution creates a new run, not an overwrite. Retrying a stage records a new attempt. Selecting a historical run restores its exact configuration and outputs, never silently substitutes latest. Stage-level IDs and immutable artifacts remain authoritative.

Proposed simplest storage: workspace.json, existing DuckDB, runs/<run-id>/manifest.json and configuration snapshots, existing transformation evidence directories, exports. Derived index/discovery over manifests and existing IDs/checksums, no new database or service. Support multiple evidence roots and legacy DB locations. Don't duplicate clinical data or build a generic workflow framework.

## Four navigation destinations — source inventory

Reviewed actual Streamlit source at baseline main. Existing five categories have 21 second-level views. Split mixed pages into small reusable components only as needed, preserve behavior and tests.

| Existing view | Destination |
|---|---|
| Reality / Generate | Generate dataset |
| Reality / Explore | Inspect data |
| Reality / Datasets | Generate / Inspect / Utilities |
| Clinical Workflow / Generate | Generate dataset |
| Clinical Workflow / Chart Review | Inspect data |
| Clinical Workflow / Datasets | Generate / Inspect / Research |
| Experiments / Configure | Generate dataset |
| Experiments / Compare | Research evidence |
| Experiments / Datasets | Generate / Research / Utilities |
| Experiments / Scenarios | Generate / Research |
| Transformation / Artifacts | Utilities |
| Transformation / Configuration | Utilities |
| Transformation / Execute | Utilities |
| Transformation / Executions | Research evidence |
| Transformation / Clinical context | Inspect / Research / Utilities |
| Transformation / Clinical mappings | Inspect / Research / Utilities |
| Transformation / Patient transaction | Generate / Inspect / Research |
| Transformation / Local HAPI receiver | Generate / Inspect / Research |
| Utilities / SQL Viewer | Utilities |
| Utilities / Reference Data | Utilities |
| Utilities / Inspection | Research / Utilities |

### Generate dataset — control panel
- Sidebar DB path -> named workspace/run selection; path and creation metadata displayed below.
- Reuse reality generator controls (count, cutoff, encounter/history range, seed, probability controls, advanced JSON, fixtures, population preview, saved reality selection), documentation version/profile and naming, scenario catalog, mutation presets/editor/preview/apply, workflow/strict selection, transaction build and explicit HAPI submit, existing export functions.
- Primary sequence: create workspace; generate/select reality; generate documentation; create attachments; transform with Matchbox; submit to HAPI; export. Each step shows actual status, count, output and error. Virgil reads existing scenario catalog/expectations rather than maintaining a second clinical catalog. Advanced controls remain reachable.
- Source: medi_lacra_app.py, reality_workbench.py, documentation/clinical_workspace.py, documentation/experiment_workspace.py, documentation/scenario_workspace.py, dali_fhir/transaction_workspace.py, dali_fhir/hapi_workspace.py.

### Inspect data — open the chassis
- Reuse population/encounter/exposure explorer, demographics/susceptibility, orders, administrations, reactions, outcomes; raw JSON/CSV; clinical chart, notes, structured record/JSON; attachment chart; logical context/clinical projection; FHIR resource/Bundle viewers; saved retrieved resources.
- Shared run/patient selection across reality, documentation, attachment, logical projection, FHIR and persisted FHIR. Mark historical readback versus live receiver state.
- Reuse documentation/chart_ui.py chart_review() for baseline and attachment; reality_workbench.py; dali_fhir/{context,clinical,transaction,hapi}_workspace.py.

### Research evidence — establish what happened
- Reuse baseline/attachment comparisons, filters, exact before/after records, mutation logs, independent scenario expectations, source provenance, transformation execution browser/diffs/replay, validation reports, reference checks, canonical payload comparison, HAPI receipts/counts/HTTP/readback, lineage verifier.
- Expose existing D.5/D.6 corpus reports and independent decoder, native/residual/introduced paths/values (overlapping counts, not a percentage); historical submission browser, strict/workflow comparison; differentiate experimental success, structural validity, eligibility, acceptance and readback. No composite score.
- Source: documentation/{experiment_workspace,scenario_workspace,expected_contents}.py; dali_fhir/{workspace,corpus,corpus_verification,hapi_lab,transaction_workspace,hapi_workspace}.py; utilities_workspace.py.

### Utilities — mechanic's toolbox
- Retain SQL Viewer (read-only SELECT, external access disabled), schema/examples/results/CSV, reference and terminology catalogs, provenance, package inspector, runtime diagnostics, service configuration/metadata checks, import/restore, FHIR mapping lab (versioned artifacts, JSON editor, configuration, seed/custom source, dependency registration, context-only and clinical-only transformations).
- Source: utilities_workspace.py, workbench.py, dali_fhir/workspace.py, documentation/clinical_workspace.py and experiment_workspace.py.

## Implementation checkpoints

### D.7.0 — baseline and decisions
This document records accepted baseline, decisions and UI inventory. Preserve historical ledgers. Reconcile README/USAGE/BUILD-PLAN with current functionality; don't rewrite historical acceptance. Glossary PR #31 and deferred clinical evidence PR #30 are separate documentation PRs; verify their merge status and target branches. Record ongoing decision and implementation log.

### D.7.1 — named workspaces and runs
Reuse existing DuckDB dataset/clinical/experiment registries and provenance. Add lightweight workspace discovery, run manifests and configuration snapshots; create/open/fork runs; bind stage execution IDs, artifact paths/digests and exports; recover after restart. Legacy DB/evidence roots accessible without move/delete.
Acceptance: two runs reference identical saved reality with different attachment configs, retained outputs and independent attempts. Restart selection works. No duplicate authoritative storage.

### D.7.2 — four destinations
Reorganize existing pages into Generate dataset, Inspect data, Research evidence, Utilities. First preserve functionality using existing components; extract small helpers where necessary. Common workspace/run context. Adapt existing Streamlit AppTest/navigation tests; retain CLI.
Acceptance: all 21 views accounted for, no functionality lost, offline regression passes.

### D.7.3 — dataset generator
Use existing scenario catalog, generators, attachment configs, transaction builder and HAPI client. Add cohort allocation JSON and ordinary Python stage orchestration with explicit buttons, per-patient status/progress/failure results, saved effective settings. Keep UI thin. Virgil explains scenarios from existing source.
Most significant new mechanism: connect controlled fixed fixtures to configurable population generation. Parameterize clinical histories for distinct patient identities and bounded variation preserving defining scenario properties; don't merely clone fixed fixtures with new IDs. Existing seed incomplete; use persisted snapshots for exact reuse. Do not quietly weaken independent contracts; test scenario-aware expectations and isolation. Development mixed cohort first, not final 100.
Acceptance: small mixed cohort across pipeline, allocations/identity/clinical assertions verified, independent failure handling and correct lineage.

### D.7.4 — integrated inspection
Reuse chart_review(), explorer, projection and transaction viewers. Share patient/run context. Add historical HAPI readback selection and basic local resource list/search/retrieve explorer (read-only). Bulk export optional investigation, not required for package generation.
Acceptance: select one patient and inspect all six available layers without copying IDs or rerunning anything; distinguish unavailable and intentionally absent.

### D.7.5 — research evidence
Reuse comparison/verification functions and immutable records. Present source checks, transformation execution, validation, information preservation, eligibility, HAPI acceptance, independent readback separately; expose corpus CLI reports and past submissions; compare strict/workflow on matched inputs. Missing/corrupt or inconsistent records reported, not silently ignored. Preserve deliberate defects.
Acceptance: C01, C03.05, C06.13 and duplicate C09 correctly presented; saved results reopen after restart, independent verifier and accepted regressions remain intact.

### D.7.6 — export center
Compose existing documentation/experiment/transaction packages, evidence and inspectors rather than replace. Clinical ZIP: exact saved valid FHIR transaction Bundles and individual JSON resources, technical manifest and README; no truth, research-only expectations, omitted information or mutation logs. Research ZIP: configuration, reality, documentation, attachments, expectations, transformation/exchange/verification evidence and manifest. Bind exact IDs/digests; account for exclusions/partial results. HAPI optional for export; never substitute current server state for historical output. Independently inspect archives offline, reject tampering/inconsistent lineage. Existing package limitations (e.g. size) need checking at population scale; avoid giant redundant copies.
Acceptance: both archives reconcile with run, no research leakage into clinical export, invalid outputs available separately in research evidence.

### D.7.7 — acceptance and handoff
Test old databases, shared realities/multiple runs, configuration snapshots, retries, restart, cross-root discovery, mixed cohort, expected failures, actual explicit HAPI submission/readback, exports and regression. Offline regression separate from live Matchbox/HAPI suites. Full receiving corpus only against a dedicated empty isolated receiver/database, never existing local data. Update quickstart, operator/technical/config reference, reproducibility runbook, glossary and collaborator guide. Review manually with owner; clinical UAT distinct.
Acceptance: owner can operate, inspect, explain and hand off the apparatus independently.

### E — conduct experiment
Agree on final scenario allocation with Nisha; default 100-patient preset, reproducible population config, integrity and two separate exports. Not epidemiologically representative. D.7 builds capability; E produces agreed dataset.

## Technical decisions still open
- Exact manifest schema, paths, legacy registration and run fork behavior to implement minimally against existing APIs; no generic orchestrator or separate database.
- Resource identities across runs: HAPI may update/reuse resources rather than create independent live copies. Preserve historical readback evidence; explicitly select dedicated local receiving environment. Determine isolation experimentally before changing identity design. Never clear or delete existing data.
- Determine bounded within-scenario variation and comprehensive random-seed control without corrupting accepted fixtures. Final cohort allocation pending.
- Keep PIQITT separate; no CDS, formal allergy evaluation, explicit tolerance, ontology expansion, new UI framework, public endpoint or production claims. Deferred tolerance/formal evaluation tracked in PR #30; C10 relabeling and earlier contributor expectation improvements retained.

## December 10 collaborator submission — independent of D.7
Nisha revised CDS scope: active allergy with later same-drug administration and explicit bounded no-reaction outcome; allergy label linked to explicitly nonallergic reaction. Both flag pharmacist review, not adjudication. Existing C03/C02 positive examples and relevant negative/insufficient-info cases already generated and independently verified. No explicit tolerance/formal evaluation needed for this first round. CDS itself not implemented/tested here.
Current CLI (Matchbox required, HAPI/UI not required):
```bash
python -m dali_fhir.corpus --store "$HOME/dali-lab/nisha" --case C02 --case C03
# omit --case flags for all 32
```
Outputs: <store>/corpus-runs/<unique-id>/<case>/bundle.fhir.json and separate research artifacts/report. Important: reaction classification and typed clinical association references use ClinicalSourceResidual; no-reaction is Observation.valueCodeableConcept with effectivePeriod, not an inferred tolerance assessment. C03.05/C06.13 intentionally structurally invalid; not default clinical delivery. Quickstart MD supplied to collaborator via owner in chat (delivery/use not verified). No dependency on finishing D.7 or E.

## Working conventions
Small branches/PRs, verify base before opening/merging; maintain log and independent evidence. No implementation changes in this planning PR. Check current main, CI and documentation PR status before starting D.7.1. Don't rely on generated assertions instead of actual output. 
