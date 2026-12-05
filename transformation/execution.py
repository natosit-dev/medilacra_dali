"""Execute exact versioned artifacts, preserve successes and failures."""
from datetime import datetime, timezone
from uuid import uuid4
from .registry import digest, identify
from .configuration import validate_config
from .evidence import project, correspondence
from .validation import summarize

def execute(engine, mapping, dependencies, source, config, pairs=()):
    if identify(mapping)["resource_type"]!="StructureMap":
        raise ValueError("Mapping must be StructureMap")
    validate_config(config,mapping)
    artifacts=[*dependencies,mapping]
    refs=[identify(a) for a in artifacts]
    if len({r["url"] for r in refs})!=len(refs):
        raise ValueError("One artifact per canonical URL per execution")
    if any(r["resource_type"]=="StructureMap" for r in refs[:-1]):
        raise ValueError("Imported maps are not supported in D.1")
    if mapping.get("import"):
        raise ValueError("Imported maps are not supported in D.1")
    urls={r["url"] for r in refs}
    for structure in mapping.get("structure",[]):
        if structure["url"] not in urls and not structure["url"].startswith("http://hl7.org/fhir/StructureDefinition/"):
            raise ValueError("Missing declared mapping structure: "+structure["url"])
    def check_rules(rules):
        for rule in rules:
            for target in rule.get("target",[]):
                if target.get("transform")=="translate":
                    params=target.get("parameter",[])
                    if len(params)<2 or params[1].get("valueString") not in urls:
                        raise ValueError("Translate requires an explicit registered ConceptMap dependency")
            check_rules(rule.get("rule",[]))
    for group in mapping.get("group",[]):
        check_rules(group.get("rule",[]))
    if config["preservation_paths"]:
        source_urls={s["url"] for s in mapping.get("structure",[]) if s.get("mode")=="source"}
        models=[a for a in dependencies if a.get("url") in source_urls]
        if not any(any(e.get("path")==m.get("type","")+".preservation" for e in m.get("snapshot",{}).get("element",[])) for m in models):
            raise ValueError("Preservation adapter requires a declared logical model preservation field")
    projection, ops=project(source,config)
    pairs=list(pairs)
    # Validate pointer shape before performing server operations.
    correspondence(source,{},pairs)
    record={"schema_version":1,"execution_id":str(uuid4()),"started_at":datetime.now(timezone.utc).isoformat(),
            "source":source,"projection":projection,"configuration":config,"artifacts":artifacts,"artifact_refs":refs,
            "effective_artifacts":[],"engine":None,"operation_records":ops,"correspondence_pairs":pairs,
            "target":None,"transform_status":"not_run","validation":summarize(None),"error":None,
            "field_level_engine_trace":"unavailable"}
    offset=len(engine.operations)
    try:
        record["engine"]=engine.metadata()
        # Preserve dependency ordering, map last.
        for a in artifacts:
            record["effective_artifacts"].append(engine.register(a))
        # Fingerprint binds actual registered content but excludes per-attempt server meta.
        effective=[{k:v for k,v in a.items() if k!="meta"} for a in record["effective_artifacts"]]
        record["execution_fingerprint"]=digest({"source":source,"projection":projection,"configuration":config,
          "artifacts":refs,"effective_artifacts":effective,"engine":record["engine"],"correspondence_pairs":pairs})
        r=engine.transform(mapping,projection)
        target=r["payload"]
        if not 200<=r["status"]<300 or not isinstance(target,dict) or target.get("resourceType") in (None,"OperationOutcome"):
            raise RuntimeError("Transformation did not return a target resource")
        record["target"]=target
        record["transform_status"]="success"
        record["operation_records"]+=correspondence(source,target,pairs)
        record["validation"]=summarize(engine.validate(target))
    except Exception as exc:
        record["error"]=str(exc)
        if record["transform_status"]!="success":
            record["transform_status"]="failed"
    finally:
        record["http_operations"]=engine.operations[offset:]
        record["completed_at"]=datetime.now(timezone.utc).isoformat()
    return record
