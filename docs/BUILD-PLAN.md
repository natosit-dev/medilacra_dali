# DALI — Build plan v0.3
Date: 2026-11-30. Scope decisions agreed following review of clinical collaborator's Drug Allergy Label Reconciliation plan (sections 4.1–4.5). This file is a planning register, not clinical validation.

## D.7 implementation status (2026-12-06)

D.4–D.6 engineering acceptance is complete, as recorded in [Checkpoint D.7](CHECKPOINT-D7.md); earlier checkpoint status lines below are historical. The owner approved D.7's twelve product defaults and 21-view navigation crosswalk. D.7.0 documentation reconciliation and D.7.1 named workspace/run manifests are under implementation review; no D.7 acceptance or final cohort allocation is claimed. See [running decisions and implementation log](D7-IMPLEMENTATION-LOG.md). This section is separate from PR #30's deferred clinical evidence expansion.

## Scope
MVP stops at completed FHIR R4 4.0.1 transaction bundles and reproducible dataset handoff. Three existing medications, outpatient/emergency only, deterministic documentation and attachment. 100-patient delivery target after controlled cases pass. Drop C08 negative allergy evaluation and C10 relabeling for MVP; C11 prescription without administration optional fixture (supported by model). Defer inpatient, additional drug classes, complex diagnoses, laboratory tests and procedures, MedicationStatement, NCPDP/NDC, full terminology service, VSAC. Decisions about PIQI, CQL, SMART, CDS Hooks, assessment rules and application integration deferred until FHIR messages are complete. No claim of clinical safety, representativeness or clinical efficacy.

## Clinical scenario register
| ID | Scenario | Plan |
|---|---|---|
| C01 | Genuine drug allergy | Complete baseline |
| C02 | Nonallergic effect labeled allergy | Explicit add_record |
| C03 | Subsequent exposure without reaction | Explicit bounded observation, not proof of tolerance |
| C04 | Uncertain exposure outcome | Omit outcome documentation |
| C05 | Exposure before allergy onset | DALI-025 |
| C06 | Missing reaction/onset/verification | Attachment mutations |
| C07 | Unverified allergy | Documentation variation |
| C08 | Negative allergy evaluation | Dropped |
| C09 | Duplicate label | Attachment duplicate |
| C10 | Relabeling | Dropped |
| C11 | Prescription without administration | Optional controlled fixture |
| C12 | Severe hypersensitivity | Reaction severity and independent criticality |
| C13 | Controls | Accurate/no-allergy fixtures |

## Checkpoints
A — DALI-016–020: validated user run 40 tests passed, 45 documentation records, matching source/catalog/documentation hashes. PR #6 merged.
B — DALI-021–024: attachment, JSON configs, persistence, workbench. Built and exercised through consolidation. See DALI-021-024.md.

- B.1 Reality consolidation: PR #8 merged; owner reported 61 passing tests.
- B.2 Clinical Workflow consolidation: PR #9 merged; v2 documentation output verified by owner.
- B.3 Experiments consolidation: PR #10 owner-approved closeout; 80 tests passed in 46.37s at 789302e, targeted mutations, package restoration and repeated import demonstrated. See [validation ledger](CONSOLIDATION-EXPERIMENTS.md).
- B.4 Utilities consolidation: PR #11 merged; owner reported 91 tests passed in 67.46s at b2263c7; bounded manual acceptance and archive evidence recorded in [Utilities consolidation](CONSOLIDATION-UTILITIES.md).
- B.5 Horizontal review: bounded maintenance, dependency constraints/CI, report timestamps, and application-wide consistency review. See [B.5 maintenance](CONSOLIDATION-HORIZONTAL.md). Acceptance pending; then Checkpoint C.

C — DALI-025 pre-onset exposure; DALI-026 criticality/status variation and 3 ICD-10-CM codes; DALI-027 deterministic clinical fixtures; DALI-028 expected data contents (not expected clinical conclusions); DALI-029 scenario integrity and coverage. Proposed ICD-10-CM Z88.0 penicillin allergy status, Z88.6 analgesic allergy status, R11.0 nausea. Verify codes/bindings and generate independent documented assertions (not automatic clinical truth). Retain 14 original bindings plus these 3. No clinical diagnoses beyond these.
D — DALI-030 reuse inventory MediLacra/PIQITT; DALI-031 direct FHIR serializers; DALI-032 Practitioner/Organization/Location normalization; DALI-033 per-patient transactions; DALI-034 validation and mutation preservation; DALI-035 HAPI R4 import/retrieval. Target Patient, Encounter, AllergyIntolerance, Medication, MedicationRequest, MedicationAdministration, Observation, Condition, DocumentReference, Practitioner, Organization, Location. Validate required terminology and resource-specific constraints at implementation. Serialize attached clinical assertions only; use raw data for patient/encounter context without restoring withheld clinical facts. Explicitly identify mutations incompatible with FHIR requirements instead of silently repairing them. Review after first complete FHIR messages before decisions about subsequent research/application work.
E — DALI-036 controlled 100-patient configuration; DALI-037 export; DALI-038 separate experimental evidence; DALI-039 population integrity/reproducibility; DALI-040 dataset documentation/handoff. Cohort allocation not finalized. No assessment-engine dependencies.

## Evidence and decisions
Keep raw reality, documentation baseline, attachment variants and evaluation evidence immutable and independently inspectable. Separate truth links from clinical artifacts. One note per encounter, latest label summary, simulated reporter and authored timing; not a clinical chart lifecycle simulator. Terminology releases and licensing review remain outstanding. Validate each checkpoint locally before merge.

C.1 — DALI-025 implemented in PR #15, accepted/merged by owner. Independent CI 105 passed; four reality exports and three research packages reviewed, bounded acceptance (PR comment 7380889309). C.2 — DALI-026 implementation in review; see [C.2 ledger](CHECKPOINT-C2.md). C.3/C.4 pending.

C.2 — DALI-026 merged into main in PR #16 at c9611fc. Owner regression 118 passed; independent CI passed; bounded manual acceptance and restore success recorded in PR. C.3 — DALI-027–028 implemented in review; [C.3 ledger](CHECKPOINT-C3.md). Clinical UAT delegated to collaborator, not an engineering regression gate. C.4 pending.

C.3 — DALI-027–028 merged into main in PR #17 at 2ee4867. Independent CI: 155 passed; local and CI corpus: 27 cases / 614 assertions / 54 exports. Owner smoke accepted; representative archive checked. C.4 — DALI-029 implemented in review, see [C.4 ledger](CHECKPOINT-C4.md), [Checkpoint C closeout](CHECKPOINT-C-CLOSEOUT.md) and separate [clinical validation options](NISHA-VALIDATION-OPTIONS.md). C.4 runtime acceptance pending. Clinical validation remains independent of engineering acceptance.

## Clinical contribution expansion — PR #21 (integration pending)
Nisha (Monisha Shaik) adds R09/R10 and C02.01, C03.02–C03.05 with 118 additional source-content assertions. Preserve the existing C03 identity, configuration and expectations unchanged for now. Proposed expanded target: 32 scenarios / 10 histories / 732 source-content assertions, subject to CI. Retain the accepted Checkpoint C 27-case corpus / 614 assertions at its historical revision; the current-register verifier is intentionally strict and older artifacts must not be silently reinterpreted under the expanded register. D.1 and later development should accommodate the expanded corpus after acceptance without changing the generic transformation contract.

### Deferred roadmap — owner decision 2026-12-05
- After project completion, revisit scenario naming, grouping and numbering. The current identifiers are a compatibility constraint during active development, not a permanent naming standard. Evaluate versioned registers, stable underlying identity versus display labels, historical aliases/migration and reproduction of earlier exported evidence before renaming.
- C02.01: distinguish missing reaction classification in that record from classification available elsewhere in the chart.
- C03.02: explicitly verify that the inactive documentation label does not change underlying susceptibility.
- C03.03: assert that the earlier no-reaction observation period precedes susceptibility onset, not just the later reaction.
- C03.04: verify distinct reaction-to-administration attribution for both exposures.
- C03.05: verify that the no-reaction outcome references the particular administration whose medication field is absent, rather than merely a valid administration.
These are deferred improvements, not acceptance requirements for the initial contribution. Do not change the contributor's clinical configurations or expectation contracts in this integration.

### Deployment investigation — deferred roadmap (owner decision 2026-12-05)
- Investigate using medilacra.systems as a FHIR endpoint. Evaluate existing hosting and deployment architecture, R4 capability and persistence, access controls, dataset isolation, synthetic-data-only scope, and reproducible evidence. This is an investigation, not authorization to deploy or expose a service. D.6 local HAPI acceptance remains unchanged.

### Clinical evidence expansion — deferred roadmap (owner decision 2026-12-06)
Following review of the clinical collaborator's rough notes (pp. 26–29), record two future clinical representation requirements:
- Explicit documented tolerance: represent a clinician's documented tolerance assessment separately from an administration and its bounded `no_reaction` observation. Preserve assessment source, timing, scope and supporting evidence; never infer tolerance from an absent outcome or silently upgrade an existing no-reaction assertion.
- Formal allergy evaluation (C08): represent a documented evaluation, such as a supervised drug challenge, and its explicit conclusion, including uncertainty and relevant follow-up evidence. Keep ordinary exposure distinct from formal evaluation.
- Before implementation, agree the clinical representation and positive/negative/insufficient-evidence fixtures with the clinical collaborator; extend documentation, attachment, FHIR mapping and independent expectations as appropriate. Exact schema, resource mapping, terminology, case allocation and implementation checkpoint are not decided.

These are deferred additions, not D.7 acceptance requirements. D.7 prioritizes understanding, inventorying and organizing the existing apparatus, preserving its accepted behavior and evidence. PIQITT remains a separate project; no integration or assessment-engine implementation is in scope. The existing MVP does not establish explicit tolerance or a negative formal evaluation from bounded no-reaction observations.
