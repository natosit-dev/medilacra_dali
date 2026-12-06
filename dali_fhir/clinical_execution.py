"""D.3 clinical resource execution; no transaction assembly or server persistence."""
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from transformation.registry import canonical,digest,read_json,write_immutable
from transformation.configuration import make_config
from transformation.matchbox import DEFAULT_BASE
from .context import ROOT
from .clinical_projection import project_clinical
from .integration import run
from .clinical_verification import verify_clinical

def artifacts(table,variant):
    manifest=read_json(ROOT/"fhir/clinical-manifest.json")
    item=manifest["resources"][table]
    dependencies=[read_json(ROOT/item["model"])]
    if table!="medication":dependencies.insert(0,read_json(ROOT/manifest["residual_extension"]))
    return read_json(ROOT/item["maps"][variant]),dependencies

def transform_clinical(root,context,variant="workflow",base=DEFAULT_BASE):
    root=Path(root)
    projection=project_clinical(context,variant)
    attempt=str(uuid4())
    folder=root/"clinical-runs"/attempt
    write_immutable(folder/"context.json",canonical(context))
    write_immutable(folder/"projection.json",canonical(projection))
    result={"schema_version":1,"clinical_run_id":attempt,"attachment_run_id":context["attachment_run_id"],
            "context_sha256":digest(context),"projection_sha256":digest(projection),
            "policy_sha256":projection["policy_sha256"],"variant":variant,"executions":[],"resources":[]}
    for item in projection["sources"]:
        mapping,deps=artifacts(item["table"],variant)
        config=make_config(mapping,"dali-clinical-"+item["table"]+"-"+variant,mapping["version"])
        pairs=[{"source":"/fhir_id","target":"/id"}]
        if item["table"]!="medication":pairs.append({"source":"/source_identifier","target":"/identifier/0/value"})
        record=run(root,mapping,deps,item["source"],config,base,pairs)
        result["executions"].append({"table":item["table"],"source_key":item["source_key"],
            "execution_id":record["execution_id"],"execution_fingerprint":record.get("execution_fingerprint"),
            "target_sha256":digest(record["target"]),"transform_status":record["transform_status"],
            "validation_status":record["validation"]["status"],"error":record["error"],
            "defaults":config["defaults"]})
        if record["target"] is not None:result["resources"].append(record["target"])
    result["verification"]=verify_clinical(context,projection,result["resources"])
    result["validation_counts"]={state:sum(x["validation_status"]==state for x in result["executions"])
                                 for state in ("no_errors","errors","unavailable","not_run")}
    # A faithful representation can fail validation. Do not equate semantics with conformance.
    result["passed"]=result["verification"]["passed"] and all(x["transform_status"]=="success" and x["error"] is None and x["validation_status"] in ("errors","no_errors") for x in result["executions"])
    result["completed_at"]=datetime.now(timezone.utc).isoformat()
    write_immutable(folder/"result.json",canonical(result))
    return result
