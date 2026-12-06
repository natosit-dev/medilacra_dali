# D.5 — full FHIR corpus verification
Status: draft implementation, runtime acceptance pending. Stacked on D.4 PR #26, head 4f0c53c; merge D.4 first, retarget D.5 to main after merge. Owner explicitly authorized proceeding with D.4 manual review deferred while away from computer. This is not retrospective acceptance of that review.

## D.4 evidence and deferred gate
Corrected CI 47594204538/job 145907292230: 15 contracts, 3 complete C01 transactions, 14 entries each, 105 checks and 37 reference instances each, workflow/repeat no_errors, strict errors, exact five-field difference, archive verified; 19.52s. Artifact 15963808779 (2873212 bytes, sha256 12a5d2eb6d9bb9a47a2843445a4cd5f5b76eb57abba03e77e7c3bf7021e0315d). Regression 227 passed, 4 skipped (separate live suites). Owner local 15 passed 4.47s; live 6.04s with identical counts/statuses; workflow bundle hash 5942bccbe537fc86e339af24f64d0198243842d7d7679bac4b9c0b792ba6c2b8; archive 397121 bytes. Deferred manual review: export C01 workflow/strict FHIR JSON and research ZIP from UI, review clinical payload against attachment and raw execution evidence. No changes to D.4 files in D.5.

## Verification design
- bd5368f: independent FHIR-side reader, no mapping/projection/execution imports. Decode actual resource fields, source identifiers, native references, exact note bytes, source-zone instants, typed and canonical JSON residuals. Reconstruct source-grain observed records and compare every attached clinical row/field (not reality); enforce explicit defaults, reject unexpected top-level clinical fields, check native/residual agreement and typed association identity. This is a bounded observer for v3 corpus, not general reverse mapping or clinical equivalence proof.
- Reuse independently authored pre-FHIR scenario contracts in expectations/clinical, evaluate all clinical literals except unchanged (baseline comparison already checked source-side; independent attached row comparison covers transformation boundary). Keep contract hash and observed values in report. No expected FHIR generated from maps. Additional D.5-only association probes for C03.03/.04/.05, no changes to contributor's original contracts. Explicit absence marker check for field_absent contracts. Representations count native top-level fields, residual paths and introduced fields; counts overlap for redundant representations and are not a percentage or measure of clinical utility.
- Explicit FHIR validation expectations in expectations/fhir/corpus-policy.json: workflow C03.05 one missing medication error; C06.13 one ait-1 error; all others no errors. This is a predeclared hypothesis to test, not a result. Separate source contract, information, envelope, raw archive, validation and isolation statuses; no silent repair of defects. Warnings and complete validator evidence retained in archive. Terminology not verified; no HAPI submission.
- Full corpus runner executes all 32 workflow scenarios (strict/repeat control already accepted in D.4), records all failures without early exit, separately preserves source layers and source verification (research only), each transaction JSON and portable ZIP, independent FHIR checks, validation expectation and receipts. Report includes counts and digests, immutable run directory. Check fixed organization/location identical across cases; other resource identities must not overlap. 732 source-content assertions are not FHIR resource counts.
- Negative controls exercise clinical change, unexpected field, default changes, broken ref, note loss, time change, residual loss, foreign patient, duplicate collapse. Live CI pending. No UI expansion until integrated workbench D.7; CLI available now. No authoritative external terminology, general inversion, full nested field allowlist beyond corpus-specific reader, clinical safety or production readiness claim.

## Runbook (after D.4 merge)
```bash
conda activate dali
cd ~/code/medilacra_dali
git fetch origin --prune
git switch --track origin/feature/d5-fhir-corpus
python -m pytest -xq tests/test_dali_fhir_corpus.py
DALI_MATCHBOX_LIVE=1 python -m pytest -xq -s tests/test_dali_fhir_corpus_live.py
python -m dali_fhir.corpus --store "$HOME/dali-lab/d5"
```
Optional --case C01 or repeated --case for subset. Full corpus receipt/report in corpus-runs/<id>/report.json; individual case evidence there, raw D.1 executions and D.4 transaction runs under same store. No new dependency. No D.6/HAPI until D.5 acceptance.
