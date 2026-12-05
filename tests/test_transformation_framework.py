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
    app.radio(key="category").set_value("Transformation").run()
    assert not app.exception and not app.error
    app.radio(key="transform_page").set_value("Configuration").run()
    assert not app.exception and not app.error
    app.radio(key="transform_page").set_value("Execute").run()
    assert not app.exception and not app.error
    app.radio(key="transform_page").set_value("Executions").run()
    assert not app.exception and not app.error
