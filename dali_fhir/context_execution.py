"""Orchestrate D.2 context maps through the accepted D.1 engine."""
from pathlib import Path
from uuid import uuid4
from datetime import datetime,timezone
from transformation.registry import read_json,canonical,digest,write_immutable
from transformation.configuration import make_config
from transformation.matchbox import DEFAULT_BASE
from .integration import run
from .context import ROOT

def artifacts(kind):
    item=read_json(ROOT/"fhir/context-manifest.json")["resources"][kind]
    return read_json(ROOT/item["mapping"]),[read_json(ROOT/item["model"])]

def transform_context(root,projection,base=DEFAULT_BASE):
    """Research manifest binds projection, policy, fixture and each execution."""
    root=Path(root)
    attempt=str(uuid4())
    folder=root/"context-runs"/attempt
    write_immutable(folder/"projection.json",canonical(projection))
    result={"schema_version":1,"context_run_id":attempt,"projection_sha256":digest(projection),
            "attachment_run_id":projection["attachment_run_id"],"policy_sha256":projection["policy_sha256"],
            "fixed_context_sha256":projection["fixed_context_sha256"],"executions":[],
            "unresolved":projection["unresolved"],"resources":[],"passed":False}
    for item in projection["sources"]:
        kind=item["resource_type"]
        mapping,deps=artifacts(kind)
        config=make_config(mapping,"dali-context-"+kind,"1")
        record=run(root,mapping,deps,item["source"],config,base,
                   [{"source":"/fhir_id","target":"/id"},
                    {"source":"/source_identifier","target":"/identifier/0/value"}])
        target=record["target"]
        result["executions"].append({"kind":kind,"source_key":item["source_key"],"execution_id":record["execution_id"],
            "execution_fingerprint":record.get("execution_fingerprint"),"target_sha256":digest(target),
            "validation_status":record["validation"]["status"],"transform_status":record["transform_status"],"error":record["error"]})
        if target is not None: result["resources"].append(target)
    # Independent verification compares source projection with actual outputs.
    from .context_verification import verify_context
    result["verification"]=verify_context(projection,result["resources"])
    result["passed"]=not result["unresolved"] and result["verification"]["passed"] and all(
        e["transform_status"]=="success" and e["validation_status"]=="no_errors" and e["error"] is None for e in result["executions"])
    result["completed_at"]=datetime.now(timezone.utc).isoformat()
    write_immutable(folder/"result.json",canonical(result))
    return result
