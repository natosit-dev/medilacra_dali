# DALI — Usage and command-line reference

For the project introduction and first experiment, see the [README](../README.md). Run the following commands from the repository root in the DALI Python environment. Use synthetic data only.

## Updating an existing checkout

From the repository root, with main checked out:

```bash
conda activate dali
git pull --ff-only
python -m pip install -r requirements-ui.txt -c constraints.txt
python -m pytest -xq
```

If your checkout is on another branch, run `git fetch origin` and `git switch main` first. Do not discard local changes to force an update.

## Launch the workbench

```bash
python -m streamlit run medi_lacra_app.py --server.address 127.0.0.1
```

Open [http://localhost:8501](http://localhost:8501) in your browser. No external clinical services or API credentials are needed. Package installation and cloning require internet access; ordinary local workbench use does not.

## Baseline

This is a scoped, source-preserving import of the raw entity generators and DuckDB persistence from [MediLacra main](https://github.com/natosit-dev/medilacra/tree/9a55f0f2dc7f120a98021ac0d9def43e83bc8b5b). See [the baseline manifest](baseline-manifest.json) for exact source blob hashes and exclusions. The original baseline is preserved in Git history. Subsequent DALI development adds medication and allergy generation and optional dated encounter history.

The imported code retains the upstream AGPL v3 license; no relicensing is implied. The destination repository's initial GPL v2 template is superseded by the original upstream license for this baseline.

## Local baseline check

From the repository root in an isolated Python environment:

```bash
python -m pip install -r requirements.txt -c constraints.txt
python -m pytest -q
python -c 'from hl7_demo.generators import gen_patient, gen_encounter; p=gen_patient(); e=gen_encounter(p.patient_id); print(p); print(e)'
```

The baseline passed six local tests and the initial medication/allergy phase passed thirteen local tests, as reported by the user on 2026-11-30. This is synthetic test data only; never load real patient data or credentials into the repository.

## Scope

The local Streamlit workbench supports reality, documentation, attachment, FHIR R4 transaction construction and optional local Matchbox/HAPI testing. Matchbox executes the project's mappings; HAPI receives saved FHIR transactions and retains readback evidence. D.4–D.6 engineering acceptance is recorded in [Checkpoint D.7](CHECKPOINT-D7.md). PIQI assessment, SMART on FHIR, CDS, clinical reconciliation and general HL7 v2 message serialization are not part of this DALI implementation. Existing upstream scenario YAML is retained; DALI configuration uses JSON.

## Inspect raw longitudinal reality

```bash
python -m hl7_demo.inspect_reality --patients 3 --encounters-per-patient 3 --seed 43 --as-of 2026-11-30 --exercise-reactions --out output/dali-longitudinal-exercise.json
```

The exercise deliberately produces an allergic, nonallergic and no-reaction outcome for each patient's three visits. Ordinary generation uses [JSON controls](../config/generation.json); override them with `--config PATH`. Omit `--encounters-per-patient` for the one-visit default. See [decisions and scope](DALI-007-013.md). This command generates raw reality only.

## Persist and inspect reality in DuckDB

```bash
python -m hl7_demo.persist_reality --db output/dali.duckdb import output/dali-longitudinal-exercise.json
python -m hl7_demo.persist_reality --db output/dali.duckdb list
```

See [DALI-014](DALI-014.md) for schema, run-scoped identity, import/export and the exposure history view. The inherited main-schema storage remains unchanged; DALI's full-fidelity records live in the `dali_reality` schema. No new dependencies.

DuckDB names the database catalog after the file stem. For `output/dali.duckdb`, use `dali_reality.exposure_history` (or `dali.dali_reality.exposure_history`) in direct SQL. The persistence CLI resolves the catalog automatically. The filename stem `dali_reality` is reserved to prevent catalog/schema ambiguity.

## Local Streamlit workbench

```bash
python -m pip install -r requirements-ui.txt -c constraints.txt
python -m streamlit run medi_lacra_app.py --server.address 127.0.0.1
```

Select a **Workspace** in the sidebar. Use **Create or register a workspace** to create a named folder/database or register an existing `.duckdb` without moving it; the database path appears as metadata below. Select or create a **Run** to retain stage execution IDs, configuration snapshots and evidence references. Unregistered legacy mode still opens the pre-D.7 database and leaves existing CLI commands unchanged. Choose a destination and view below the workspace/run controls. **Generate dataset** exposes reality, documentation, attachments, FHIR and HAPI stages plus saved datasets and scenarios. **Inspect data** exposes reality, charts and FHIR tools. **Research evidence** exposes comparison, saved results, transformation executions and lineage inspection. **Utilities** exposes SQL, reference data, packages and mapping tools. Shared technical views retain their explicit execution controls; choosing a view does not submit data. The saved-run banner distinguishes saved references from the current inspection selection; stage settings and inherited references are displayed separately in the sidebar. Integrated cohort orchestration and ZIP export center are later checkpoints. See [DALI-015](DALI-015.md) and [D.7 log](D7-IMPLEMENTATION-LOG.md).

## Generate baseline clinical documentation

```bash
python -m documentation.inspect_documentation output/dali-longitudinal-exercise.json \
  --out output/dali-documentation.json \
  --evidence-out output/dali-documentation-evidence.json
```

The documentation file contains only the baseline recorded entities and templated notes. The separate evaluation manifest contains truth links and checksums. Same exact source snapshot and catalog yield identical output. No mutation at this stage. See [DALI-017–020](DALI-017-020.md).

## Attach and mutate clinical documentation

Keep the original reality and documentation JSONs. The attachment CLI generates a separate variant and mutation evidence:

```bash
python -m documentation.inspect_attachment output/dali-documentation.json config/attachment/missing_outcome.json --out output/dali-missing-outcome.json --evidence-out output/dali-missing-outcome-evidence.json
```

To inspect existing documentation in the workbench, import its source reality and then baseline+evidence into the same database:

```bash
python -m hl7_demo.persist_reality --db output/dali.duckdb import output/dali-longitudinal-exercise.json
python -m documentation.persist --db output/dali.duckdb import output/dali-documentation.json output/dali-documentation-evidence.json
python -m documentation.persist --db output/dali.duckdb list documentation
```

Launch Streamlit, choose the same DB, and use Clinical Workflow (Generate / Chart Review / Datasets) and Experiments (Configure / Compare / Datasets). Presets target the controlled three-patient exercise. Control preserves all 45 records; missing outcome removes three outcome records and updates their notes. See [DALI-021–024](DALI-021-024.md) for CLI, storage, audit and limitations. Clinical exports exclude evaluation manifests; the local database itself is not a security boundary.

## Reality workspace (consolidation)

Reality → Generate / Explore / Datasets. Start with the default three-patient controlled exercise, or switch to configurable population for manual generation parameters. Advanced JSON is optional. Saved datasets can be named, selected, imported, exported and loaded as a new generation draft. Dataset names are local presentation metadata; original reality IDs and checksums do not change. Utilities contains SQL Viewer and Reference Data. See [Reality consolidation](CONSOLIDATION-REALITY.md).

## Clinical Workflow workspace

Select the active reality, generate a named clinical dataset, then review the chart or inspect structured records. In Datasets, prepare a research ZIP (source reality, clinical JSON, CSV projections, evaluation evidence and checksummed manifest) or a clinical-only ZIP. Import a full research package into a new or existing database without regenerating the source. New documentation and attachments use the shared v2 note renderer; earlier runs remain intact. See [Clinical Workflow consolidation](CONSOLIDATION-CLINICAL-WORKFLOW.md).


## Experiments workspace

Select a reality and clinical dataset, choose a preset (or configure ordered
information changes), preview the result and explicitly apply it. Compare uses
a shared patient selector and clinical chart renderer; research differences are
separate from the recorded clinical chart. Datasets supports naming and portable
research ZIP export/restoration, including original reality, clinical baseline,
attached representation, configuration and evaluation evidence. Clinical-only
ZIPs exclude the baseline, reality and evaluation evidence.

Checkpoint B.3: owner local regression suite 80 passed at 789302e; targeted
mutations and lossless repeated restoration demonstrated. See
[Experiments consolidation and validation](CONSOLIDATION-EXPERIMENTS.md).

## SQL Viewer recovery

The result row limit does not bound query cost. Connections share a process-local lock, so an expensive SELECT can delay other workbench operations. Use scoped queries, filters and small results. If a query does not return, stop the Streamlit process from its terminal with Ctrl+C; if necessary, terminate that process using your operating system's process controls. Restart Streamlit and reopen the same database. Do not delete the database or start another writer as a recovery strategy. Forced process termination is a last resort; unsaved UI state can be lost. SQL Viewer has no separate cancellation service.

Verification and diagnostic downloads are timestamped in UTC. Verification timestamps describe completion of the attempted check, not archive export or download time. Runtime timestamps describe observation. Stored evidence consistency is not independent execution replay.
