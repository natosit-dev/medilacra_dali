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

import copy

def read(name):
    return json.loads((P/name).read_text())

def canonical(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False)

def state(row,key):
    if key not in row:
        return {"path":key,"state":"absent"}
    value = row[key]
    label = "null" if value is None else "empty" if value in ([],{}, "") else "present"
    return {"path":key,"state":label,"value_json":canonical(value)}

def issue_errors(payload):
    if not isinstance(payload,dict) or payload.get("resourceType")!="OperationOutcome":
        return ["unexpected validation response"]
    return [i.get("diagnostics",i.get("details",{}).get("text","")) for i in payload.get("issue",[]) if i.get("severity") in ("fatal","error")]

def install(label,obj):
    status,result = req("install-"+label,"/"+obj["resourceType"],obj,"POST")
    if not ok(status): raise RuntimeError(f"{label} registration failed: {status}")
    return result

def main():
    status,meta = req("metadata","/metadata")
    assert ok(status) and meta.get("fhirVersion")=="4.0.1"
    extension = read("source-state-extension.json")
    # Generate a real R4 snapshot; retain both attempted responses if needed.
    status,snapshot = req("snapshot","/StructureDefinition/$snapshot",
        {"resourceType":"Parameters","parameter":[{"name":"definition","resource":extension}]},"POST")
    if not (ok(status) and isinstance(snapshot,dict) and snapshot.get("snapshot",{}).get("element")):
        status,snapshot = req("snapshot-direct","/StructureDefinition/$snapshot",extension,"POST")
    assert ok(status) and isinstance(snapshot,dict) and snapshot.get("snapshot",{}).get("element"), "snapshot generation failed"
    save("extension-effective",snapshot)
    install("extension",snapshot)
    model,mapping = read("source-state-model.json"),read("source-state-map.json")
    install("state-model",model)
    install("state-map",mapping)
    originals = read("extended-cases.json")
    specs = {
        "absent":("nested_absent","reaction_details"),
        "null":("nested_null","reaction_details"),
        "empty":("nested_empty","reaction_details"),
        "status_null":("status_null","clinical_status"),
        "unmapped":("concept_unmapped","local_classification"),
        "unrepresented":("extension","information_source")
    }
    results,operations = {},[]
    for label,(case,key) in specs.items():
        original = copy.deepcopy(originals[case]["source"])
        source = copy.deepcopy(original)
        source["resourceType"]=model["type"]
        descriptor=state(original,key)
        source["preservation"]=[descriptor]
        save(label+"-original",original)
        save(label+"-projection",source)
        status,target=req(label+"-transform","/StructureMap/$transform?"+urllib.parse.urlencode({"source":mapping["url"]}),source,"POST")
        observed=[]
        if ok(status) and isinstance(target,dict):
            for ex in target.get("extension",[]):
                if ex.get("url")==extension["url"]:
                    for f in ex.get("extension",[]):
                        if f.get("url")=="field":
                            observed.append({e["url"]:e.get("valueString") for e in f.get("extension",[])})
        expected={"path":key,"state":descriptor["state"]}
        if "value_json" in descriptor: expected["value"]=descriptor["value_json"]
        vs,outcome=req(label+"-validate","/AllergyIntolerance/$validate",target,"POST") if ok(status) else (None,None)
        errors=issue_errors(outcome)
        expected_error=label=="status_null"
        check=ok(status) and target.get("resourceType")=="AllergyIntolerance" and observed==[expected] and ok(vs) and (len(errors)==0 if not expected_error else len(errors)==1 and "ait-1" in errors[0])
        # Verify native representation was not invented.
        if label in ("absent","null","empty"): check=check and "reaction" not in target
        if label=="status_null": check=check and "clinicalStatus" not in target
        results[label]={"transform_http":status,"validate_http":vs,"errors":errors,"source_state":descriptor,"observed":observed,"pass":bool(check)}
        operations.append({"schema_version":1,"case":label,"mapping":{"url":mapping["url"],"version":mapping["version"],"sha256":hashlib.sha256((P/"source-state-map.json").read_bytes()).hexdigest()},"source":descriptor,"target":{"resource_type":"AllergyIntolerance","path":"extension[field]","observed":observed},"operation":"preserve_source_state","evidence_type":"observed_correspondence","outcome":"preserved" if observed==[expected] else "not_preserved"})
        save("summary",results)
    (a.out/"operations.jsonl").write_text("".join(canonical(x)+"\n" for x in operations))
    print(json.dumps(results,indent=2))
    return 0 if all(x["pass"] for x in results.values()) else 1

if __name__=="__main__":
    raise SystemExit(main())
