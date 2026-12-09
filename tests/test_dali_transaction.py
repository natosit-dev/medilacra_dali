"""Bounded transaction assembly tests, independent of Matchbox availability."""
from copy import deepcopy
from pathlib import Path
import pytest
from documentation.scenarios import prepare,run as run_scenario
from dali_fhir.context import context_rows,project_context
from dali_fhir.clinical_projection import project_clinical
from dali_fhir.transaction import assemble,verify_bundle,expected_sources,FULL_URL_BASE
from transformation.registry import digest,canonical,parse_json

@pytest.fixture
def projected():
    reality,_,_,attachment,_,report=prepare("C01")
    assert report["passed"]
    context=project_context(attachment,context_rows(reality))
    projection=project_clinical(context)
    expected,patient=expected_sources(context,projection)
    # Synthetic minimal outputs for envelope unit tests, NOT clinical maps.
    resources=[]
    for key,(group,item) in expected.items():
        kind,rid=key.split("/")
        r={"resourceType":kind,"id":rid}
        if group=="clinical" and kind!="Medication":
            r["patient" if kind=="AllergyIntolerance" else "subject"]={"reference":patient}
        if kind=="Encounter":r["subject"]={"reference":patient}
        resources.append(r)
    return context,projection,resources

def test_assembly_exact_and_deterministic(projected):
    ctx,proj,rs=projected
    before=digest(rs)
    b=assemble(rs)
    assert len(b["entry"])==14
    assert b==assemble(list(reversed(rs)))
    assert digest(rs)==before
    assert verify_bundle(b,ctx,proj,rs)["passed"]
    assert all(e["fullUrl"]==FULL_URL_BASE+e["request"]["url"] and e["request"]["method"]=="PUT" for e in b["entry"])

@pytest.mark.parametrize("mutation",["duplicate","missing","modified","request","fullUrl","research","wrong_patient","external","extension","reordered"])
def test_negative_envelope_controls(projected,mutation):
    ctx,proj,rs=projected
    b=assemble(rs);e=b["entry"]
    if mutation=="duplicate":e.append(deepcopy(e[0]))
    elif mutation=="missing":e.pop()
    elif mutation=="modified":e[0]["resource"]["active"]=False
    elif mutation=="request":e[0]["request"]["method"]="POST"
    elif mutation=="fullUrl":e[0]["fullUrl"]="urn:uuid:"+e[0]["resource"]["id"]
    elif mutation=="research":b["research_expectations"]={"hidden":"truth"}
    elif mutation=="reordered":e.reverse()
    elif mutation in ("wrong_patient","external","extension"):
        # Change BOTH input and bundled resource to test closure independently
        # of the exact-copy check.
        allergy=next(r for r in rs if r["resourceType"]=="AllergyIntolerance")
        if mutation=="wrong_patient":allergy["patient"]["reference"]="Patient/other"
        elif mutation=="external":allergy["patient"]["reference"]="https://other.invalid/fhir/Patient/x"
        else:allergy["extension"]=[{"url":"urn:example","valueReference":{"reference":"Observation/missing"}}]
        b=assemble(rs)
    assert not verify_bundle(b,ctx,proj,rs)["passed"]

def test_duplicate_rejected_before_assembly(projected):
    _,_,rs=projected
    with pytest.raises(ValueError,match="Duplicate"):assemble(rs+[rs[0]])

def test_lineage_and_patient_grain(projected):
    ctx,proj,_=projected
    changed=deepcopy(proj);changed["attachment_run_id"]="other"
    with pytest.raises(ValueError,match="lineage"):expected_sources(ctx,changed)
    changed=deepcopy(ctx)
    patient=next(x for x in ctx["sources"] if x["resource_type"]=="Patient")
    extra=deepcopy(patient);extra["source"]["fhir_id"]="second"
    changed["sources"].append(extra)
    p=deepcopy(proj);p["context_sha256"]=digest(changed)
    with pytest.raises(ValueError,match="exactly one"):expected_sources(changed,p)

def test_transaction_ui(tmp_path,monkeypatch):
    db=str(tmp_path/"d4.duckdb")
    receipt=run_scenario("C01",db)
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("MEDILACRA_DB_PATH",db)
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"medi_lacra_app.py"),default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Generate dataset").run()
    app.selectbox(key="d7_view:Generate dataset").set_value("FHIR patient transaction").run()
    assert not app.exception and not app.error
    assert app.selectbox(key="transaction_attachment").value==receipt["attachment_run_id"]

def test_reference_verification_survives_canonical_roundtrip(projected):
    ctx,proj,rs=projected
    allergy=next(r for r in rs if r["resourceType"]=="AllergyIntolerance")
    observations=[r for r in rs if r["resourceType"]=="Observation"]
    # Insertion order intentionally differs from canonical JSON; list order remains significant.
    allergy["extension"]=[{"url":"urn:example","valueReference":{"reference":"Observation/"+r["id"]}} for r in observations]
    b=assemble(rs)
    before=verify_bundle(b,ctx,proj,rs)
    after=verify_bundle(parse_json(canonical(b)),parse_json(canonical(ctx)),parse_json(canonical(proj)),parse_json(canonical(rs)))
    assert before["passed"] and after==before
    edges=[e for e in before["references"] if e["source"]=="AllergyIntolerance/"+allergy["id"]]
    assert [e["path"] for e in edges]==["/extension/0/valueReference/reference","/extension/1/valueReference/reference","/patient/reference"]
    assert [e["target"] for e in edges[:2]]==["Observation/"+r["id"] for r in observations]
