"""Full 32-case actual-engine corpus plus independent negative controls."""
import os
from copy import deepcopy
import pytest
from dali_fhir.corpus import run_corpus
from dali_fhir.corpus_verification import verify_case,RESIDUAL
from transformation.registry import read_json
from transformation.matchbox import DEFAULT_BASE

pytestmark=pytest.mark.skipif(os.getenv("DALI_MATCHBOX_LIVE")!="1",reason="requires pinned local Matchbox")
BASE=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def test_all_fhir_scenarios(tmp_path):
    root=tmp_path/"d5"
    report=run_corpus(root,BASE)
    assert report["full_corpus"]
    assert report["totals"]["cases"]==32 and report["totals"]["source_assertions"]==732
    assert report["passed"],[(r["case_id"],r.get("error"),r.get("failed_fhir_checks"),r.get("validation_contract")) for r in report["cases"] if not r["passed"]]
    assert sum(r["submission_candidate"] for r in report["cases"])==30
    folder=root/"corpus-runs"/report["corpus_run_id"]
    source=read_json(folder/"C01"/"attachment.json")
    bundle=read_json(folder/"C01"/"bundle.fhir.json")
    def resource(b,kind):return next(e["resource"] for e in b["entry"] if e["resource"]["resourceType"]==kind)
    # These checks are against the independent source contract, not D.4 hashes.
    controls=[]
    changed=deepcopy(bundle);resource(changed,"AllergyIntolerance")["criticality"]="high";controls.append(("changed clinical value",changed))
    changed=deepcopy(bundle);resource(changed,"AllergyIntolerance")["deceasedBoolean"]=True;controls.append(("unexpected content",changed))
    changed=deepcopy(bundle);resource(changed,"MedicationRequest")["intent"]="plan";controls.append(("changed default",changed))
    changed=deepcopy(bundle);resource(changed,"MedicationAdministration")["medicationReference"]["reference"]="Medication/not-present";controls.append(("broken reference",changed))
    changed=deepcopy(bundle);resource(changed,"DocumentReference")["content"][0]["attachment"]["data"]="eA==";controls.append(("note loss",changed))
    changed=deepcopy(bundle);resource(changed,"MedicationAdministration")["effectiveDateTime"]="2024-07-10T09:20:00Z";controls.append(("changed instant",changed))
    changed=deepcopy(bundle);resource(changed,"AllergyIntolerance")["extension"]=[];controls.append(("residual loss",changed))
    changed=deepcopy(bundle);resource(changed,"AllergyIntolerance")["patient"]["reference"]="Patient/foreign";controls.append(("foreign patient",changed))
    for name,changed in controls:assert not verify_case("C01",source,changed)["passed"],name
    source=read_json(folder/"C09"/"attachment.json");bundle=read_json(folder/"C09"/"bundle.fhir.json")
    k=next(i for i,e in enumerate(bundle["entry"]) if e["resource"]["resourceType"]=="AllergyIntolerance")
    bundle["entry"].pop(k)
    assert not verify_case("C09",source,bundle)["passed"],"duplicate collapse"
