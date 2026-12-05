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
    args=p.parse_args()
    store=ExecutionStore(args.store)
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
