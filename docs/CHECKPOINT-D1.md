# D.1 — generic transformation framework
Status: implemented for draft review; runtime acceptance pending. Base dc57a60 (32 scenarios, C03 retained). No merge without owner approval.

## Scope and implementation ledger
- D.0 accepted runtime: feasibility 47521213569 (3 original, 19 extended, 6 formal source-state probes), regression 47521213576 (163 tests); 25-element generated snapshot. PR #20 merged. Clinical contribution integration PR #22 merged dc57a60, regression 170 tests / 732 source assertions, 32 scenarios. Owner's local dev setup Python 3.13.18; earlier 32-case corpus with C03.01 restored successfully; preserve it at its actual revision. Docker image pull reported exact pinned digest.
- D.1.1 foundation commit 7917ab6: generic Python package and Compose, no DALI ontology import. D.1.2–6 a4b26c2: seed registry, immutable configuration versions, CLI, Streamlit workspace. Final test/evidence pass adds explicit dependency checks, package internal integrity, live CI and docs.
- Reuse D.0 JSON artifacts, not custom Python clinical mapping. fhir/seed-manifest.json records origin paths, map keys and source revision. Seed maps are experimental, not clinical production maps. No edits to accepted C corpus.
- Generic registry identifies StructureDefinition, StructureMap, ConceptMap by canonical/version/content hash; identical saves idempotent, differing content needs new version. D.1 server selection uses unversioned canonical (verified D.0 endpoint), so different versions cannot coexist on the same disposable server. Reject collisions instead of silently overwriting. Actual effective registered definitions retained, including generated snapshots.
- Explicit configuration binds exact map hash; defaults reflect actual StructureMap defaultValue[x] rules. Choose existing on/off variants or edit/register a new map variant; arbitrary global clinical defaults not silently applied. Preservation paths are explicitly selected top-level fields in compatible logical models; adapter records before parsing. No generalized nested residual extraction, timezone normalization, patient allocation or clinical enrichment in D.1.
- HTTP evidence records request body, status, headers, exact response bytes (base64), hashes and parsed payload; validation separated from transform transport. Only local unauthenticated HTTP, no redirect or remote endpoint. No native field trace claim. Image digest declared by adapter; actual runtime image evidence from Docker deployment/CI, not remotely attested.
- Each attempt has independent UUID and deterministic fingerprint of input, projected input, mapping/config and effective artifact content, engine metadata and correspondence spec. No claim that different engines/metadata or mutable external dependencies give identical results. Observed pointer comparisons are explicitly declared, not engine trace or completeness proof.
- Persistence decision: immutable canonical JSON files beside the selected DALI database (default .transformation directory), portable ZIP with manifest and operation JSONL. Generic package has no DuckDB dependency. No DB index yet; add optional DuckDB integration/index when corpus-level UI requires it (D.7). File/ZIP integrity and internal evidence consistency verified, not authenticity. Single-user/local engine, no concurrent external writes; avoid sharing engine between active CLI/UI sessions. Invalid preflight requests are rejected before execution creation; transport failures after execution start are persisted.
- UI: Transformation > Artifacts, Configuration, Execute, Executions. Inspect/register JSON versions, configure exact policy, run seed/custom logical source, see validation/raw evidence, compare target, export resource separately from research ZIP, restore/replay. No real patient data. No DALI clinical context projection until D.2.
- D.1.7 independent CI: new unit/UI and actual Matchbox tests including defaults, nested reactions, missing required fields, terminology translation, patient ID, six extension cases, repeat restoration/replay. Full prior regression separate. Acceptance depends on results; don't mark passed from code alone.

## Local runbook
From repository root in conda dali:
```bash
docker compose -p dali-transform -f infrastructure/compose.matchbox.yml up -d
curl -fsS http://127.0.0.1:8080/matchboxv3/fhir/metadata
python -m dali_fhir --store "$HOME/dali-lab/d1" list
python -m dali_fhir --store "$HOME/dali-lab/d1" run default_off
python -m dali_fhir --store "$HOME/dali-lab/d1" run default_on
python -m dali_fhir --store "$HOME/dali-lab/d1" run preserve_null
python -m pytest -xq tests/test_transformation_framework.py
DALI_MATCHBOX_LIVE=1 python -m pytest -xq -s tests/test_transformation_live.py
```
Use same store for UI by setting the Transformation evidence directory. For a fresh engine or canonical collision, stop/recreate only the dedicated DALI Compose project: docker compose -p dali-transform -f infrastructure/compose.matchbox.yml down -v (discards its server state, not evidence files). Port override: DALI_MATCHBOX_PORT=8085 docker compose ... up -d; pass --base http://127.0.0.1:8085/matchboxv3/fhir or UI endpoint, and DALI_MATCHBOX_BASE for live test. Existing Docker services not modified. Streamlit app on 8502. Use fresh timestamped database/evidence when regenerating clinical corpus against dc57a60.

## Remaining work
D.2 patient/encounter/provider/organization/location and permitted context; D.3 seven clinical maps; D.4 C01 complete per-patient transaction and owner gate; D.5 32-scenario FHIR verification; D.6 HAPI PUT/retrieve/repeat/isolation; D.7 integrated UI, indexing and closeout. No 100-patient cohort, assessment, US Core, native instrumentation fork, or terminology authority claim. Native tracing, full typed residual extension and authoritative terminology remain roadmap.
