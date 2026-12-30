# DALI D.7 — running implementation and decision log

Version 0.1 | Started 2026-12-06 | Branch `feature/d7-workspaces-runs`

This is an append-only account of implementation decisions and observed verification. It is not an assertion of clinical validation or finished D.7 acceptance. Source of approved scope: [Checkpoint D.7](CHECKPOINT-D7.md).

## Baseline verified on 2026-12-06

- `main` at `ddb0d51e3ad6d31dec337fecf02bf1a474fff872`; accepted D.5/D.6 tree `e89095e8e6c0625520b496a4bbac67472b0361a1`. Post-merge run [47673182761](https://github.com/natosit-dev/medilacra_dali/actions/runs/47673182761) reports completed/success. These are **pre-D.7** checks.
- [PR #29](https://github.com/natosit-dev/medilacra_dali/pull/29) merged. [#30](https://github.com/natosit-dev/medilacra_dali/pull/30), [#31](https://github.com/natosit-dev/medilacra_dali/pull/31) and [#32](https://github.com/natosit-dev/medilacra_dali/pull/32) remain open and target main. This branch starts at #32's exact head `11e17d374e375c06c650a10eecf155fda8f744c1`; propose its PR against #32 until #32 merges.
- [Checkpoint D.7](CHECKPOINT-D7.md) preserves the approved 12 defaults, 21-view crosswalk, original instructions and accepted D.4–D.6 evidence. Historical checkpoint files remain unchanged.
- README, USAGE and BUILD-PLAN text reconciled to acknowledge implemented Matchbox/FHIR/HAPI behavior, D.7 navigation sequencing, and the fact that D.7 is **not yet accepted**. PR #30's clinical deferred-items section remains separate.

## Decisions

| ID | Decision | Reason / boundary |
|---|---|---|
| D7-I01 | Use `dali_workspaces.py`, ordinary JSON and filesystem directories. | No new database, service, UI framework, orchestration system or duplicated clinical storage. |
| D7-I02 | A workspace owns `workspace.json`, `config/`, `artifacts/`, `runs/` and a DuckDB path; workspace names are human-facing, identities are UUIDs. | A name may be reused safely; paths need not be embedded in names. |
| D7-I03 | Register legacy DuckDB paths **by reference**; never move, truncate or automatically migrate them. Support multiple evidence roots as metadata. | Preserve D.4–D.6 data, local HAPI state and existing CLI workflows. |
| D7-I04 | Run manifest is a read/index layer over existing reality/documentation/attachment IDs and transformation/HAPI evidence IDs. | Existing records remain authoritative. Run folder does not contain clinical payloads. |
| D7-I05 | Persist JSON run configuration and per-stage effective configuration snapshots/checksums. Reject stage-config changes on the same run; fork instead. | Historical execution conditions are not overwritten. Scope of each stage's effective config must be supplied explicitly by its caller. |
| D7-I06 | Each execution or retry appends an attempt with unique attempt ID, status, input/output IDs, artifact paths and SHA-256 digests when saved files are supplied. | A repeat may produce an identical authoritative content ID but still constitutes another attempt. |
| D7-I07 | Retain the five existing application categories during D.7.1; replace primary free-text DB path with workspace/run selection. | Four-destination UI/navigation redesign is D.7.2, not a prerequisite for persistent run metadata. |
| D7-I08 | Keep unregistered legacy mode as a compatibility path, with explicit registration for named runs. | Existing automated UI tests, CLI users and old local datasets must still work. |
| D7-I09 | No automatic Matchbox or HAPI execution when selecting a historical run. | Selection is observational; network writes require explicit existing buttons. |

## Implementation ledger

| Date | Checkpoint | Files / work | Verification |
|---|---|---|---|
| 2026-12-06 | D.7.0 | Reviewed actual PR states and approved plan; reconciled `README.md`, `docs/USAGE.md`, `docs/BUILD-PLAN.md`. | Baseline CI verified as above; new changes await branch CI. |
| 2026-12-06 | D.7.1 | Added `dali_workspaces.py` create/register/list workspace, create/open/fork runs, frozen config, stage attempts, checksum verification and cross-run reality references. | New backend regression added; not yet accepted. |
| 2026-12-06 | D.7.1 | Added `dali_workspaces_ui.py` and changed `medi_lacra_app.py` workspace/run sidebar. Restores selected reality/documentation/attachment references when an existing run is chosen. | Streamlit AppTest regression pending. |
| 2026-12-06 | D.7.1 | Hooked successful UI operations for reality, documentation, attachment, patient transaction and explicit HAPI result to run attempts where a named run is selected. Preflight refuses known changed stage configs and conflicting inherited input references. | Must verify error handling and CI before merge. |
| 2026-12-06 | D.7.1 | Added `tests/test_d7_workspaces.py` with real persisted reality, two different saved attachments, independent retries, restart, legacy path preservation, fork and digest controls. | Branch CI pending. |

## Open design/implementation boundaries

- Stage-level saved IDs are authoritative. Workspace/run manifests are only additional pointers and have no concurrent-writer or disaster-recovery guarantee; they do not replace DuckDB integrity verification.
- The run configuration records draft experiment metadata; individual stage-effective settings freeze on first execution. Full combined cohort preset selection, allocation, and automatic stage orchestration belong to D.7.3.
- HAPI submission results must remain separate from FHIR structural validity, eligibility and independent readback. Never automatically clear a server.
- Transformation/receiving stores may already exist under external evidence roots. D.7.1 records these paths rather than migrating or consolidating them.
- Clinical and research population ZIP packaging, stage-by-stage exports and the final 100-patient allocation remain D.7.6/E.
- Tests must be reviewed against actual GitHub CI results after the PR is created. A passed pre-D.7 pipeline is not evidence that this branch passes.

## Operator workflow at this stage

Launch Streamlit exactly as before. In the sidebar, create a workspace (new DuckDB location) or register an existing `.duckdb` without moving it. Create a run; use current Reality / Clinical Workflow / Experiments / Transformation pages to execute stages. Select a run to inspect its saved IDs/configuration/attempt history. Fork a run to vary effective configuration while retaining upstream reality/documentation IDs. Existing standalone CLIs still accept the same `--db` and `--store` arguments.

## Verification notes — 2026-12-06, continued

- Initial branch regression [47726100947](https://github.com/natosit-dev/medilacra_dali/actions/runs/47726100947) reached **207 passed, 5 skipped** before a legacy UI assertion failed: `test_utilities_sql_examples_and_database_switch` still searched for the old removed `DuckDB path` sidebar input. This is a test adaptation needed by the approved D.7.1 UI change, not evidence of SQL or lineage failure; its prior SQL and lineage steps passed.
- Updated the regression to switch to an empty **named workspace**, asserting the same cache/lineage state invalidation and absence of an unintended DuckDB file (commit `87fc7bf`).
- Added a dedicated named-workspace Streamlit test for run creation, actual reality-stage binding and restarting/selecting the saved run. Fresh complete regression for this head remains pending; do not mark D.7.1 accepted on the earlier partial run.


## D.7.1 owner qualification — 2026-12-07 (recorded 2026-12-09)

- PRs #30–33 merged into main; PR #33 exact head `3e7e9d7260ddb4dd03088125adf0b3ddf338b143` passed all eight CI checks. [Regression](https://github.com/natosit-dev/medilacra_dali/actions/runs/47726436353): 248 passed, 6 skipped; [corpus](https://github.com/natosit-dev/medilacra_dali/actions/runs/47726436284): 32/32; [receiver](https://github.com/natosit-dev/medilacra_dali/actions/runs/47726436310): 30 stored cases, 404 distinct resources, 3647 readback assertions.
- Owner terminal reported 248 passed, 6 skipped locally (93.93s). Named workspace, original run and fork created through the UI; pasted manifests show shared reality/documentation, distinct attachment IDs and stage hashes, three parent attempts and one child attempt. Screenshots show correct restoration of both named runs, 45 records in each, zero and four changes respectively. Restart was requested but not explicitly attested by owner; mark selection restoration passed, restart owner confirmation pending.
- Core D.7.1 acceptance passed; retain manual legacy registration, wider historical evidence selection, missing-reference handling, upstream retry lineage and failure recording as open qualification items. Do not treat browsing a different saved attachment as changing the manifest.

## D.7.2 implementation — 2026-12-09

| ID | Decision | Rationale |
|---|---|---|
| D7-I10 | Four destination menus share a declarative mapping to the existing 21 renderer views. | No new clinical, transformation or storage engine. Multi-destination views deliberately reuse a single renderer; technical execution controls remain explicit. |
| D7-I11 | Existing load/open shortcuts request a route before widgets render. | Preserve navigation semantics without parallel legacy menus. |
| D7-I12 | Show named run's saved references separately from current inspection and warn on mismatch. | Existing inspection controls remain usable; mismatches are not silently equated with saved lineage. |
| D7-I13 | Expose run configuration, parent and inherited sources, and verified own-stage settings separately. | Fork metadata may equal parent metadata while actual stage configurations differ. No migration or rewrite of prior runs. |
| D7-I14 | Keep full mixed-cohort orchestration, read-only integrated FHIR inspection and export center in D.7.3–D.7.6. | Navigation is not a new execution mechanism or evidence of full historical artifact restoration. |

Implementation: new `dali_navigation.py`, direct view dispatch from `medi_lacra_app.py`, existing page renderers accept explicit view, context and stage-settings display, updated shortcut callbacks, navigation and context regression coverage, operator docs. Local execution not performed by assistant; branch CI and owner acceptance pending. PR #34 CLI cheat sheet independent.


### D.7.2 correction — 2026-12-09

- Initial head `b392c638`: six dedicated clinical/transformation/receiving workflows passed; both regression runs failed at the obsolete `category` widget in `test_workbench_registered_scenario` (55 passed, 1 failed). [PR regression](https://github.com/natosit-dev/medilacra_dali/actions/runs/48323693080). Owner local regression reproduced it and additionally showed the test had discovered the owner's existing workspace instead of its temporary database. The trace shows reader activity after the fixture generation; no assertion of complete absence of writes is made.
- D7-I15: isolate workspace discovery for every pytest test with an autouse temporary-root fixture, rather than depending on individual UI test setup. Correct both remaining scenario navigation tests and the scenario catalog's open-comparison shortcut; preserve existing scenario assertions. No user workspace migration or removal. Corrected regression pending.

### D.7.2a — run summary review, 2026-12-28

- Baseline 84fb490: all seven GitHub workflow runs succeeded, including regression 48361860696.
- Read-only overview for named runs. Derive inherited sources and successful outputs from resolved_ids. Show the latest attempt separately, including failed and blocked retries. Compare declared and attachment case names literally when both are present. A difference prompts review. It does not establish that clinical content changed.
- File checks cover database and saved evidence path availability only. No clinical payload reads, row verification, new storage or automatic execution. Keep the existing inspection warning and raw JSON.
- Four isolated manifest tests passed locally using Python 3.12. Streamlit AppTest added for warning and deselection, pending CI. No owner workspace used.
- Owner review before sidebar changes: select Control, confirm inherited reality and documentation, saved attachment and differing case names. Switch to Research xmas run and compare against its actual saved references. Leave D.7.2 open.

### D.7.2b — sidebar and run identification, 2026-12-28

- All seven workflows passed on fdb8ab6. The two Control runs in test1 share a name and declared case, so the selector now includes the successful attachment's case and keeps the short run ID. Runs without their own successful attachment output keep the name and ID.
- Workspace and run selection precede navigation. Registration, creation, forking, and details stay collapsed below it. Full database path and IDs remain available in details. Raw history and settings appear under Research evidence for the selected run.
- Removed the duplicate saved references line. Kept the run summary, case warning and inspection warning. No change to persistence, stage execution, or inspection restoration.
- Five manifest tests passed locally. Streamlit coverage for evidence visibility added for CI. Review the two Control labels and switch destinations before proceeding to the next increment.

### D.7.2c — experiment stages and Virgil, 2026-12-28

- Owner review of 580131e confirmed the workspace/run hierarchy is clear. All seven workflows passed on that revision.
- Generate dataset now shows five stage links for named runs. The existing sidebar selector and stage buttons use the same routes. Saved datasets and scenarios remain accessible. The collapsed Run summary retains all six rows including export.
- Each stage has a research question and optional authored explanation. The attachment description is shown as saved instructions only for a successful output. Inspection shortcuts open existing views. No new execution or persistence path.
- Six local manifest/guidance tests passed. Added an AppTest for switching stages, hiding Virgil, opening Explore and preserving an empty run and database location. Review with test1 before proceeding to inspection changes.

### D.7.2d — selected run manifest and attachment editor context

- Owner review of 50cd566 found the full manifest difficult to locate and a Control preview inside a missing-reaction run. All seven prior workflows passed.
- Download full manifest (JSON) in Generate dataset stage views and Research evidence consolidates the named run, workspace identity, resolved references and verified stage snapshots. Includes attempts and artifact pointers, which can contain local paths. The separate research ZIP contains dataset evidence. No new storage or export attempt.
- Attachment editor separates the saved result, current inspection and draft. Offer explicit draft replacement for matching documentation. Clear the preview when changing runs, retain the draft on a shared source, and preflight the approved configuration before enabling Apply. Keep the final execution guard.
- Seven local tests passed. Added UI coverage for downloads, conflicting previews, restoring settings and switching runs with shared documentation.
