# D.6 — HAPI receiving system integration
Status: draft, runtime acceptance pending. Stacked on D.5 PR #27 at 89e344b; D.4 PR #26 and D.5 local/manual acceptance remain deferred by owner authorization. Merge in order; retarget stacked PR after each predecessor merge. No main changes.

## Accepted CI foundation
D.5 47634672354/job 146034938792: 32/32, 495 resource instances, 3911 independent clinical checks, 3798 envelope checks, 1388 references, 732 source assertions; 30 no_errors, two expected invalid; nine negative controls, all archives verified; 77.16s. Artifact 15981422676, 59900904 bytes, SHA256 c2d3df95044662412ddf736765164f1ab8c7c4084d2cf456505a778ac69ac38c. Full regression 230 passed, 5 skipped (separate live suites). D.4 local automated accepted, manual payload/ZIP review pending.

## Design decisions
- 88d6103: dedicated HAPI JPA R4 server, published starter image v8.8.0-1 with digest from official chart (https://github.com/hapifhir/hapi-fhir-jpaserver-starter/blob/master/charts/hapi-fhir-jpaserver/README.md). PostgreSQL 16-alpine named volume, image tag resolved and captured by CI; not digest-pinned yet. Configuration based on versioned upstream application.yaml and upstream PostgreSQL Compose example. Host binds 127.0.0.1:8090, Matchbox remains 8080. Database not exposed. Lab-only credentials, no public or PHI use. No remote endpoint support, no medilacra.systems deployment. HAPI image/DB runtime verification pending.
- Reuse D.1 loopback HTTP transport, no proxy/redirect; explicit HAPI capability/transaction check. Verified D.4 archive required before any HTTP, strict and invalid outputs blocked; only exact transaction payload sent. No research evidence sent. Read existing IDs and refuse any differing content before POST; no policy mixing; single-writer lab, not atomic compare-and-swap across clients. No automatic retry or delete. Transport failure after attempting POST records unknown outcome, not asserted rollback. Count checks across 12 supported resource types, exact entry status/location, direct GET of every submitted identity. Only storage-introduced meta.versionId and meta.lastUpdated may be ignored in comparison; all other content checked, including arrays and references. JSON number equality is numeric; raw hashes retained. Differences are findings, not silently normalized. No server-side full terminology validation claim.
- Per-attempt immutable hapi-runs/<id>/result.json, source archive SHA256 and linked D.4 run/bundle/attachment identities, before/after counts, raw HTTP requests/responses, entry receipts, retrieved resources and comparisons. D.4 result stays immutable with its original server_submission=not_attempted. D.6 receipt carries receiver status separately. Evidence not an authenticated audit signature.
- Full receiving lab accepts fresh passing D.5 corpus only, verifies actual archives and independent D.5 contracts before sending. Expect 30 workflow transactions accepted and 2 blocked before receiver HTTP; 462 submitted resource instances, 404 distinct logical resources (shared Organization/Location), 3647 independent clinical checks on actual retrieved data. Repeat C01 after all others: no logical count increase, no claim version/history unchanged. Strict C01 blocked before HTTP. Final direct retrieval of entire combined inventory, exact counts and content. CI recreates receiver and DB containers without deleting named volume, then repeats full inventory read. No test of disaster recovery, concurrent writers, production hardening, auth, US Core, performance or HAPI server-side enforcement of invalid input: invalid submissions are client-gated.
- Thin Streamlit Local HAPI receiver page for explicit saved-run submit, readback and download. Full integrated workbench and evidence packaging remain D.7. No source corpus or mapping changes.

## Local runbook
Keep Matchbox running. Choose dedicated fresh HAPI project/port; do not point at any production service.
```bash
conda activate dali
cd ~/code/medilacra_dali
git fetch origin --prune
git switch --track origin/feature/d6-hapi-integration
docker compose -p dali-hapi -f infrastructure/compose.hapi.yml up -d
curl -fsS http://127.0.0.1:8090/fhir/metadata
python -m pytest -xq tests/test_dali_hapi.py
DALI_HAPI_LIVE=1 python -m pytest -xq -s tests/test_dali_hapi_live.py
```
Full acceptance requires empty dedicated database, refuses existing data and never clears it. Keep volume for inspection. For a separate fresh run use another project and DALI_HAPI_PORT/DALI_HAPI_BASE. Existing D.5 corpus may be reused with:
```bash
python -m dali_fhir.hapi_lab --store "$HOME/dali-lab/d6" accept
# or accept --corpus-run-id <existing full passing D.5 run in same store>
python -m dali_fhir.hapi_lab --store "$HOME/dali-lab/d6" submit-saved <transaction-run-id>
python -m dali_fhir.hapi_lab --store "$HOME/dali-lab/d6" recheck <hapi-lab-runs/id/inventory.json>
```
Streamlit Transformation > Local HAPI receiver: select saved workflow transaction, confirm dedicated lab, explicitly submit. For restart persistence verify same inventory after Compose down (without -v) / up. No data deletion required. D.6 owner acceptance pending.
