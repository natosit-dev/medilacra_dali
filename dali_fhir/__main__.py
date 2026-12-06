"""Local transformation workbench CLI."""
import argparse
import json
from pathlib import Path
from transformation.registry import write_immutable
from transformation.matchbox import DEFAULT_BASE
from transformation.packages import ExecutionStore,export_package,restore_package
from .integration import seed,example,run,replay

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--base",default=DEFAULT_BASE)
    sub=p.add_subparsers(dest="command",required=True)
    sub.add_parser("list")
    a=sub.add_parser("run"); a.add_argument("example")
    a=sub.add_parser("show"); a.add_argument("execution_id")
    a=sub.add_parser("replay"); a.add_argument("execution_id")
    a=sub.add_parser("export"); a.add_argument("execution_id"); a.add_argument("output",type=Path)
    a=sub.add_parser("restore"); a.add_argument("package",type=Path)
    for command in ("context-project","context-run"):
        a=sub.add_parser(command); a.add_argument("--db",required=True); a.add_argument("--attachment-id",required=True); a.add_argument("--policy",type=Path); a.add_argument("--out",type=Path)
    for command in ("clinical-project","clinical-run"):
        a=sub.add_parser(command);a.add_argument("--db",required=True);a.add_argument("--attachment-id",required=True);a.add_argument("--variant",choices=("workflow","strict"),default="workflow");a.add_argument("--out",type=Path)
    args=p.parse_args()
    store=ExecutionStore(args.store)
    if args.command in ("clinical-project","clinical-run"):
        from .context import from_db
        from .clinical_projection import project_clinical
        from .clinical_execution import transform_clinical
        from transformation.registry import canonical
        context=from_db(args.db,args.attachment_id)
        result=project_clinical(context,args.variant) if args.command=="clinical-project" else transform_clinical(args.store,context,args.variant,args.base)
        if args.out:write_immutable(args.out,canonical(result))
        print(json.dumps(result,indent=2))
        return 0 if result.get("passed",True) else 1
    if args.command in ("context-project","context-run"):
        from .context import from_db
        from .context_execution import transform_context
        from transformation.registry import read_json,canonical
        projection=from_db(args.db,args.attachment_id,read_json(args.policy) if args.policy else None)
        result=projection if args.command=="context-project" else transform_context(args.store,projection,args.base)
        if args.out: write_immutable(args.out,canonical(result))
        print(json.dumps(result,indent=2))
        return 0 if (not projection["unresolved"] and result.get("passed",True)) else 1
    if args.command=="list":
        registry,refs,examples=seed(args.store)
        result={"artifacts":registry.list(),"examples":list(examples),"executions":[r["execution_id"] for r in store.list()]}
    elif args.command=="run":
        result=run(args.store,*example(args.store,args.example),base=args.base)
    elif args.command=="show":
        result=store.get(args.execution_id)
    elif args.command=="replay":
        record,comparison=replay(args.store,store.get(args.execution_id),args.base)
        result={"execution":record,"comparison":comparison}
    elif args.command=="export":
        write_immutable(args.output,export_package(store.get(args.execution_id)))
        result={"export":str(args.output)}
    else:
        result={"restored":restore_package(args.package.read_bytes(),store)}
    print(json.dumps(result,indent=2))
    record=result.get("execution",result)
    return 1 if (record.get("error") or record.get("validation",{}).get("status")=="unavailable"
                 or (args.command=="replay" and not result["comparison"]["reproducible"])) else 0

if __name__=="__main__":
    raise SystemExit(main())
