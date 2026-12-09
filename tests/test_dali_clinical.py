"""Projection contracts: independently inspect current source records and logical models."""
from copy import deepcopy
from pathlib import Path
from base64 import b64decode
import json
import pytest
from documentation.scenarios import prepare,scenario_catalog,run as run_scenario
from dali_fhir.context import project_context,context_rows
from dali_fhir.clinical_projection import project_clinical,residual_entry
from dali_fhir.clinical_execution import artifacts
from transformation.configuration import map_defaults
from transformation.registry import digest

@pytest.fixture(scope="module")
def corpus():
    contexts={}
    for case in scenario_catalog():
        reality,_,_,attachment,_,report=prepare(case)
        assert report["passed"],case
        contexts[case]=project_context(attachment,context_rows(reality))
    return contexts

def rows(p,table):return [x["source"] for x in p["sources"] if x["table"]==table]
def res(s,path):return next(x for x in s["residual"] if x["path"]==path)

def test_all_32_clinical_projections(corpus):
    assert len(corpus)==32
    for case,c in corpus.items():
        before=digest(c)
        p=project_clinical(c)
        assert project_clinical(c)==p
        assert digest(c)==before
        assert p["context_sha256"]==before
        a={x["documentation_id"]:x for x in c["clinical_assertions"]}
        actual={x["source_key"]:x for x in p["sources"] if x["table"]!="medication"}
        assert set(actual)==set(a),case
        assert len({x["source"]["fhir_id"] for x in p["sources"]})==len(p["sources"]),case
        for key,item in actual.items():
            assert item["source"]["fhir_id"]==a[key]["fhir_id"]
            assert item["target_type"]==a[key]["target_type"]
            assert item["source"]["patient_reference"]==a[key]["references"]["patient_id"]
            assert item["source"]["source_identifier"]==key
            assert len({r["path"] for r in item["source"].get("residual",[])})==len(item["source"].get("residual",[])),(case,key)
            # Every residual's JSON payload must match the source at its pointer;
            # preserve absent vs null vs empty and do not introduce hidden content.
            for r in item["source"].get("residual",[]):
                value=a[key]["assertion"]
                present=True
                for token in r["path"].split("/")[1:]:
                    try:value=value[int(token)] if isinstance(value,list) else value[token]
                    except (KeyError,IndexError,TypeError,ValueError):present=False;break
                if r["state"]=="absent":
                    assert not present and "value_json" not in r,(case,r)
                else:
                    assert present and json.loads(r["value_json"])==value,(case,r)
        for item in p["sources"]:
            mapping,deps=artifacts(item["table"],"workflow")
            assert mapping["structure"][-1]["url"].endswith("/"+item["target_type"])
            model=deps[-1]
            assert item["source"]["resourceType"]==model["type"]
            top={e["path"].split(".")[1] for e in model["snapshot"]["element"] if e["path"].count(".")==1}
            assert set(item["source"])-{"resourceType"}<=top,(case,item["table"])

def test_c01_distinct_grains_and_no_inference(corpus):
    c=corpus["C01"];p=project_clinical(c)
    assert len(p["sources"])==8
    allergy=rows(p,"recorded_allergies")[0]
    reaction=rows(p,"recorded_reactions")[0]
    outcome=rows(p,"recorded_outcomes")[0]
    assert allergy["substance_concept"]["coding"][0]["code"]=="723"
    assert reaction["observation_value"]["coding"][0]["code"]=="126485001"
    assert reaction["fhir_id"]!=outcome["fhir_id"]
    assert outcome["observation_value"]["coding"][0]["code"]=="allergic_reaction"
    assert outcome["reporter_reference"].startswith("Patient/")
    assert reaction["reporter_reference"].startswith("Practitioner/")
    assert res(outcome,"/reaction_documentation_id")["reference_value"]["reference"]=="Observation/"+reaction["fhir_id"]
    assert len(rows(p,"medication"))==1
    assert rows(p,"recorded_orders")[0]["medication_reference"]==rows(p,"recorded_administrations")[0]["medication_reference"]
    note=rows(p,"clinical_notes")[0]
    assert b64decode(note["note_data"]).decode()==next(x["assertion"]["text"] for x in c["clinical_assertions"] if x["table"]=="clinical_notes")

def test_defects_stay_defects(corpus):
    for case,path in [("C06.03","/substance"),("C06.07","/reaction_details"),("C06.11","/onset_at"),("C06.12","/verification_status"),("C06.13","/clinical_status"),("C06.15","/criticality")]:
        a=rows(project_clinical(corpus[case]),"recorded_allergies")[0]
        assert res(a,path)["state"]=="absent"
    a=rows(project_clinical(corpus["C06.01"]),"recorded_allergies")[0]
    assert res(a,"/substance/code")["state"]=="absent"
    assert res(a,"/substance/system")["state"]=="absent"
    assert "code" not in a["substance_concept"]["coding"][0]
    a=rows(project_clinical(corpus["C06.05"]),"recorded_allergies")[0]
    assert a["substance_concept"]["coding"][0]["code"]=="not-an-rxnorm-code"
    a=rows(project_clinical(corpus["C06.06"]),"recorded_allergies")[0]
    assert a["substance_concept"]["coding"][0]["code"]=="5640"
    assert a["substance_concept"]["coding"][0]["display"]=="Amoxicillin"
    a=rows(project_clinical(corpus["C06.10"]),"recorded_allergies")[0]
    assert res(a,"/reaction_details/0/manifestation/code")["state"]=="absent"
    p=project_clinical(corpus["C03.05"])
    missing=[s for s in rows(p,"recorded_administrations") if "medication_reference" not in s]
    assert len(missing)==1 and res(missing[0],"/medication")["state"]=="absent"
    assert missing[0]["order_reference"].startswith("MedicationRequest/")
    assert len(rows(project_clinical(corpus["C09"]),"recorded_allergies"))==2
    assert not rows(project_clinical(corpus["C13.02"]),"recorded_allergies")

def test_default_policy_in_executable_maps(corpus):
    workflow=project_clinical(corpus["C01"],"workflow")
    strict=project_clinical(corpus["C01"],"strict")
    assert workflow["sources"]==strict["sources"]
    for table,expected in workflow["policy"]["workflow_defaults"].items():
        m,_=artifacts(table,"workflow");strict_map,_=artifacts(table,"strict")
        assert {x["element"]:x["value"] for x in map_defaults(m)}==expected
        assert not map_defaults(strict_map)
        assert m["url"]!=strict_map["url"]

def test_residual_types_and_states():
    assert residual_entry("/x") == {"path":"/x","state":"absent"}
    assert residual_entry("/x",None)["state"]=="null"
    assert residual_entry("/x",[])["state"]=="empty"
    assert residual_entry("/x",False)["boolean_value"] is False
    assert residual_entry("/x",0)["integer_value"]==0
    assert residual_entry("/x",1.25)["decimal_value"]==1.25
    assert residual_entry("/x",{"code":"x"})["coding_value"]=={"code":"x"}
    assert json.loads(residual_entry("/x",{"x":[1,None]})["value_json"])=={"x":[1,None]}

def test_clinical_ui(tmp_path,monkeypatch):
    db=str(tmp_path/"d3.duckdb")
    receipt=run_scenario("C01",db)
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("MEDILACRA_DB_PATH",db)
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"medi_lacra_app.py"),default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Inspect data").run()
    app.selectbox(key="d7_view:Inspect data").set_value("Clinical mappings").run()
    assert not app.exception and not app.error
    assert app.selectbox(key="clinical_mapping_attachment").value==receipt["attachment_run_id"]
