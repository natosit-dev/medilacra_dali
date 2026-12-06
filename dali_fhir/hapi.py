"""D.6 local receiving-system experiment. Never sends raw research evidence.

Reuse the bounded HTTP transport from D.1, not its transformation semantics.
Writes are gated by verified transaction evidence, exact pre-existing content,
and explicit caller initiation. No production endpoints, retries or deletes.
"""
from collections import Counter
from copy import deepcopy
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import uuid4
import re
from transformation.registry import canonical,digest,write_immutable,read_json
from transformation.matchbox import Matchbox,successful
from .transaction import KINDS,resource_key,index_resources,pointers,load_transaction
from .transaction_package import inspect_transaction,export_transaction

DEFAULT_HAPI="http://127.0.0.1:8090/fhir"
HAPI_IMAGE="hapiproject/hapi:v8.8.0-1@sha256:34c86fd5805df77c2b9d9c10538050b16ac3dc244352da0ebe4717f931330775"
SERVER_META={"versionId","lastUpdated"}
def require(ok,message):
    if not ok:raise ValueError(message)

def endpoint(base):
    u=urlsplit(base)
    require(u.scheme=="http" and u.hostname=="127.0.0.1" and not u.username and not u.password and not u.query and not u.fragment and u.path.rstrip("/")=="/fhir" and u.port is not None,
            "Use dedicated loopback HAPI HTTP endpoint (127.0.0.1:<port>/fhir)")
    return base.rstrip("/")

def compare_resource(expected,received):
    """Only versionId and lastUpdated may be introduced by storage.

    No wholesale meta stripping, reference rewriting, timezone conversion,
    field deletion or array sorting. JSON numeric values compare numerically.
    Raw server resource retained regardless of result.
    """
    original=deepcopy(expected);actual=deepcopy(received)
    added={}
    if isinstance(actual.get("meta"),dict):
        for field in sorted(SERVER_META):
            if field in actual["meta"] and field not in original.get("meta",{}):
                added[field]=actual["meta"].pop(field)
        if not actual["meta"] and "meta" not in original:actual.pop("meta")
    metadata_ok=all(isinstance(x,str) and x for x in added.values())
    if "lastUpdated" in added:
        try:metadata_ok=metadata_ok and datetime.fromisoformat(added["lastUpdated"]).tzinfo is not None
        except ValueError:metadata_ok=False
    return {"passed":actual==original and metadata_ok,"server_added_meta":added,
            "expected_sha256":digest(expected),"received_sha256":digest(received),
            "normalized_sha256":digest(actual),"different_fields":sorted(k for k in set(original)|set(actual) if k not in original or k not in actual or original[k]!=actual[k])}

def gate(result):
    require(result["passed"] and result["submission_candidate"] and result["variant"]=="workflow" and result["validation"]["status"]=="no_errors",
            "Not a submission candidate: strict or invalid transaction is research-only")
    b=result["bundle"]
    require(digest(b)==result["bundle_sha256"],"Bundle checksum mismatch")
    resources=index_resources([e["resource"] for e in b["entry"]])
    require(b["resourceType"]=="Bundle" and b["type"]=="transaction" and bool(resources),"Expected transaction Bundle")
    for e in b["entry"]:
        require(e["request"]=={"method":"PUT","url":resource_key(e["resource"])},"Only deterministic PUT entries allowed")
    for r in resources.values():
        require(all(isinstance(ref,str) and ref in resources for _,ref in pointers(r)),"Unresolved transaction reference")
    return resources

class Hapi:
    def __init__(self,base=DEFAULT_HAPI,timeout=90):
        self.base=endpoint(base)
        self.transport=Matchbox(self.base,timeout)
        self.operations=self.transport.operations
    def request(self,method,path,body=None):
        return self.transport.request(method,path,body)
    def metadata(self):
        op=self.request("GET","/metadata");m=op["payload"]
        require(successful(op) and isinstance(m,dict) and m.get("resourceType")=="CapabilityStatement" and m.get("fhirVersion")=="4.0.1","HAPI R4 capability unavailable")
        require("hapi" in m.get("software",{}).get("name","").lower(),"Endpoint does not identify as HAPI")
        require(any(i.get("code")=="transaction" for rest in m.get("rest",[]) if rest.get("mode")=="server" for i in rest.get("interaction",[])),"Endpoint lacks transaction capability")
        return {"base":self.base,"software":m["software"],"fhir_version":m["fhirVersion"],"declared_image":HAPI_IMAGE}
    def read(self,key,missing=False):
        kind,rid=key.split("/")
        require(kind in KINDS and re.fullmatch(r"[A-Za-z0-9.-]{1,64}",rid),"Invalid resource read path")
        op=self.request("GET","/"+key)
        if missing and op["status"]==404:return None
        require(op["status"]==200 and isinstance(op["payload"],dict) and resource_key(op["payload"])==key,"Resource retrieval failed: "+key)
        return op["payload"]
    def counts(self):
        counts={}
        for kind in KINDS:
            op=self.request("GET","/"+kind+"?_summary=count&_total=accurate")
            b=op["payload"]
            require(successful(op) and isinstance(b,dict) and b.get("resourceType")=="Bundle" and b.get("type")=="searchset" and type(b.get("total")) is int and b["total"]>=0,"Accurate resource count unavailable: "+kind)
            counts[kind]=b["total"]
        return counts
    def submit(self,bundle):
        op=self.request("POST","",bundle)
        return transaction_response(op,bundle)

def transaction_response(op,bundle):
    b=op["payload"]
    require(successful(op) and isinstance(b,dict) and b.get("resourceType")=="Bundle" and b.get("type")=="transaction-response","Transaction HTTP response not successful")
    entries=b.get("entry",[])
    require(len(entries)==len(bundle["entry"]),"Transaction response entry count differs")
    receipts=[]
    for req,entry in zip(bundle["entry"],entries):
        response=entry["response"];status=response.get("status","")
        require(status.split(" ")[0] in ("200","201"),"Transaction entry unsuccessful: "+status)
        expected=req["request"]["url"]
        location=response.get("location")
        # R4 location may be relative or absolute and optionally versioned.
        require(isinstance(location,str),"Missing transaction response location")
        path=urlsplit(location).path
        match=re.search(r"(?:^|/)([A-Za-z]+/[A-Za-z0-9.-]+)(?:/_history/([A-Za-z0-9.-]+))?$",path)
        require(match is not None and match.group(1)==expected,"Transaction response identity differs: "+location)
        receipts.append({"resource":expected,"status":status,"location":location,"etag":response.get("etag"),"lastModified":response.get("lastModified")})
    return receipts

def read_inventory(client,expected):
    comparisons={};received={}
    for key,resource in sorted(expected.items()):
        actual=client.read(key)
        received[key]=actual
        comparisons[key]=compare_resource(resource,actual)
    return {"passed":all(c["passed"] for c in comparisons.values()),"comparisons":comparisons,"resources":received}

def submit_archive(root,raw,base=DEFAULT_HAPI):
    """Persist separate immutable submission evidence; never modify D.4 records."""
    root=Path(root);attempt=str(uuid4());folder=root/"hapi-runs"/attempt
    folder.mkdir(parents=True,exist_ok=False)
    result={"schema_version":1,"hapi_run_id":attempt,"base":base,"archive_sha256":__import__("hashlib").sha256(raw).hexdigest(),
            "passed":False,"status":"not_submitted","http_operations":[],"error":None}
    client=None
    try:
        transaction=inspect_transaction(raw)
        result.update(transaction_run_id=transaction["transaction_run_id"],attachment_run_id=transaction["attachment_run_id"],
                      bundle_sha256=transaction["bundle_sha256"])
        expected=gate(transaction)
        client=Hapi(base);result["server"]=client.metadata()
        result["before_counts"]=client.counts()
        existing={}
        for key,resource in sorted(expected.items()):
            current=client.read(key,missing=True)
            if current is not None:
                existing[key]=compare_resource(resource,current)
        result["preexisting"]=existing
        require(all(c["passed"] for c in existing.values()),"Existing resource differs; refuse overwrite or policy mixing")
        # Once a POST is attempted, transport failure does not prove rollback.
        result["status"]="submission_attempted_outcome_unknown"
        result["entry_receipts"]=client.submit(transaction["bundle"])
        result["status"]="server_accepted"
        result["retrieval"]=read_inventory(client,expected)
        result["after_counts"]=client.counts()
        new=Counter(key.split("/")[0] for key in expected if key not in existing)
        result["expected_count_delta"]={kind:new[kind] for kind in KINDS}
        result["actual_count_delta"]={kind:result["after_counts"][kind]-result["before_counts"][kind] for kind in KINDS}
        result["passed"]=result["retrieval"]["passed"] and result["expected_count_delta"]==result["actual_count_delta"]
        if result["passed"]:result["status"]="retrieved_verified"
        else:result["error"]="Stored content or logical resource count differs"
    except Exception as exc:
        result["error"]=str(exc)
    finally:
        if client is not None:result["http_operations"]=client.operations
        result["completed_at"]=datetime.now(timezone.utc).isoformat()
        write_immutable(folder/"result.json",canonical(result))
    return result

def submit_saved(root,transaction_id,base=DEFAULT_HAPI):
    raw=export_transaction(root,transaction_id)
    return submit_archive(root,raw,base)

def recheck(root,inventory,base=DEFAULT_HAPI):
    """Read-only independent post-submission / post-restart inventory comparison."""
    root=Path(root);attempt=str(uuid4());client=Hapi(base)
    result={"schema_version":1,"recheck_run_id":attempt,"inventory_sha256":digest(inventory),"passed":False}
    try:
        expected=inventory["resources"]
        require(set(expected)=={resource_key(r) for r in expected.values()},"Invalid inventory identity")
        require(digest(expected)==inventory["resources_sha256"],"Inventory hash mismatch")
        result["server"]=client.metadata()
        result["retrieval"]=read_inventory(client,expected)
        result["counts"]=client.counts()
        counts=Counter(k.split("/")[0] for k in expected)
        result["expected_counts"]={kind:counts[kind] for kind in KINDS}
        result["passed"]=result["retrieval"]["passed"] and result["counts"]==result["expected_counts"]
    except Exception as exc:result["error"]=str(exc)
    finally:
        result["http_operations"]=client.operations
        result["completed_at"]=datetime.now(timezone.utc).isoformat()
        write_immutable(root/"hapi-rechecks"/attempt/"result.json",canonical(result))
    return result
