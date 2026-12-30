"""Contract tests; live execution is separate from mock transport tests."""
from copy import deepcopy
import json
import zipfile
import io
import pytest
from dali_fhir.integration import seed,example
from transformation.registry import Registry,identify,digest,parse_json
from transformation.configuration import make_config,validate_config,ConfigStore
from transformation.evidence import state,project,pointer,correspondence
from transformation.matchbox import Matchbox
from transformation.execution import execute
from transformation.packages import ExecutionStore,export_package,restore_package,inspect_package

def test_seed_is_versioned_and_idempotent(tmp_path):
    registry,refs,examples=seed(tmp_path)
    assert len(refs)==13 and len(examples)==13
    assert seed(tmp_path)[1]==refs
    original=registry.get(refs["map_default_off"])
    modified=deepcopy(original); modified["name"]="Changed"
    with pytest.raises(ValueError,match="Canonical/version"):
        registry.add(modified)
    modified["version"]="next"
    assert registry.add(modified)["sha256"]!=refs["map_default_off"]
    assert registry.get(refs["map_default_off"])==original
    with pytest.raises(ValueError):
        registry.get("../bad")
    with pytest.raises(ValueError,match="Duplicate"):
        parse_json('{"a":1,"a":2}')

def test_defaults_bound_to_executable_map(tmp_path):
    off,*_,off_config=example(tmp_path,"default_off")
    on,*_,on_config=example(tmp_path,"default_on")
    assert off_config["defaults"]==[]
    assert len(on_config["defaults"])==1 and on_config["defaults"][0]["value"]=="active"
    bad=deepcopy(on_config); bad["defaults"]=[]
    with pytest.raises(ValueError,match="defaults disagree"):
        validate_config(bad,on)
    store=ConfigStore(tmp_path)
    store.save(off_config,off)
    assert store.list()==[off_config]
    change=deepcopy(off_config); change["preservation_paths"]=["x"]
    with pytest.raises(ValueError,match="version"):
        store.save(change,off)

def test_source_states_not_truthy_coercion():
    assert state({},"a")=={"path":"a","state":"absent"}
    assert state({"a":None},"a")["value_json"]=="null"
    assert state({"a":[]},"a")["state"]=="empty"
    assert state({"a":False},"a")["state"]=="present"
    assert state({"a":0},"a")["state"]=="present"
    assert pointer({"a":None},"/a")!=pointer({},"/a")
    assert pointer({"a/b":[{"~":4}]},"/a~1b/0/~0")["value"]==4
    original={"a":None}
    projected,ops=project(original,{"preservation_paths":["a"]})
    assert original=={"a":None} and projected["preservation"]==[state(original,"a")]
    assert ops[0]["evidence_type"]=="adapter_operation"

class FixtureEngine:
    """Not an actual transformation engine; supplies fixed target/validation fixtures."""
    def __init__(self,fail=False):
        self.operations=[]
        self.fail=fail
    def metadata(self):
        return {"fhir_version":"4.0.1","software":{"name":"fixture"}}
    def register(self,resource):
        if self.fail: raise RuntimeError("registration error fixture")
        return deepcopy(resource)
    def transform(self,mapping,source):
        return {"status":200,"payload":{"resourceType":"AllergyIntolerance","patient":{"reference":"Patient/synthetic-probe"}}}
    def validate(self,target):
        return {"status":200,"payload":{"resourceType":"OperationOutcome","issue":[{"severity":"error","diagnostics":"ait-1 fixture"}]}}

def test_execution_evidence_package_replay_identity(tmp_path):
    mapping,deps,source,config=example(tmp_path,"default_off")
    a=execute(FixtureEngine(),mapping,deps,source,config)
    b=execute(FixtureEngine(),mapping,deps,source,config)
    assert a["execution_id"]!=b["execution_id"] and a["execution_fingerprint"]==b["execution_fingerprint"]
    assert a["transform_status"]=="success" and a["validation"]["status"]=="errors"
    assert a["field_level_engine_trace"]=="unavailable"
    store=ExecutionStore(tmp_path)
    store.save(a); store.save(a)
    assert store.get(a["execution_id"])==a
    packed=export_package(a)
    assert export_package(a)==packed and inspect_package(packed)==a
    restored=ExecutionStore(tmp_path/"restored")
    assert restore_package(packed,restored)==a["execution_id"]
    assert restore_package(packed,restored)==a["execution_id"]
    assert restored.get(a["execution_id"])==a
    altered=deepcopy(a); altered["source"]["patient_id"]="other"
    with pytest.raises(ValueError):
        store.save(altered)
    bad=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(packed)) as z,zipfile.ZipFile(bad,"w") as out:
        for n in z.namelist():
            out.writestr(n,z.read(n)+b" " if n=="execution.json" else z.read(n))
    with pytest.raises(ValueError,match="checksum"):
        inspect_package(bad.getvalue())

def test_transport_failure_preserved(tmp_path):
    mapping,deps,source,config=example(tmp_path,"default_off")
    record=execute(FixtureEngine(fail=True),mapping,deps,source,config)
    assert record["transform_status"]=="failed" and record["error"]=="registration error fixture"
    assert record["target"] is None and record["validation"]["status"]=="not_run"
    assert inspect_package(export_package(record))==record

def test_missing_dependency_and_wrong_policy_fail_before_network(tmp_path):
    mapping,deps,source,config=example(tmp_path,"concept_mapped")
    with pytest.raises(ValueError,match="ConceptMap"):
        execute(FixtureEngine(),mapping,deps[:1],source,config)
    with pytest.raises(ValueError,match="Missing declared"):
        execute(FixtureEngine(),mapping,[],source,config)
    mapping,deps,source,config=example(tmp_path,"default_off")
    config["preservation_paths"]=["clinical_status"]
    with pytest.raises(ValueError,match="logical model"):
        execute(FixtureEngine(),mapping,deps,source,config)

def test_matchbox_server_collision_fails_closed(tmp_path,monkeypatch):
    mapping,*_=example(tmp_path,"default_off")
    adapter=Matchbox()
    other=deepcopy(mapping); other["version"]="different"
    monkeypatch.setattr(adapter,"lookup",lambda resource:[other])
    with pytest.raises(RuntimeError,match="collision"):
        adapter.register(mapping)
    other=deepcopy(mapping); other["name"]="different"
    monkeypatch.setattr(adapter,"lookup",lambda resource:[other])
    with pytest.raises(RuntimeError,match="differs"):
        adapter.register(mapping)
    with pytest.raises(ValueError):
        Matchbox("https://remote.example/fhir")

def test_workbench_navigation(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    monkeypatch.setenv("MEDILACRA_DB_PATH",str(tmp_path/"dali.duckdb"))
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"medi_lacra_app.py"),default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Utilities").run()
    app.selectbox(key="d7_view:Utilities").set_value("Mapping artifacts").run()
    assert not app.exception and not app.error
    app.selectbox(key="d7_view:Utilities").set_value("Mapping configuration").run()
    assert not app.exception and not app.error
    app.selectbox(key="d7_view:Utilities").set_value("Execute mapping").run()
    assert not app.exception and not app.error
    app.radio(key="d7_destination").set_value("Research evidence").run()
    app.selectbox(key="d7_view:Research evidence").set_value("Transformation executions").run()
    assert not app.exception and not app.error


def _matchbox_validation_fixture(ms=25):
    """Reduced fixture of the owner's observed Matchbox 4.1.21 replay report."""
    return {"status":"no_errors","terminology":"unverified","issues":[
        {"severity":"information","code":"informational",
         "diagnostics":f"Validation for profile http://hl7.org/fhir/StructureDefinition/AllergyIntolerance|4.0.1 (2019-11-01T09:29:23+11:00). Loaded packages: hl7.fhir.r4.core#4.0.1, hl7.terminology.r4#7.3.0. Duration: {ms/1000:.3f}s. powered by matchbox 4.1.21, hapi-fhir 8.12.1 and org.hl7.fhir.core 6.10.4. Validation parameters: CliContext{{txServer='n/a', fhirVersion='4.0.1'}}",
         "extension":[{"url":"http://matchbox.health/validation","extension":[
             {"url":"profile","valueUri":"http://hl7.org/fhir/StructureDefinition/AllergyIntolerance"},
             {"url":"profileVersion","valueUri":"4.0.1"},
             {"url":"total","valueDuration":{"unit":"ms","value":ms}},
             {"url":"validatorVersion","valueString":"powered by matchbox 4.1.21"},
             {"url":"txServer","valueUri":"n/a"},
             {"url":"sessionId","valueString":"-1984337159"},
             {"url":"package","valueString":"hl7.terminology.r4#7.3.0"}]}]},
        {"severity":"warning","code":"invariant","diagnostics":"Constraint failed: dom-6",
         "expression":["AllergyIntolerance"]},
        {"severity":"information","code":"informational","diagnostics":"No fatal or error issues detected, the validation has passed"}
    ]}

def test_validation_replay_distinguishes_telemetry_from_findings():
    from transformation.validation import compare_validation
    original=_matchbox_validation_fixture(25)
    replayed=_matchbox_validation_fixture(21)
    a,b=deepcopy(original),deepcopy(replayed)
    assert compare_validation(original,replayed)=={"validation_equal":False,"validation_equivalent":True}
    assert compare_validation(original,original)=={"validation_equal":True,"validation_equivalent":True}
    assert original==a and replayed==b

@pytest.mark.parametrize("change",["warning","remove_warning","extra_error","order","package","profile","validator","tx","session","unit","missing_total","unknown_metadata","diagnostic","status","terminology","unrecognized_info"])
def test_validation_replay_rejects_other_changes(change):
    from transformation.validation import compare_validation
    original=_matchbox_validation_fixture()
    replayed=_matchbox_validation_fixture(21)
    issue=replayed["issues"][0]
    children=issue["extension"][0]["extension"]
    if change=="warning": replayed["issues"][1]["diagnostics"]="Different warning"
    elif change=="remove_warning": replayed["issues"].pop(1)
    elif change=="extra_error": replayed["issues"].append({"severity":"error","code":"invalid"})
    elif change=="order": replayed["issues"].reverse()
    elif change=="package": children[-1]["valueString"]="other#1"
    elif change=="profile": children[1]["valueUri"]="4.0.2"
    elif change=="validator": children[3]["valueString"]="other"
    elif change=="tx": children[4]["valueUri"]="other"
    elif change=="session": children[5]["valueString"]="new"
    elif change=="unit": children[2]["valueDuration"]["unit"]="s"
    elif change=="missing_total": children.pop(2)
    elif change=="unknown_metadata": issue["extension"][0]["url"]="https://example.org/other"
    elif change=="diagnostic": issue["diagnostics"]=issue["diagnostics"].replace("txServer='n/a'","txServer='other'")
    elif change=="status": replayed["status"]="errors"
    elif change=="terminology": replayed["terminology"]="verified"
    elif change=="unrecognized_info": replayed["issues"][2]["diagnostics"]="Duration: 1s. powered by matchbox changed"
    assert not compare_validation(original,replayed)["validation_equivalent"]

def test_validation_unavailable_is_not_reproducible():
    from transformation.validation import compare_validation,summarize
    result=summarize(None)
    assert compare_validation(result,result)=={"validation_equal":True,"validation_equivalent":False}
