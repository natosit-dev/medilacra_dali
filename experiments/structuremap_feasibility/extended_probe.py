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

from datetime import datetime, timezone
from zoneinfo import ZoneInfo
import copy

def eastern(text):
    """Proposed adapter, not a Matchbox operation. Reject unresolved wall times."""
    dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    zone = ZoneInfo("America/New_York")
    if dt.tzinfo is None:
        candidates = [dt.replace(tzinfo=zone, fold=f) for f in (0,1)]
        valid = [x for x in candidates if x.astimezone(timezone.utc).astimezone(zone).replace(tzinfo=None) == dt]
        if not valid:
            raise ValueError("nonexistent local time")
        if len({x.utcoffset() for x in valid}) > 1:
            raise ValueError("ambiguous local time")
        dt = valid[0]
    return dt.astimezone(zone).isoformat()

def main():
    status, meta = req("metadata", "/metadata")
    assert ok(status) and meta.get("fhirVersion") == "4.0.1"
    read = lambda name: json.loads((P/name).read_text())
    model, cm, maps, cases = [read(x) for x in ("extended-model.json","conceptmap.json","extended-maps.json","extended-cases.json")]
    registrations = {}
    for label,obj in [("model",model),("conceptmap",cm),*maps.items()]:
        status, _ = req("install-"+label,"/"+obj["resourceType"],obj,"POST")
        registrations[label] = status
    save("registrations", registrations)
    summary = {}
    for name,case in cases.items():
        original = case["source"]
        source = copy.deepcopy(original)
        mapping = maps[case["map"]]
        save(name+"-original",original)
        row = {"map":case["map"],"map_version":mapping["version"],"registration_http":registrations[case["map"]]}
        if name.startswith("time_"):
            try:
                source["onset_at"] = eastern(source["onset_at"])
                row["adapter_value"] = source["onset_at"]
            except ValueError as exc:
                row.update(adapter_error=str(exc), transform_http=None, outcome="adapter_rejected")
                summary[name] = row
                continue
        query = urllib.parse.urlencode({"source":mapping["url"]})
        status,target = req(name+"-transform","/StructureMap/$transform?"+query,source,"POST")
        row.update(transform_http=status, target_type=target.get("resourceType") if isinstance(target,dict) else None)
        if ok(status) and isinstance(target,dict):
            # Record observed values, never repair target data.
            row["observed"] = {k:target[k] for k in ("id","patient","type","clinicalStatus","reaction","extension","onsetDateTime") if k in target}
            if target.get("resourceType")=="AllergyIntolerance":
                vs, outcome = req(name+"-validate","/AllergyIntolerance/$validate",target,"POST")
                row["validate_http"] = vs
                row["validation_issues"] = [{"severity":i.get("severity"),"diagnostics":i.get("diagnostics","")[:500]} for i in outcome.get("issue",[]) if i.get("severity") in ("error","fatal","warning")] if isinstance(outcome,dict) else []
        summary[name] = row
        save("extended-summary",summary)
    # These expectations are separate from map rules. Unknown behavior remains visible.
    def obs(name): return summary[name].get("observed",{})
    def status_code(name): return obs(name).get("clinicalStatus",{}).get("coding",[{}])[0].get("code")
    actual = obs("nested").get("reaction",[])
    checks = {
        "nested_two": len(actual)==2 and [(r.get("manifestation",[{}])[0].get("coding",[{}])[0].get("code"),r.get("severity")) for r in actual]==[("126485001","mild"),("41291007","severe")],
        "nested_missing_not_repaired": summary["nested_missing"].get("transform_http")==200 and len(obs("nested_missing").get("reaction",[]))==1 and "manifestation" not in obs("nested_missing")["reaction"][0],
        "default_off": summary["default_off"].get("transform_http")==200 and "clinicalStatus" not in obs("default_off"),
        "default_on": status_code("default_on")=="active",
        "extension": any(e.get("url")== "https://natosit-dev.github.io/medilacra_dali/fhir/StructureDefinition/UnmappedSourceProbe" and e.get("extension")==[{"url":"field","extension":[{"url":"path","valueString":"information_source"},{"url":"value","valueString":"patient_report"}]}] for e in obs("extension").get("extension",[])),
        "concept_translation": obs("concept_mapped").get("type")=="allergy",
        "reference": obs("reference_allergy").get("patient",{}).get("reference")=="Patient/"+str(obs("reference_patient").get("id")),
        "winter": obs("time_winter").get("onsetDateTime")=="2026-01-15T10:00:00-05:00",
        "summer": obs("time_summer").get("onsetDateTime")=="2026-07-15T10:00:00-04:00",
        "ambiguous": summary["time_ambiguous"].get("adapter_error")=="ambiguous local time",
        "nonexistent": summary["time_nonexistent"].get("adapter_error")=="nonexistent local time"
    }
    save("extended-summary",summary)
    save("checks",checks)
    print(json.dumps({"registrations":registrations,"cases":summary,"checks":checks},indent=2))
    return 0 if all(checks.values()) else 1

if __name__=="__main__":
    raise SystemExit(main())
