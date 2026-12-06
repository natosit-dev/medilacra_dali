"""D.6 corpus persistence acceptance and explicit local submission commands."""
import argparse
from copy import deepcopy
from pathlib import Path
from uuid import UUID,uuid4
from collections import Counter
from datetime import datetime,timezone
from transformation.registry import canonical,digest,read_json,write_immutable
from transformation.matchbox import DEFAULT_BASE
from .hapi import Hapi,DEFAULT_HAPI,require,submit_archive,submit_saved,recheck,compare_resource,gate
from .transaction import resource_key,run_transaction
from .transaction_package import inspect_transaction,export_transaction
from .corpus import run_corpus
from .corpus_verification import verify_case
from .context import project_context,context_rows
from documentation.scenarios import scenario_catalog

def corpus_folder(root,run_id):
    require(str(UUID(run_id))==run_id,"Invalid corpus run ID")
    return Path(root)/"corpus-runs"/run_id

def persist_corpus(root,run_id,base=DEFAULT_HAPI,matchbox=DEFAULT_BASE):
    """Full accepted corpus, fresh dedicated receiving database required.

    The 30 eligible transactions are sent unchanged. The two invalid ones
    and a strict C01 control are rejected before any receiver request.
    """
    root=Path(root);folder=corpus_folder(root,run_id);corpus=read_json(folder/"report.json")
    require(corpus["passed"] and corpus["full_corpus"] and corpus["totals"]["cases"]==32 and corpus["corpus_run_id"]==run_id,"Full passing D.5 corpus required")
    require([r["case_id"] for r in corpus["cases"]]==list(scenario_catalog()),"Corpus inventory mismatch")
    attempt=str(uuid4());out=root/"hapi-lab-runs"/attempt
    out.mkdir(parents=True,exist_ok=False)
    result={"schema_version":1,"hapi_lab_run_id":attempt,"corpus_run_id":run_id,
            "corpus_report_sha256":digest(corpus),"passed":False,"cases":[],"error":None}
    expected={};client=Hapi(base)
    try:
        result["server"]=client.metadata()
        result["initial_counts"]=client.counts()
        require(not any(result["initial_counts"].values()),"Use a fresh dedicated HAPI database for full-corpus acceptance; existing data not deleted")
        for row in corpus["cases"]:
            case=row["case_id"];p=folder/case
            require(row["passed"] and read_json(p/"receipt.json")==row,"Case receipt mismatch: "+case)
            raw=(p/"transaction.research.zip").read_bytes();tx=inspect_transaction(raw)
            attachment=read_json(p/"attachment.json");b=read_json(p/"bundle.fhir.json")
            require(tx["bundle"]==b and tx["bundle_sha256"]==row["bundle_sha256"] and tx["transaction_run_id"]==row["transaction_run_id"] and tx["attachment_run_id"]==attachment["attachment_run_id"],"Case transaction lineage mismatch: "+case)
            require(verify_case(case,attachment,b)["passed"],"Independent FHIR contract failed before submission: "+case)
            eligible=case not in ("C03.05","C06.13")
            require(tx["submission_candidate"]==eligible==row["submission_candidate"],"Unexpected submission eligibility: "+case)
            receipt=submit_archive(root,raw,base)
            case_result={"case_id":case,"hapi_run_id":receipt["hapi_run_id"],"eligible":eligible,"status":receipt["status"],"passed":False}
            result["cases"].append(case_result)
            if not eligible:
                case_result["passed"]=not receipt["passed"] and receipt["status"]=="not_submitted" and not receipt["http_operations"]
                require(case_result["passed"],"Invalid case was not blocked: "+case)
                print(case,"BLOCKED before HTTP",flush=True);continue
            require(receipt["passed"],case+" receiving-system verification failed: "+str(receipt["error"]))
            sent=gate(tx)
            # A readback Bundle for the independent D.5 observer; remove only
            # the exact server-added metadata identified in the comparison.
            retrieved=deepcopy(b)
            for entry in retrieved["entry"]:
                key=resource_key(entry["resource"])
                actual=deepcopy(receipt["retrieval"]["resources"][key])
                for field in receipt["retrieval"]["comparisons"][key]["server_added_meta"]:
                    actual["meta"].pop(field)
                if actual.get("meta")=={} and "meta" not in sent[key]:actual.pop("meta")
                entry["resource"]=actual
                if key in expected:
                    require(key.startswith(("Organization/","Location/")) and expected[key]==sent[key],"Cross-case identity collision")
                else:expected[key]=sent[key]
            verification=verify_case(case,attachment,retrieved)
            write_immutable(out/(case+".readback-verification.json"),canonical(verification))
            case_result.update(resources=len(sent),fhir_assertions=len(verification["checks"]),passed=verification["passed"])
            require(case_result["passed"],"Independent stored-content checks failed: "+case)
            print(case,"STORED",len(sent),"FHIR checks",len(verification["checks"]),flush=True)
        # Repeat exact first payload after the remaining cases have been stored.
        raw=(folder/"C01"/"transaction.research.zip").read_bytes()
        repeat=submit_archive(root,raw,base)
        result["repeat"]={"hapi_run_id":repeat["hapi_run_id"],"passed":repeat["passed"] and not any(repeat.get("actual_count_delta",{}).values()),"count_delta":repeat.get("actual_count_delta")}
        require(result["repeat"]["passed"],"Repeat PUT failed or increased logical resource count")
        # Strict control has same identity scope; never send it to the server.
        p=folder/"C01"
        context=project_context(read_json(p/"attachment.json"),context_rows(read_json(p/"reality.json")))
        strict=run_transaction(root,context,"strict",matchbox)
        require(strict["passed"] and not strict["submission_candidate"],"Strict control unexpectedly eligible")
        rejected=submit_archive(root,export_transaction(root,strict["transaction_run_id"]),base)
        result["strict"]={"hapi_run_id":rejected["hapi_run_id"],"passed":not rejected["passed"] and rejected["status"]=="not_submitted" and not rejected["http_operations"]}
        require(result["strict"]["passed"],"Strict policy was not blocked before HTTP")
        inventory={"schema_version":1,"corpus_run_id":run_id,"resources":expected,"resources_sha256":digest(expected)}
        write_immutable(out/"inventory.json",canonical(inventory))
        final=recheck(root,inventory,base)
        result["final_recheck"]={"recheck_run_id":final["recheck_run_id"],"passed":final["passed"],"counts":final.get("counts")}
        result["totals"]={"stored_cases":sum(r["eligible"] and r["passed"] for r in result["cases"]),
                          "blocked_cases":sum(not r["eligible"] and r["passed"] for r in result["cases"]),
                          "resource_instances":sum(r.get("resources",0) for r in result["cases"]),
                          "unique_resources":len(expected),"readback_fhir_assertions":sum(r.get("fhir_assertions",0) for r in result["cases"])}
        result["passed"]=final["passed"] and result["totals"]["stored_cases"]==30 and result["totals"]["blocked_cases"]==2
    except Exception as exc:result["error"]=str(exc)
    finally:
        result["initial_http_operations"]=client.operations
        result["completed_at"]=datetime.now(timezone.utc).isoformat()
        write_immutable(out/"hapi-lab-report.json",canonical(result))
        print("D.6 receiving lab",result.get("totals"),"passed",result["passed"],"error",result["error"],"report",str(out/"hapi-lab-report.json"),flush=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--base",default=DEFAULT_HAPI)
    p.add_argument("--matchbox",default=DEFAULT_BASE)
    sub=p.add_subparsers(dest="command",required=True)
    a=sub.add_parser("submit-saved");a.add_argument("transaction_run_id")
    a=sub.add_parser("submit-archive");a.add_argument("archive",type=Path)
    a=sub.add_parser("accept");a.add_argument("--corpus-run-id")
    a=sub.add_parser("recheck");a.add_argument("inventory",type=Path)
    args=p.parse_args()
    if args.command=="submit-saved":r=submit_saved(args.store,args.transaction_run_id,args.base)
    elif args.command=="submit-archive":r=submit_archive(args.store,args.archive.read_bytes(),args.base)
    elif args.command=="recheck":r=recheck(args.store,read_json(args.inventory),args.base)
    else:
        run_id=args.corpus_run_id
        if run_id is None:
            report=run_corpus(args.store,args.matchbox)
            require(report["passed"],"D.5 corpus failed")
            run_id=report["corpus_run_id"]
        r=persist_corpus(args.store,run_id,args.base,args.matchbox)
    # Avoid flooding terminal with raw operations; retain full immutable record.
    print({k:v for k,v in r.items() if k in ("hapi_run_id","hapi_lab_run_id","recheck_run_id","passed","status","error","totals","counts","bundle_sha256")})
    return 0 if r["passed"] else 1

if __name__=="__main__":raise SystemExit(main())
