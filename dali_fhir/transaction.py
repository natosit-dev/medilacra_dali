"""D.4: deterministic transaction envelope around unmodified D.2/D.3 outputs.

The current corpus is one patient per attachment. Reject other grains explicitly.
No submission to a FHIR server, no resource repair, no network identity discovery.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from uuid import UUID,uuid4
import re
from transformation.registry import canonical,digest,write_immutable,read_json
from transformation.matchbox import Matchbox,DEFAULT_BASE
from transformation.validation import summarize
from .context_execution import transform_context
from .clinical_execution import transform_clinical
from .clinical_projection import project_clinical
from .context_verification import verify_context
from .clinical_verification import verify_clinical

# A non-routable synthetic REST identity root. Relative references retain R4
# Bundle resolution semantics without rewriting any clinical resource.
FULL_URL_BASE="https://dali.example.invalid/fhir/"
KINDS=("Organization","Location","Practitioner","Patient","Encounter","Medication",
       "MedicationRequest","MedicationAdministration","Observation","AllergyIntolerance","Condition","DocumentReference")
ID=re.compile(r"[A-Za-z0-9.-]{1,64}")

def resource_key(resource):
    kind=resource.get("resourceType")
    rid=resource.get("id")
    if kind not in KINDS or not isinstance(rid,str) or not ID.fullmatch(rid):
        raise ValueError("Invalid or unsupported clinical resource identity")
    return kind+"/"+rid

def index_resources(resources):
    index={}
    for resource in resources:
        key=resource_key(resource)
        if key in index:raise ValueError("Duplicate logical resource: "+key)
        index[key]=resource
    return index

def pointers(node,path=""):
    if isinstance(node,dict):
        # JSON object member order is not semantic. Canonical persistence sorts
        # keys; traversal must agree before and after that round trip.
        for k in sorted(node):
            v=node[k]
            p=path+"/"+k.replace("~","~0").replace("/","~1")
            if k=="reference":yield p,v
            else:yield from pointers(v,p)
    elif isinstance(node,list):
        for i,v in enumerate(node):yield from pointers(v,path+"/"+str(i))

def expected_sources(context,projection):
    if context["attachment_run_id"]!=projection["attachment_run_id"] or digest(context)!=projection["context_sha256"]:
        raise ValueError("Clinical projection and context lineage disagree")
    expected={}
    for group,items in (("context",context["sources"]),("clinical",projection["sources"])):
        for item in items:
            kind=item["resource_type"] if group=="context" else item["target_type"]
            key=kind+"/"+item["source"]["fhir_id"]
            if key in expected:raise ValueError("Duplicate projected resource: "+key)
            expected[key]=(group,item)
    patients=[k for k in expected if k.startswith("Patient/")]
    if len(patients)!=1:raise ValueError("D.4 requires exactly one projected patient per attachment")
    return expected,patients[0]

def assemble(resources):
    index=index_resources(resources)
    if not index:raise ValueError("Empty resource inventory")
    ordered=sorted(index,key=lambda k:(KINDS.index(k.split("/")[0]),k))
    return {"resourceType":"Bundle","type":"transaction","entry":[
        {"fullUrl":FULL_URL_BASE+key,"resource":deepcopy(index[key]),"request":{"method":"PUT","url":key}}
        for key in ordered]}

def verify_bundle(bundle,context,projection,resources):
    """Independent envelope, identity, membership and exact resource checks.

    Every literal Reference.reference (including valueReference) must resolve
    inside the same Bundle. No external, contained, or conditional references
    are supported by this bounded experiment.
    """
    expected,patient=expected_sources(context,projection)
    original=index_resources(resources)
    errors=[];edges=[];checks=0
    def check(ok,label):
        nonlocal checks
        checks+=1
        if not ok:errors.append(label)
    check(set(bundle)=={"resourceType","type","entry"} and bundle.get("resourceType")=="Bundle" and bundle.get("type")=="transaction","Transaction envelope")
    entries=bundle.get("entry",[])
    if not isinstance(entries,list):raise ValueError("Invalid Bundle entries")
    check(set(original)==set(expected),"Source and output resource inventory")
    index={};urls={}
    for i,entry in enumerate(entries):
        if not isinstance(entry,dict) or not isinstance(entry.get("resource"),dict):
            check(False,"Invalid entry "+str(i));continue
        r=entry["resource"]
        key=resource_key(r)
        check(key not in index,"Duplicate resource "+key)
        index[key]=r
        full=entry.get("fullUrl")
        check(full==FULL_URL_BASE+key and full not in urls,"Unique REST fullUrl "+key)
        urls[full]=key
        check(set(entry)=={"resource","request","fullUrl"} and entry.get("request")=={"method":"PUT","url":key},"Exact PUT request "+key)
        check(r==original.get(key),"Resource unchanged "+key)
        if key in expected:
            group,item=expected[key]
            if group=="clinical" and item["table"]!="medication":
                field="patient" if item["table"]=="recorded_allergies" else "subject"
                check(r.get(field,{}).get("reference")==patient,"Patient membership "+key)
            if r["resourceType"]=="Encounter":
                check(r.get("subject",{}).get("reference")==patient,"Encounter membership "+key)
    check(set(index)==set(expected),"Complete Bundle inventory")
    check([resource_key(e["resource"]) for e in entries if isinstance(e,dict) and isinstance(e.get("resource"),dict)]==sorted(expected,key=lambda k:(KINDS.index(k.split("/")[0]),k)),"Deterministic entry order")
    for key,r in index.items():
        for path,ref in pointers(r):
            resolved=isinstance(ref,str) and ref in index and urls.get(FULL_URL_BASE+ref)==ref
            check(resolved,"Unresolved or nonlocal reference "+key+path+": "+str(ref))
            edges.append({"source":key,"path":path,"target":ref,"resolved":resolved})
    return {"passed":not errors,"assertion_count":checks,"failures":errors,"patient":patient,
            "resource_counts":dict(sorted(Counter(r["resourceType"] for r in index.values()).items())),
            "reference_count":len(edges),"references":edges}

def run_transaction(root,context,variant="workflow",base=DEFAULT_BASE):
    root=Path(root)
    projection=project_clinical(context,variant)
    expected_sources(context,projection) # reject unsupported grain before contacting engine
    attempt=str(uuid4())
    folder=root/"transaction-runs"/attempt
    write_immutable(folder/"context.json",canonical(context))
    write_immutable(folder/"clinical-projection.json",canonical(projection))
    ctx=transform_context(root,context,base)
    clinical=transform_clinical(root,context,variant,base)
    resources=ctx["resources"]+clinical["resources"]
    result={"schema_version":1,"transaction_run_id":attempt,"attachment_run_id":context["attachment_run_id"],
            "variant":variant,"context_sha256":digest(context),"projection_sha256":digest(projection),
            "context_result_sha256":digest(ctx),"clinical_result_sha256":digest(clinical),
            "context_run_id":ctx["context_run_id"],"clinical_run_id":clinical["clinical_run_id"],
            "bundle":None,"bundle_sha256":None,"verification":None,"validation":summarize(None),
            "bundle_http_operations":[],"bundle_validation_error":None,"assembly_error":None,
            "passed":False,"submission_candidate":False,"server_submission":"not_attempted"}
    # No partial Bundle silently exported as complete if resource execution failed.
    try:
        if not ctx["passed"] or not clinical["passed"]:
            raise ValueError("Context or clinical execution failed its acceptance checks")
        if ctx["attachment_run_id"]!=context["attachment_run_id"] or clinical["context_sha256"]!=digest(context) or clinical["projection_sha256"]!=digest(projection):
            raise ValueError("Execution lineage mismatch")
        bundle=assemble(resources)
        verification=verify_bundle(bundle,context,projection,resources)
        result["verification"]=verification
        if not verification["passed"]:raise ValueError("Bundle integrity failed")
        result["bundle"]=bundle;result["bundle_sha256"]=digest(bundle)
        write_immutable(folder/"bundle.fhir.json",canonical(bundle))
        result["passed"]=True
    except (ValueError,KeyError,TypeError) as exc:
        result["assembly_error"]=str(exc)
    if result["passed"]:
        engine=Matchbox(base)
        try:
            engine.metadata()
            result["validation"]=summarize(engine.validate(result["bundle"]))
        except Exception as exc:
            result["bundle_validation_error"]=str(exc)
            result["validation"]={"status":"unavailable","issues":[],"terminology":"unverified"}
        finally:result["bundle_http_operations"]=engine.operations
        result["submission_candidate"]=result["validation"]["status"]=="no_errors" and not result["bundle_validation_error"] and all(
            e["validation_status"]=="no_errors" for e in ctx["executions"]+clinical["executions"])
    result["completed_at"]=datetime.now(timezone.utc).isoformat()
    for name,value in (("context-result.json",ctx),("clinical-result.json",clinical),("result.json",result)):
        write_immutable(folder/name,canonical(value))
    return result

def transaction_folder(root,attempt):
    if not isinstance(attempt,str) or str(UUID(attempt))!=attempt:raise ValueError("Invalid transaction run ID")
    return Path(root)/"transaction-runs"/attempt

def load_transaction(root,attempt):
    return read_json(transaction_folder(root,attempt)/"result.json")
