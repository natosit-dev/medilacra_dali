# MediLacra DALI — CLI Cheat Sheet

**v0.1 · December 8, 2026 · Source checked against `main` (`939dad6`)**

Run from the repository root in WSL/Linux with the DALI Conda environment. Commands assume the established local setup, Docker Compose, curl and jq. Use synthetic data only. For installation and more detailed instructions, see [Usage](USAGE.md).

## 1. Environment and diagnostics

**Enter DALI**
```bash
cd ~/code/medilacra_dali
conda activate dali
```


**Check environment**
```bash
pwd
python --version
conda env list
```


**Check repository**
```bash
git status
git branch --show-current
git log -5 --oneline
```


**Check containers and listening ports**
```bash
docker ps -a
ss -lntp
```


**Find DALI databases and evidence**
```bash
ls -lh ~/dali-lab
ls -lh ~/dali-workspaces
```


**List registered workspaces**
```bash
python -c 'from dali_workspaces import list_workspaces; import json; print(json.dumps(list_workspaces(), indent=2))'
```


## 2. Services

| Service | Local port | Purpose |
|---|---:|---|
| Streamlit | 8502 (explicit launch below) | User interface |
| Matchbox | 8080 | FHIR transformation and validation |
| HAPI | 8090 | FHIR receiving repository |
| PostgreSQL | Internal | HAPI persistence |
| DuckDB | None | Local experimental data |

### Check services

**Matchbox**
```bash
curl -fsS http://localhost:8080/matchboxv3/fhir/metadata | jq
```


**HAPI**
```bash
curl -fsS http://localhost:8090/fhir/metadata | jq
```


**Streamlit**
```bash
curl -fsS http://localhost:8502/_stcore/health
```


### Start services

**Matchbox**
```bash
docker compose -p dali-transform \
  -f infrastructure/compose.matchbox.yml up -d
```


**HAPI and PostgreSQL**
```bash
docker compose -p dali-hapi \
  -f infrastructure/compose.hapi.yml up -d
```


### View service logs

**Matchbox**
```bash
docker compose -p dali-transform \
  -f infrastructure/compose.matchbox.yml logs --tail=50
```


**HAPI**
```bash
docker compose -p dali-hapi \
  -f infrastructure/compose.hapi.yml logs --tail=50
```


### Stop services
```bash
docker compose -p dali-transform \
  -f infrastructure/compose.matchbox.yml stop

docker compose -p dali-hapi \
  -f infrastructure/compose.hapi.yml stop
```

Do not use `down -v` unless you deliberately intend to delete associated persistent volumes.

## 3. Run DALI

**Update from main**
```bash
git switch main
git pull --ff-only
python -m pip install -r requirements-ui.txt -c constraints.txt
```

Do not discard local changes to force an update.

**Run regression tests**
```bash
python -m pytest -xq
```


**Launch Streamlit**
```bash
python -m streamlit run medi_lacra_app.py \
  --server.address 127.0.0.1 --server.port 8502
```

Open [DALI Workbench](http://localhost:8502). Stop Streamlit with `Ctrl+C`.

## 4. Generate clinical data

Synthetic reality → Clinical documentation → Attachments → Matchbox → FHIR Bundles → HAPI.

**Set an output location**
```bash
export STORE="$HOME/dali-lab/cli-$(date +%Y%m%dT%H%M%S)"
mkdir -p "$STORE"
```

Keep using the same shell or set `STORE` to the saved directory again.

### Generate synthetic reality only
```bash
python -m hl7_demo.inspect_reality \
  --patients 3 \
  --encounters-per-patient 3 \
  --seed 43 \
  --exercise-reactions \
  --out "$STORE/reality.json"
```


### Generate clinical documentation
```bash
python -m documentation.inspect_documentation \
  "$STORE/reality.json" \
  --out "$STORE/documentation.json" \
  --evidence-out "$STORE/documentation-evidence.json"
```


### Create a documentation variant
```bash
python -m documentation.inspect_attachment \
  "$STORE/documentation.json" \
  config/attachment/missing_outcome.json \
  --out "$STORE/attachment.json" \
  --evidence-out "$STORE/attachment-evidence.json"
```


## 5. Generate FHIR

These commands execute the controlled scenario pipeline from the beginning. They require Matchbox but do not require HAPI or the three manual generation steps above. They generate separate fixed scenario examples, not a transformation of the JSON files in section 4.

**Generate one scenario**
```bash
python -m dali_fhir.corpus --store "$STORE" --case C01
```


**Generate Nisha's two primary examples**
```bash
python -m dali_fhir.corpus --store "$STORE" \
  --case C02 --case C03
```


**Generate all 32 scenarios**
```bash
python -m dali_fhir.corpus --store "$STORE"
```

C03.05 and C06.13 are intentionally structurally invalid. An expected validation failure is not an experimental failure. Do not submit the invalid Bundles.

**Find generated FHIR Bundles**
```bash
find "$STORE" -name bundle.fhir.json
```


**Find verification reports**
```bash
find "$STORE" -name report.json
```


**Find research ZIPs**
```bash
find "$STORE" -name '*.zip'
```


**List available scenario definitions**
```bash
cat docs/CLINICAL-SCENARIO-REGISTER.md
```


## 6. Submit FHIR to HAPI

**Find saved transactions**
```bash
ls "$STORE/transaction-runs"
```


**Submit a saved transaction**

Replace `TRANSACTION_ID` with the actual saved transaction ID.
```bash
python -m dali_fhir.hapi_lab \
  --store "$STORE" submit-saved TRANSACTION_ID
```

This retains submission receipts and readback evidence. Use only a dedicated local synthetic-data receiver; submission can create or update resources.

## 7. Query HAPI

**Set endpoint**
```bash
export HAPI=http://127.0.0.1:8090/fhir
```


**Count patients**
```bash
curl -fsS "$HAPI/Patient?_summary=count" | jq '.total'
```


**Count allergies**
```bash
curl -fsS "$HAPI/AllergyIntolerance?_summary=count" | jq '.total'
```


**Retrieve patients**
```bash
curl -fsS "$HAPI/Patient" | jq
```


**Retrieve allergy records**
```bash
curl -fsS "$HAPI/AllergyIntolerance" | jq
```


**Retrieve medication administrations**
```bash
curl -fsS "$HAPI/MedicationAdministration" | jq
```


**Retrieve observations**
```bash
curl -fsS "$HAPI/Observation" | jq
```


**Retrieve a patient chart**

Replace `PATIENT_ID` with the resource ID. Requires server support for `$everything`.
```bash
curl -fsS "$HAPI/Patient/PATIENT_ID/\$everything" | jq
```

Ordinary FHIR searches return paginated results.

## 8. Inspect DuckDB

**Set database location**

Example from the original local lab; replace with your actual workspace database path. Confirm it exists first.
```bash
export DB="$HOME/dali-lab/dali-20261205T195650Z.duckdb"
ls -lh "$DB"
```


**List saved realities**
```bash
python -m hl7_demo.persist_reality --db "$DB" list
```


**List clinical documentation datasets**
```bash
python -m documentation.persist --db "$DB" list documentation
```


## 9. Help and command reference
```bash
python -m hl7_demo.inspect_reality --help
python -m hl7_demo.persist_reality --help
python -m documentation.inspect_documentation --help
python -m documentation.inspect_attachment --help
python -m dali_fhir --help
python -m dali_fhir.corpus --help
python -m dali_fhir.hapi_lab --help
python -m documentation.package_cli --help
```


## Quick mental reference

| I want to... | Tool |
|---|---|
| Generate patients | `hl7_demo.inspect_reality` |
| Store reality | `hl7_demo.persist_reality` |
| Generate clinical records | `documentation.inspect_documentation` |
| Manipulate clinical records | `documentation.inspect_attachment` |
| Transform individual data | `dali_fhir` |
| Generate controlled FHIR scenarios | `dali_fhir.corpus` |
| Submit and verify FHIR | `dali_fhir.hapi_lab` |
| Query persisted FHIR | `curl` |
| Inspect JSON | `jq` |
| Inspect everything visually | Streamlit |

---

D.7.1 workspace management is present on the source-checked revision. The later population orchestrator is not part of this cheat sheet. Commands checked against repository source and documentation, not freshly executed as a complete runbook; local paths, ports and service availability may differ.
