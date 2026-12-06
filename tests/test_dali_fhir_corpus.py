"""Offline checks for independent FHIR observer and literal contract inventory."""
from copy import deepcopy
from pathlib import Path
import pytest
from documentation.scenarios import scenario_catalog,contract_for
from dali_fhir.corpus_verification import read_residuals,decode_bundle,RESIDUAL,POLICY
from transformation.registry import read_json

def test_corpus_contract_inventory():
    policy=read_json(POLICY)
    catalog=scenario_catalog()
    assert len(catalog)==policy["case_count"]==32
    assert sum(len(contract_for(c)["assertions"]) for c in catalog.values())==policy["source_assertion_count"]==732
    assert set(policy["expected_validation_errors"])=={"C03.05","C06.13"}
    for case in catalog.values():
        assert any(a["layer"]=="clinical" and a["assertion"]!="unchanged" for a in contract_for(case)["assertions"])

def extension(path,state,value=None,typed=None):
    import json
    leaves=[{"url":"path","valueString":path},{"url":"state","valueString":state}]
    if state!="absent":leaves.append({"url":"value","valueString":json.dumps(value)})
    if typed:leaves.append({"url":"typed",**typed})
    return {"url":RESIDUAL,"extension":[{"url":"field","extension":leaves}]}

def test_residual_state_and_conflict():
    r={"extension":[extension("/missing","absent"),extension("/empty","empty",[]),extension("/null","null",None),extension("/value","present",False,{"valueBoolean":False})]}
    rr=read_residuals(r)
    assert rr["/missing"][0]=="absent"
    assert rr["/empty"][:2]==("empty",[])
    assert rr["/null"][:2]==("null",None)
    assert rr["/value"][:2]==("present",False)
    changed=deepcopy(r);changed["extension"].append(deepcopy(r["extension"][0]))
    with pytest.raises(ValueError,match="Duplicate"):read_residuals(changed)
    changed={"extension":[extension("/value","present","a",{"valueString":"b"})]}
    with pytest.raises(ValueError,match="conflicts"):read_residuals(changed)

def test_duplicate_and_foreign_resource_rejected():
    r={"resourceType":"Medication","id":"a","code":{"coding":[{"code":"x"}]}}
    b={"resourceType":"Bundle","type":"transaction","entry":[{"resource":r},{"resource":r}]}
    with pytest.raises(ValueError,match="Duplicate"):decode_bundle(b)
    b["entry"]=[{"resource":{"resourceType":"ResearchStudy","id":"a"}}]
    with pytest.raises(ValueError,match="Unexpected resource type"):decode_bundle(b)
