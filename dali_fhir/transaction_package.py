"""Portable D.4 research evidence, independent of the clinical exchange payload.

Checksums detect corruption, not authenticity. No extraction to filesystem.
"""
import base64
import hashlib
import io
import zipfile
from transformation.registry import canonical,digest,read_json,parse_json
from transformation.packages import ExecutionStore,check_record
from transformation.validation import summarize
from .transaction import transaction_folder,verify_bundle,expected_sources,resource_key
from .context_verification import verify_context
from .clinical_verification import verify_clinical

LIMIT=256*1024*1024
BASE_FILES={"context.json","clinical-projection.json","context-result.json","clinical-result.json","result.json"}
def sha(raw):return hashlib.sha256(raw).hexdigest()

def verify_http(op):
    raw=base64.b64decode(op["response_b64"],validate=True)
    if sha(raw)!=op["response_sha256"] or op["request_sha256"]!=(digest(op["request"]) if op["request"] is not None else None):
        raise ValueError("Bundle HTTP digest mismatch")
    try:payload=parse_json(raw)
    except (ValueError,UnicodeError):payload=None
    if payload!=op["payload"]:raise ValueError("Bundle HTTP payload mismatch")

def check_evidence(data):
    ctx=data["context.json"];proj=data["clinical-projection.json"];cr=data["context-result.json"];cl=data["clinical-result.json"];r=data["result.json"]
    scope=ctx["attachment_run_id"]
    if any(x["attachment_run_id"]!=scope for x in (proj,cr,cl,r)):
        raise ValueError("Attachment lineage mismatch")
    for name,obj in (("context",ctx),("projection",proj),("context_result",cr),("clinical_result",cl)):
        if digest(obj)!=r[name+"_sha256"]:raise ValueError("Aggregate digest mismatch: "+name)
    if (r["variant"]!=proj["variant"] or cl["variant"]!=proj["variant"] or
        cr["context_run_id"]!=r["context_run_id"] or cl["clinical_run_id"]!=r["clinical_run_id"] or
        cr["projection_sha256"]!=digest(ctx) or cl["context_sha256"]!=digest(ctx) or
        cl["projection_sha256"]!=digest(proj) or proj["context_sha256"]!=digest(ctx)):
        raise ValueError("Aggregate execution lineage mismatch")
    expected,patient=expected_sources(ctx,proj)
    wanted=set(BASE_FILES)
    for group,aggregate in (("context",cr),("clinical",cl)):
        rows=aggregate["executions"]
        actual={resource_key(x):x for x in aggregate["resources"]}
        seen=set()
        for entry in rows:
            eid=entry["execution_id"];name="executions/"+eid+".json"
            if name in wanted:raise ValueError("Duplicate execution evidence")
            wanted.add(name)
            record=data[name]
            if check_record(record)!=eid:raise ValueError("Execution ID mismatch")
            kind=entry["kind"] if group=="context" else next((x["target_type"] for x in proj["sources"] if x["source_key"]==entry["source_key"] and x["table"]==entry["table"]),None)
            items=[(k,i) for k,(g,i) in expected.items() if g==group and k.startswith(str(kind)+"/") and i["source_key"]==entry["source_key"] and (group=="context" or i["table"]==entry["table"])]
            if len(items)!=1:raise ValueError("Execution source membership mismatch")
            key,item=items[0]
            if key in seen:raise ValueError("Duplicate source execution")
            seen.add(key)
            target=record["target"]
            if (record["source"]!=item["source"] or record.get("execution_fingerprint")!=entry["execution_fingerprint"] or
                digest(target)!=entry["target_sha256"] or record["validation"]["status"]!=entry["validation_status"] or
                record["transform_status"]!=entry["transform_status"] or record["error"]!=entry["error"] or target!=actual.get(key)):
                raise ValueError("Execution evidence differs from aggregate: "+key)
            if group=="clinical" and entry["defaults"]!=record["configuration"]["defaults"]:raise ValueError("Default evidence mismatch")
            if target is not None:
                transforms=[o for o in record["http_operations"] if o["method"]=="POST" and o["path"].startswith("/StructureMap/$transform?")]
                if len(transforms)!=1 or transforms[0]["request"]!=record["projection"] or transforms[0]["payload"]!=target:
                    raise ValueError("Raw transform response mismatch")
                validates=[o for o in record["http_operations"] if o["path"]=="/"+target["resourceType"]+"/$validate"]
                if record["validation"]["status"] in ("no_errors","errors") and (len(validates)!=1 or validates[0]["request"]!=target or summarize(validates[0])!=record["validation"]):
                    raise ValueError("Raw resource validation mismatch")
        if seen!={k for k,(g,i) in expected.items() if g==group}:raise ValueError("Incomplete execution coverage")
    if cr["verification"]!=verify_context(ctx,cr["resources"]) or cl["verification"]!=verify_clinical(ctx,proj,cl["resources"]):
        raise ValueError("Resource verification evidence mismatch")
    ops=r["bundle_http_operations"]
    for op in ops:verify_http(op)
    bundle=r["bundle"]
    if bundle is not None:
        wanted.add("bundle.fhir.json")
        if data["bundle.fhir.json"]!=bundle or digest(bundle)!=r["bundle_sha256"]:raise ValueError("Bundle digest mismatch")
        if verify_bundle(bundle,ctx,proj,cr["resources"]+cl["resources"])!=r["verification"]:raise ValueError("Bundle verification evidence mismatch")
        validates=[o for o in ops if o["path"]=="/Bundle/$validate"]
        if r["validation"]["status"] in ("no_errors","errors") and (len(validates)!=1 or validates[0]["request"]!=bundle or summarize(validates[0])!=r["validation"]):
            raise ValueError("Raw Bundle validation mismatch")
    passed=bool(bundle is not None and r["verification"]["passed"] and cr["passed"] and cl["passed"] and not r["assembly_error"])
    candidate=bool(passed and r["validation"]["status"]=="no_errors" and not r["bundle_validation_error"] and all(e["validation_status"]=="no_errors" for e in cr["executions"]+cl["executions"]))
    if r["passed"]!=passed or r["submission_candidate"]!=candidate or r["server_submission"]!="not_attempted":raise ValueError("Transaction status inconsistent")
    if set(data)!=wanted:raise ValueError("Unexpected research inventory")
    return r

def export_transaction(root,attempt):
    folder=transaction_folder(root,attempt)
    data={name:read_json(folder/name) for name in sorted(BASE_FILES)}
    if data["result.json"]["transaction_run_id"]!=attempt:raise ValueError("Transaction ID mismatch")
    if data["result.json"]["bundle"] is not None:data["bundle.fhir.json"]=read_json(folder/"bundle.fhir.json")
    store=ExecutionStore(root)
    for name in ("context-result.json","clinical-result.json"):
        for e in data[name]["executions"]:
            eid=e["execution_id"];data["executions/"+eid+".json"]=store.get(eid)
    check_evidence(data)
    content={name:canonical(obj) for name,obj in data.items()}
    if sum(map(len,content.values()))>LIMIT:raise ValueError("Research package expanded size limit")
    manifest={"schema_version":1,"scope":"DALI transaction research evidence; not clinical exchange",
              "transaction_run_id":attempt,"files":{n:{"sha256":sha(b),"bytes":len(b)} for n,b in content.items()}}
    out=io.BytesIO()
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        for n,b in sorted({**content,"manifest.json":canonical(manifest)}.items()):
            info=zipfile.ZipInfo(n,date_time=(1980,1,1,0,0,0))
            z.writestr(info,b,compress_type=zipfile.ZIP_DEFLATED)
    return out.getvalue()

def inspect_transaction(raw):
    if len(raw)>LIMIT:raise ValueError("Research package size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist();names={i.filename for i in infos}
        if len(names)!=len(infos) or "manifest.json" not in names or sum(i.file_size for i in infos)>LIMIT:raise ValueError("Invalid research inventory or size")
        manifest=parse_json(z.read("manifest.json"))
        if manifest.get("schema_version")!=1 or set(manifest["files"])!=names-{"manifest.json"}:raise ValueError("Manifest inventory mismatch")
        data={}
        for n,m in manifest["files"].items():
            b=z.read(n)
            if m!={"sha256":sha(b),"bytes":len(b)}:raise ValueError("Research checksum mismatch: "+n)
            data[n]=parse_json(b)
        result=check_evidence(data)
        if manifest["transaction_run_id"]!=result["transaction_run_id"]:raise ValueError("Research transaction ID mismatch")
        return result
