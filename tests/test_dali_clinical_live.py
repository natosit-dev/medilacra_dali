"""Actual Matchbox D.3 vertical slices. All-case semantic contracts follow in D.5."""
import os
from copy import deepcopy
import pytest
from documentation.scenarios import prepare
from dali_fhir.context import project_context,context_rows
from dali_fhir.clinical_execution import transform_clinical
from dali_fhir.clinical_projection import project_clinical
from dali_fhir.clinical_verification import verify_clinical,read_residual
from transformation.matchbox import DEFAULT_BASE
from transformation.registry import digest,read_json
from transformation.packages import ExecutionStore,export_package,inspect_package

pytestmark=pytest.mark.skipif(os.getenv("DALI_MATCHBOX_LIVE")!="1",reason="requires disposable live Matchbox")
BASE=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def context_for(case):
    reality,_,_,attachment,_,report=prepare(case)
    assert report["passed"]
    return project_context(attachment,context_rows(reality))

def execute(store,case,variant="workflow"):
    context=context_for(case)
    result=transform_clinical(store,context,variant,BASE)
    print(case,variant,"resources",len(result["resources"]),"validation",result["validation_counts"],"checks",result["verification"],flush=True)
    assert result["passed"],result
    folder=store/"clinical-runs"/result["clinical_run_id"]
    assert digest(read_json(folder/"projection.json"))==result["projection_sha256"]
    assert read_json(folder/"result.json")==result
    for row in result["executions"]:
        evidence=ExecutionStore(store).get(row["execution_id"])
        assert digest(evidence["target"])==row["target_sha256"]
        assert inspect_package(export_package(evidence))==evidence
    return context,result

def test_clinical_live(tmp_path):
    store=tmp_path/"clinical"
    context,control=execute(store,"C01")
    assert len(control["resources"])==8
    assert control["validation_counts"]["no_errors"]==8,control
    _,strict=execute(store,"C01","strict")
    assert strict["validation_counts"]["errors"]>=5
    assert {r["id"] for r in control["resources"]}=={r["id"] for r in strict["resources"]}
    _,repeat=execute(store,"C01")
    assert repeat["resources"]==control["resources"]
    _,multi=execute(store,"C13.03")
    assert len([r for r in multi["resources"] if r["resourceType"]=="Medication"])==2
    assert multi["validation_counts"]["errors"]==0,multi
    for case,path in (("C06.13","/clinical_status"),("C06.01","/substance/code"),("C06.10","/reaction_details/0/manifestation/code")):
        _,result=execute(store,case)
        a=next(r for r in result["resources"] if r["resourceType"]=="AllergyIntolerance")
        assert read_residual(a)[path]["state"]=="absent"
        if case=="C06.13":
            assert "clinicalStatus" not in a
            assert result["validation_counts"]["errors"]>=1
    _,missing=execute(store,"C03.05")
    a=next(r for r in missing["resources"] if r["resourceType"]=="MedicationAdministration" and "medicationReference" not in r)
    assert read_residual(a)["/medication"]["state"]=="absent"
    assert missing["validation_counts"]["errors"]>=1
    p=project_clinical(context)
    changed=deepcopy(control["resources"])
    next(r for r in changed if r["resourceType"]=="AllergyIntolerance")["criticality"]="high"
    assert not verify_clinical(context,p,changed)["passed"]
    changed=deepcopy(control["resources"])
    next(r for r in changed if r["resourceType"]=="MedicationAdministration")["medicationReference"]["reference"]="Medication/wrong"
    assert not verify_clinical(context,p,changed)["passed"]
