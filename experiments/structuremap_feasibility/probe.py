"""Disposable local Matchbox probe. No FHIR transformation implemented in Python."""
import argparse
import hashlib
import json
import pathlib
import time
import urllib.request
import urllib.error
import urllib.parse

P = pathlib.Path(__file__).parent
ap = argparse.ArgumentParser()
ap.add_argument("--base", default="http://127.0.0.1:8080/matchboxv3/fhir")
ap.add_argument("--out", required=True, type=pathlib.Path)
a = ap.parse_args()
a.out.mkdir(parents=True, exist_ok=False)
def save(name, obj):
    (a.out / (name + ".json")).write_text(json.dumps(obj, indent=2) + "\n")
def req(name, path, body=None, method="GET", timeout=90):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(a.base+path, data=data, method=method, headers={"Accept":"application/fhir+json", "Content-Type":"application/fhir+json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as res:
            status, headers, raw = res.status, dict(res.headers), res.read()
    except urllib.error.HTTPError as exc:
        status, headers, raw = exc.code, dict(exc.headers), exc.read()
    except (OSError, urllib.error.URLError) as exc:
        status, headers, raw = 0, {}, str(exc).encode()
    (a.out / (name + ".body")).write_bytes(raw)
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = None
    save(name, {"method":method,"path":path,"request":body,"status":status,"headers":headers,"body_sha256":hashlib.sha256(raw).hexdigest()})
    return status, payload

def ok(status):
    return 200 <= status < 300

def main():
    for attempt in range(60):
        status, meta = req("metadata", "/metadata", timeout=10)
        if ok(status): break
        time.sleep(5)
    assert ok(status), "Matchbox not ready"
    assert meta.get("fhirVersion") == "4.0.1", meta.get("fhirVersion")
    model = json.loads((P/"logical-model.json").read_text())
    mapping = json.loads((P/"structuremap.json").read_text())
    for obj in (model,mapping):
        name = obj["resourceType"]
        status, result = req("install-"+name, "/"+name, obj, "POST")
        assert ok(status), f"{name} registration failed: {status}"
    query = urllib.parse.urlencode({"source":mapping["url"]})
    cases = json.loads((P/"fixtures.json").read_text())
    summary = {}
    for name, src in cases.items():
        status, target = req(name+"-transform","/StructureMap/$transform?"+query,src,"POST")
        checks = {}
        if ok(status) and isinstance(target,dict) and target.get("resourceType")=="AllergyIntolerance":
            checks["patient"] = target.get("patient",{}).get("reference")=="Patient/synthetic-probe"
            checks["type"] = target.get("type")=="allergy"
            checks["verification"] = target.get("verificationStatus",{}).get("coding",[{}])[0].get("code")=="confirmed"
            checks["clinical_status"] = ("clinicalStatus" not in target if name=="missing_status" else target.get("clinicalStatus",{}).get("coding",[{}])[0].get("code")=="active")
            coding = target.get("code",{}).get("coding",[])
            checks["coding_exact"] = len(coding)==1 and coding[0]==src["substance"]
            vstatus, outcome = req(name+"-validate","/AllergyIntolerance/$validate",target,"POST")
            issues = outcome.get("issue",[]) if isinstance(outcome,dict) else []
        else:
            vstatus, issues = None, []
        summary[name]={"transform_http":status,"checks":checks,"preserved":bool(checks) and all(checks.values()),"validate_http":vstatus,"validation_issues":issues}
        save("summary", summary)
    print(json.dumps(summary,indent=2))
    return 0 if all(x["preserved"] for x in summary.values()) else 1

if __name__ == "__main__":
    raise SystemExit(main())
