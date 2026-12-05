"""Seed D.1 from accepted D.0 artifacts. Full clinical projection follows D.2."""
from pathlib import Path
from transformation.registry import Registry,read_json
from transformation.configuration import make_config,ConfigStore
from transformation.packages import ExecutionStore
from transformation.execution import execute
from transformation.matchbox import Matchbox,DEFAULT_BASE
from transformation.validation import compare_validation

ROOT=Path(__file__).resolve().parents[1]

def seed(root):
    manifest=read_json(ROOT/"fhir/seed-manifest.json")
    registry=Registry(root)
    refs={key:registry.add(read_json(ROOT/row["path"]))["sha256"] for key,row in manifest["artifacts"].items()}
    return registry,refs,manifest["examples"]

def example(root,name):
    registry,refs,examples=seed(root)
    row=examples[name]
    mapping=registry.get(refs[row["mapping"]])
    dependencies=[registry.get(refs[key]) for key in row["dependencies"]]
    source=read_json(ROOT/row["source"])
    config=make_config(mapping,"seed-"+name,"1",row["preservation_paths"])
    return mapping,dependencies,source,config

def run(root,mapping,dependencies,source,config,base=DEFAULT_BASE,pairs=()):
    registry=Registry(root)
    for artifact in [*dependencies,mapping]:
        registry.add(artifact)
    ConfigStore(root).save(config,mapping)
    result=execute(Matchbox(base),mapping,dependencies,source,config,pairs)
    ExecutionStore(root).save(result)
    return result

def replay(root,record,base=DEFAULT_BASE):
    result=run(root,record["artifacts"][-1],record["artifacts"][:-1],record["source"],
               record["configuration"],base,record["correspondence_pairs"])
    comparison={"fingerprint_equal":record.get("execution_fingerprint") is not None and record.get("execution_fingerprint")==result.get("execution_fingerprint"),
                "target_equal":record["target"]==result["target"],
                **compare_validation(record["validation"],result["validation"])}
    comparison["reproducible"]=(record["transform_status"]==result["transform_status"]=="success"
                                and record["error"] is None and result["error"] is None
                                and all(comparison[k] for k in ("fingerprint_equal","target_equal","validation_equivalent")))
    return result,comparison
