# Checkpoint D.0 — execution and decision ledger
Owner approved Checkpoint D plan and Matchbox adoption in project conversation 2026-12-04. Main remains C baseline 694fd2e. Work on draft PR #19, no merge.
 
## Accepted initial evidence
Run 47455818098, commit e71f818, job 145468884331: 3 transformations HTTP 200, 15/15 preservation checks; missing status ait-1 error, malformed RxNorm preserved, no terminology server (n/a). R4 4.0.1, Matchbox 4.1.21, HAPI 8.12.1, HL7 Core 6.10.4. Image digest pinned in workflow. Regression run 47455818080 passed. Artifact 15904453256 uploaded; raw archive not independently unpacked. Narrative dom-6 warnings. No field-level tracing proven.
 
## Extended probes
Separate synthetic fixtures, not C corpus. Independent maps for nested reactions, defaults (materialized map variants), complex extension construction, ConceptMap translation and unmapped input, native logMessage, patient/reference agreement, Eastern temporal adapter and DST rejection. Raw input retained separately from adapter output. Null/empty/absent and unmapped cases observational, not silently repaired. Trace marker presence alone is not field-level trace; absence also not proof that engine internals lack hooks. Extension definition validation, full reference graphs, identity allocation, and HAPI storage deferred. All probes record results; failed checks block this run, not a reason to change source expectations. Execution not yet verified at commit time.
 
## Build order approved
D.0 feasibility/reuse (030/031); D.1 generic framework and versioned artifacts/config/execution evidence (031); D.2 permitted context and deterministic identities (032); D.3 all seven clinical record mappings (031); D.4 first complete C01 patient transaction and owner review (033); D.5 27 accepted scenarios with independent FHIR expectations (034); D.6 local HAPI PUT/retrieve/isolation (035); D.7 integrated UI, persistence/export, regression and closeout. Twelve planned FHIR types per committed build plan. No assessment, new scenarios or 100-patient cohort. Keep work reviewable, owner merges.
 
## Approved decisions
HL7 StructureMap JSON authoritative, StructureDefinition logical models, ConceptMap/FHIRPath, Matchbox pinned, R4 4.0.1, explicit configurable defaults, preserve defects, single custom extension for unmapped clinical fields, Observation for independent reaction/outcome (AdverseEvent roadmap), field-level JSON evidence with actual vs inferred trace distinguished, America/New_York configurable interpretation/output/display, aware timestamps converted, ambiguous/nonexistent local times reported, deterministic dataset-scoped IDs, PUT, local HAPI, integrated mapping/config/execute/inspect/server UI. Source projection excludes reality truth/baseline/evaluation data. No Python clinical mapper. Research evidence separate.
 
## Reuse inventory status
Original MediLacra fhir/fhir_convert_backend.py and FHIR Engine apps/mvp0/fhir/fhir_convert_backend.py identical blob 0b49117; PIQITT scripts/fhir_convert_backend.py blob fe7709f refines v2 parsing. Reuse mapping knowledge, not random IDs/defaults/v2 parser. Workbench toolbench/validation.py blob fce7049 has useful interface, not full FHIR validation. DALI packages, persistence, source verifier and scenario registry retained. Historical caregiver and HAPI assets still to locate. No reuse claim beyond inspected files.
