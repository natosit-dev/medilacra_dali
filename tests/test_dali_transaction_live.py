"""D.4 first complete patient transaction: actual engine, no server submission."""
import os
import io
import zipfile
from copy import deepcopy
import pytest
from documentation.scenarios import prepare
from dali_fhir.context import context_rows,project_context
from dali_fhir.transaction import run_transaction,load_transaction,resource_key
from dali_fhir.transaction_package import export_transaction,inspect_transaction
from transformation.registry import canonical,digest,parse_json
from transformation.matchbox import DEFAULT_BASE

pytestmark=pytest.mark.skipif(os.getenv("DALI_MATCHBOX_LIVE")!="1",reason="requires disposable live Matchbox")
BASE=os.getenv("DALI_MATCHBOX_BASE",DEFAULT_BASE)

def context_for(case):
    reality,_,_,attachment,_,report=prepare(case)
    assert report["passed"]
    return project_context(attachment,context_rows(reality))

def execute(root,ctx,variant):
    result=run_transaction(root,ctx,variant,BASE)
    print("D.4",variant,"entries",len(result["bundle"]["entry"]) if result["bundle"] else 0,
          "verification",result["verification"],"bundle validation",result["validation"]["status"],
          "submission candidate",result["submission_candidate"],"error",result["assembly_error"],flush=True)
    if result["validation"]["status"]!="no_errors":
        print("Bundle validation issues",result["validation"]["issues"],flush=True)
    assert result["passed"],result
    assert load_transaction(root,result["transaction_run_id"])==result
    raw=export_transaction(root,result["transaction_run_id"])
    assert inspect_transaction(raw)==result
    assert raw==export_transaction(root,result["transaction_run_id"])
    return result,raw

def test_c01_complete_patient_transaction(tmp_path):
    root=tmp_path/"transaction";ctx=context_for("C01")
    first,raw=execute(root,ctx,"workflow")
    assert first["submission_candidate"],first
    assert first["validation"]["status"]=="no_errors"
    assert len(first["bundle"]["entry"])==14
    assert first["verification"]["resource_counts"]=={"AllergyIntolerance":1,"Condition":1,"DocumentReference":1,"Encounter":1,"Location":1,"Medication":1,"MedicationAdministration":1,"MedicationRequest":1,"Observation":2,"Organization":1,"Patient":1,"Practitioner":2}
    assert all(e["resolved"] for e in first["verification"]["references"])
    assert first["verification"]["reference_count"]>20
    assert any("/valueReference/reference" in e["path"] for e in first["verification"]["references"])
    again,_=execute(root,ctx,"workflow")
    assert again["transaction_run_id"]!=first["transaction_run_id"]
    assert again["bundle_sha256"]==first["bundle_sha256"]
    assert canonical(again["bundle"])==canonical(first["bundle"])
    strict,_=execute(root,ctx,"strict")
    assert not strict["submission_candidate"]
    assert strict["validation"]["status"] in ("no_errors","errors"),strict
    workflow={resource_key(e["resource"]):e["resource"] for e in first["bundle"]["entry"]}
    comparison=deepcopy(workflow)
    changes=[]
    for key,r in comparison.items():
        k=r["resourceType"]
        field="intent" if k=="MedicationRequest" else "status" if k in ("MedicationAdministration","Observation","DocumentReference") else None
        if field:r.pop(field);changes.append((key,field))
    assert len(changes)==5
    assert comparison=={resource_key(e["resource"]):e["resource"] for e in strict["bundle"]["entry"]}
    # Tamper raw bundle while retaining manifest: package must be rejected.
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        out=io.BytesIO()
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as bad:
            for name in z.namelist():
                body=z.read(name)
                if name=="bundle.fhir.json":
                    obj=parse_json(body);obj["entry"].pop();body=canonical(obj)
                bad.writestr(name,body)
    with pytest.raises(ValueError,match="checksum"):inspect_transaction(out.getvalue())
    print("D.4 C01 payload SHA256",first["bundle_sha256"],"references",first["verification"]["reference_count"],"assertions",first["verification"]["assertion_count"],"archive bytes",len(raw),flush=True)
