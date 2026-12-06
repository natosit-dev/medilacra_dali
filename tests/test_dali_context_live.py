"""Actual Matchbox context transforms and independent output checks for all current scenarios."""
import os
from copy import deepcopy
import pytest
from documentation.scenarios import prepare,scenario_catalog
from dali_fhir.context import context_rows,project_context
from dali_fhir.context_execution import transform_context
from dali_fhir.context_verification import verify_context
from transformation.matchbox import DEFAULT_BASE
from transformation.packages import ExecutionStore,export_package,inspect_package
from transformation.registry import read_json,digest

pytestmark=pytest.mark.skipif(os.getenv("DALI_MATCHBOX_LIVE")!="1",reason="requires disposable live Matchbox")
BASE=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def test_context_corpus_live(tmp_path):
    store=tmp_path/"context"
    totals={"scenarios":0,"resources":0,"assertions":0}
    fixed={}
    for case in scenario_catalog():
        reality,_,_,attachment,_,report=prepare(case)
        assert report["passed"]
        projection=project_context(attachment,context_rows(reality))
        result=transform_context(store,projection,BASE)
        print(case,"resources",len(result["resources"]),"checks",result["verification"]["assertion_count"],"passed",result["passed"],flush=True)
        assert result["passed"],(case,result)
        folder=store/"context-runs"/result["context_run_id"]
        assert digest(read_json(folder/"projection.json"))==result["projection_sha256"]
        assert read_json(folder/"result.json")==result
        for r in result["resources"]:
            kind=r["resourceType"]
            if kind in ("Organization","Location"):
                assert fixed.setdefault(kind,r)==r
        for row in result["executions"]:
            evidence=ExecutionStore(store).get(row["execution_id"])
            assert digest(evidence["target"])==row["target_sha256"]
            assert inspect_package(export_package(evidence))==evidence
        totals["scenarios"]+=1
        totals["resources"]+=len(result["resources"])
        totals["assertions"]+=result["verification"]["assertion_count"]
        if case=="C01":
            changed=deepcopy(result["resources"])
            enc=next(r for r in changed if r["resourceType"]=="Encounter")
            enc["subject"]["reference"]="Patient/wrong"
            assert not verify_context(projection,changed)["passed"]
            changed=deepcopy(result["resources"])
            next(r for r in changed if r["resourceType"]=="Patient")["deceasedBoolean"]=True
            assert not verify_context(projection,changed)["passed"]
            repeat=transform_context(store,projection,BASE)
            assert repeat["passed"] and repeat["resources"]==result["resources"]
    print("D.2 corpus totals:",totals,flush=True)
    assert totals["scenarios"]==32
