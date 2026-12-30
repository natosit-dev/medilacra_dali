"""Independent D.2 context boundary and identity contracts."""
from copy import deepcopy
from pathlib import Path
from datetime import datetime
import pytest
from documentation.scenarios import prepare,scenario_catalog,run as run_scenario
from documentation.generators import snapshot_tables
from dali_fhir.context import (context_rows,project_context,load_policy,load_fixture,
                               from_db,PATIENT_FIELDS,ENCOUNTER_FIELDS)
from dali_fhir.identity import resource_id
from dali_fhir.temporal import normalize_datetime
from dali_fhir.context_execution import artifacts
from dali_fhir.context_verification import verify_context
from transformation.registry import digest

@pytest.fixture(scope="module")
def corpus():
    return {case:prepare(case) for case in scenario_catalog()}

def test_all_current_scenarios_context_contract(corpus):
    assert len(corpus)==32
    fixed={}
    scopes={}
    for case,(reality,baseline,doc,attachment,mutation,report) in corpus.items():
        assert report["passed"],case
        before=(digest(reality),digest(attachment))
        p=project_context(attachment,context_rows(reality))
        assert not p["unresolved"],(case,p["unresolved"])
        assert project_context(attachment,context_rows(reality))==p
        assert before==(digest(reality),digest(attachment))
        rows={r["documentation_id"]:r for t in snapshot_tables(attachment) for r in attachment[t]}
        assert {x["documentation_id"]:x["assertion"] for x in p["clinical_assertions"]}==rows
        actual_patients={x["source_key"] for x in p["sources"] if x["resource_type"]=="Patient"}
        actual_encounters={x["source_key"] for x in p["sources"] if x["resource_type"]=="Encounter"}
        assert actual_patients=={r["patient_id"] for r in rows.values()}
        assert actual_encounters=={r["encounter_id"] for r in rows.values() if r["encounter_id"] is not None}
        actual_actors={x["source_key"] for x in p["sources"] if x["resource_type"]=="Practitioner"}
        assert actual_actors=={r[f] for r in rows.values() for f in ("author_id","reporter_id","administering_actor_id") if r.get(f) and r[f]!=r["patient_id"]}
        refs={x["resource_type"]+"/"+x["source"]["fhir_id"] for x in p["sources"]}
        assert all(ref in refs for row in p["clinical_assertions"] for ref in row["references"].values())
        assert len({(x["target_type"],x["fhir_id"]) for x in p["clinical_assertions"]})==len(rows)
        assert len([x for x in p["sources"] if x["resource_type"] in ("Organization","Location")])==2
        for x in p["sources"]:
            kind=x["resource_type"]
            ident=x["source"]["fhir_id"]
            if kind in ("Organization","Location"):
                assert fixed.setdefault(kind,x["source"])==x["source"]
            else:
                assert x["identity_scope"]==attachment["attachment_run_id"]
                assert scopes.setdefault(ident,case)==case
            mapping,deps=artifacts(kind)
            assert mapping["structure"][0]["url"]==deps[0]["url"]
            model_fields={e["path"].split(".",1)[1] for e in deps[0]["snapshot"]["element"] if "." in e["path"]}
            assert set(x["source"])-{"resourceType"}<=model_fields

def test_hidden_reality_does_not_change_projection(corpus):
    reality,_,_,attachment,_,_=corpus["C01"]
    p=project_context(attachment,context_rows(reality))
    changed=deepcopy(reality)
    for table in ("patient_allergies","allergic_reactions","medication_orders","medication_administrations","medication_outcomes","medications","allergens","reactions"):
        changed[table]=[{"sentinel":"HIDDEN-CLINICAL-TRUTH"}]
    changed["generation"]={"sentinel":"PRIVATE-RESEARCH"}
    for row in changed["patients"]: row["ssn"]="PRIVATE-IDENTIFIER"
    for row in changed["encounters"]: row["account_number"]="PRIVATE-BILLING"
    assert project_context(attachment,context_rows(changed))==p
    assert all(set(x)<=set(PATIENT_FIELDS) for x in p["permitted_context"]["patients"])
    assert all(set(x)<=set(ENCOUNTER_FIELDS) for x in p["permitted_context"]["encounters"])
    with pytest.raises(ValueError,match="only patient and encounter"):
        project_context(attachment,changed)

def test_missing_context_is_not_invented(corpus):
    reality,_,_,attachment,_,_=corpus["C01"]
    context=context_rows(reality)
    context["patients"]=[]
    p=project_context(attachment,context)
    assert p["unresolved"]
    assert not any(x["resource_type"]=="Patient" for x in p["sources"])
    assert any(r["references"]["patient_id"] is None for r in p["clinical_assertions"])
    assert not verify_context(p,[])["passed"]

def test_identity_scope_and_grain():
    assert resource_id("dataset-a","Observation","reaction")!=resource_id("dataset-a","Observation","outcome")
    assert resource_id("dataset-a","Patient","p")!=resource_id("dataset-b","Patient","p")
    assert resource_id("dataset-a","Patient","p")!=resource_id("dataset-a","Practitioner","p")

@pytest.mark.parametrize("value,expected",[("2025-01-10 09:00:00","2025-01-10T09:00:00-05:00"),("2025-07-10 09:00:00","2025-07-10T09:00:00-04:00"),("2025-07-10T13:00:00Z","2025-07-10T09:00:00-04:00")])
def test_timezone(value,expected):
    assert normalize_datetime(value,load_policy()["timezone"])==expected

@pytest.mark.parametrize("value,reason",[("2025-03-09 02:30:00","Nonexistent"),("2025-11-02 01:30:00","Ambiguous")])
def test_dst_rejected(value,reason):
    with pytest.raises(ValueError,match=reason):
        normalize_datetime(value,load_policy()["timezone"])

def test_stored_attachment_path_and_ui(tmp_path,monkeypatch):
    db=str(tmp_path/"context.duckdb")
    receipt=run_scenario("C01",db)
    p=from_db(db,receipt["attachment_run_id"])
    reality,_,_,att,_,_=prepare("C01")
    assert p==project_context(att,context_rows(reality))
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("MEDILACRA_DB_PATH",db)
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"medi_lacra_app.py"),default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Inspect data").run()
    app.selectbox(key="d7_view:Inspect data").set_value("Clinical context").run()
    assert not app.exception and not app.error
    assert app.selectbox(key="context_attachment").value==receipt["attachment_run_id"]
