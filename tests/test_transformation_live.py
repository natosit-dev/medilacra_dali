"""Independent checks on actual Matchbox outputs. Opt in with DALI_MATCHBOX_LIVE=1."""
import os
from copy import deepcopy
import pytest
from dali_fhir.integration import example,run,replay
from transformation.matchbox import DEFAULT_BASE
from transformation.packages import ExecutionStore,export_package,restore_package

pytestmark=pytest.mark.skipif(os.getenv("DALI_MATCHBOX_LIVE")!="1",reason="requires disposable live Matchbox")
BASE=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def test_live_vertical_slice(tmp_path):
    root=tmp_path/"execution"
    results={}
    for name in ["default_off","default_on","nested","nested_missing","concept_mapped","concept_unmapped","reference_patient",
                 "preserve_absent","preserve_null","preserve_empty","preserve_status_null","preserve_unmapped","preserve_information"]:
        result=run(root,*example(root,name),base=BASE)
        print(name,result["transform_status"],result["validation"]["status"],result["error"],flush=True)
        assert result["transform_status"]=="success" and result["error"] is None, result
        assert result["validation"]["status"]!="unavailable",result["validation"]
        assert result["http_operations"] and len(result["effective_artifacts"])==len(result["artifacts"])
        results[name]=result
    def target(name): return results[name]["target"]
    assert results["default_off"]["source"]==results["default_on"]["source"]
    assert "clinicalStatus" not in target("default_off")
    assert target("default_on")["clinicalStatus"]["coding"][0]["code"]=="active"
    assert results["default_off"]["validation"]["status"]=="errors"
    assert results["default_on"]["validation"]["status"]=="no_errors"
    assert [(r["manifestation"][0]["coding"][0]["code"],r["severity"]) for r in target("nested")["reaction"]]==[("126485001","mild"),("41291007","severe")]
    assert "manifestation" not in target("nested_missing")["reaction"][0]
    assert results["nested_missing"]["validation"]["status"]=="errors"
    assert target("concept_mapped")["type"]=="allergy" and "type" not in target("concept_unmapped")
    assert target("reference_patient")["id"]=="synthetic-probe"
    for name,state,value in [("preserve_absent","absent",None),("preserve_null","null","null"),("preserve_empty","empty","[]"),
                             ("preserve_status_null","null","null"),("preserve_unmapped","present",None),("preserve_information","present",'"patient_report"')]:
        result=results[name]
        ex=target(name)["extension"][0]
        assert ex["url"].endswith("/UnmappedSourceProbe")
        actual={e["url"]:e["valueString"] for e in ex["extension"][0]["extension"]}
        assert actual["state"]==state and actual["path"]==result["configuration"]["preservation_paths"][0]
        if name=="preserve_absent": assert "value" not in actual
        elif name=="preserve_unmapped":
            import json
            assert json.loads(actual["value"])==result["source"]["local_classification"]
        else: assert actual["value"]==value
        if name=="preserve_status_null":
            assert "clinicalStatus" not in target(name)
            assert result["validation"]["status"]=="errors"
            assert any("ait-1" in i.get("diagnostics","") for i in result["validation"]["issues"])
        else:
            assert result["validation"]["status"]=="no_errors",result["validation"]
    restored=ExecutionStore(tmp_path/"restored")
    record=results["preserve_null"]
    data=export_package(record)
    assert restore_package(data,restored)==record["execution_id"]
    assert restore_package(data,restored)==record["execution_id"]
    assert restored.get(record["execution_id"])==record
    repeated,comparison=replay(root,record,BASE)
    print("Replay comparison:",comparison,flush=True)
    assert comparison["fingerprint_equal"] and comparison["target_equal"],comparison
    assert comparison["validation_equivalent"] and comparison["reproducible"],comparison
    # Exact validation summary equality is observational, not an acceptance gate.
    assert comparison["validation_equal"] == (record["validation"] == repeated["validation"])
    assert repeated["execution_id"]!=record["execution_id"]
