"""Local receiver boundary and exact comparison tests; no live server needed."""
from copy import deepcopy
from pathlib import Path
import pytest
from dali_fhir.hapi import endpoint,compare_resource,gate,transaction_response,submit_archive
from transformation.registry import digest,read_json

@pytest.mark.parametrize("url",["https://127.0.0.1:8090/fhir","http://localhost:8090/fhir","http://example.org:8090/fhir","http://127.0.0.1:8090/fhir?x=y","http://user@127.0.0.1:8090/fhir","http://127.0.0.1:8090/matchboxv3/fhir"])
def test_remote_or_wrong_endpoint_rejected(url):
    with pytest.raises(ValueError,match="loopback"):endpoint(url)

def test_endpoint():assert endpoint("http://127.0.0.1:8090/fhir/")=="http://127.0.0.1:8090/fhir"

def test_storage_metadata_only():
    r={"resourceType":"Patient","id":"x","name":[{"text":"Synthetic"}]}
    actual={**r,"meta":{"versionId":"1","lastUpdated":"2026-12-06T01:00:00Z"}}
    assert compare_resource(r,actual)["passed"]
    assert compare_resource(r,actual)["normalized_sha256"]==digest(r)
    for change in ({"source":"urn:source"},{"tag":[{"code":"unexpected"}]},{"lastUpdated":"bad"}):
        bad=deepcopy(actual);bad["meta"].update(change)
        assert not compare_resource(r,bad)["passed"]
    bad=deepcopy(actual);bad["name"][0]["text"]="Different"
    assert not compare_resource(r,bad)["passed"]

def test_references_and_arrays_not_rewritten():
    r={"resourceType":"Observation","id":"x","subject":{"reference":"Patient/a"},"extension":[{"url":"a"},{"url":"b"}]}
    bad=deepcopy(r);bad["subject"]["reference"]="http://127.0.0.1:8090/fhir/Patient/a"
    assert not compare_resource(r,bad)["passed"]
    bad=deepcopy(r);bad["extension"].reverse()
    assert not compare_resource(r,bad)["passed"]

def control():
    b={"resourceType":"Bundle","type":"transaction","entry":[{"fullUrl":"https://dali.example.invalid/fhir/Patient/x","resource":{"resourceType":"Patient","id":"x"},"request":{"method":"PUT","url":"Patient/x"}}]}
    return {"passed":True,"submission_candidate":True,"variant":"workflow","bundle":b,"bundle_sha256":digest(b),"validation":{"status":"no_errors"}}

def test_submission_gate():
    r=control();assert set(gate(r))=={"Patient/x"}
    for k,v in (("passed",False),("submission_candidate",False),("variant","strict")):
        bad=deepcopy(r);bad[k]=v
        with pytest.raises(ValueError,match="submission candidate"):gate(bad)
    bad=deepcopy(r);bad["bundle"]["entry"][0]["request"]["method"]="POST"
    with pytest.raises(ValueError,match="checksum"):gate(bad)
    bad["bundle_sha256"]=digest(bad["bundle"])
    with pytest.raises(ValueError,match="PUT"):gate(bad)

def test_entry_receipt_validation():
    b=control()["bundle"]
    r={"status":200,"payload":{"resourceType":"Bundle","type":"transaction-response","entry":[{"response":{"status":"201 Created","location":"Patient/x/_history/1"}}]}}
    assert transaction_response(r,b)[0]["resource"]=="Patient/x"
    for change in ({"status":"400 Bad Request"},{"location":"Patient/other/_history/1"}):
        bad=deepcopy(r);bad["payload"]["entry"][0]["response"].update(change)
        with pytest.raises(ValueError):transaction_response(bad,b)

def test_corrupt_archive_blocked_before_http(tmp_path):
    r=submit_archive(tmp_path,b"not a zip")
    assert not r["passed"] and r["status"]=="not_submitted" and not r["http_operations"]
    assert read_json(tmp_path/"hapi-runs"/r["hapi_run_id"]/"result.json")==r

def test_hapi_ui_empty(tmp_path,monkeypatch):
    from streamlit.testing.v1 import AppTest
    monkeypatch.setenv("MEDILACRA_DB_PATH",str(tmp_path/"d6.duckdb"))
    app=AppTest.from_file(str(Path(__file__).resolve().parents[1]/"medi_lacra_app.py"),default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Generate dataset").run()
    app.selectbox(key="d7_view:Generate dataset").set_value("HAPI submission").run()
    assert not app.exception and not app.error
