"""D.5 all-case research runner, no server submission, preserve failure evidence."""
import argparse
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
from documentation.scenarios import prepare,scenario_catalog,REGISTER
from dali_fhir.context import context_rows,project_context
from dali_fhir.transaction import run_transaction,transaction_folder
from dali_fhir.transaction_package import export_transaction,inspect_transaction
from dali_fhir.corpus_verification import verify_case,POLICY
from transformation.matchbox import DEFAULT_BASE
from transformation.registry import canonical,digest,read_json,write_immutable

def validation_contract(case_id,result,context_result,clinical_result,policy):
    expected=policy["expected_validation_errors"].get(case_id,[])
    diagnostics=[i.get("diagnostics","") for i in result["validation"]["issues"] if i.get("severity") in ("error","fatal")]
    errors=[e["table"] for e in clinical_result["executions"] if e["validation_status"]=="errors"]
    expected_table={"C03.05":"recorded_administrations","C06.13":"recorded_allergies"}.get(case_id)
    findings={"expected_bundle_error_tokens":expected,"actual_bundle_errors":diagnostics,
        "expected_resource_error_tables":[expected_table] if expected_table else [],"actual_resource_error_tables":errors}
    findings["passed"]=(result["validation"]["status"]==("errors" if expected else "no_errors")
        and len(diagnostics)==len(expected) and all(any(token in d for d in diagnostics) for token in expected)
        and errors==findings["expected_resource_error_tables"]
        and all(e["validation_status"]=="no_errors" for e in context_result["executions"])
        and all(e["validation_status"] in ("errors","no_errors") for e in clinical_result["executions"])
        and result["submission_candidate"]== (not expected))
    return findings

def run_corpus(root,base=DEFAULT_BASE,case_ids=None):
    root=Path(root);policy=read_json(POLICY);catalog=scenario_catalog()
    ids=list(catalog) if case_ids is None else list(case_ids)
    if not ids or len(set(ids))!=len(ids) or set(ids)-set(catalog):raise ValueError("Unknown or duplicate case IDs")
    if len(catalog)!=policy["case_count"]:raise ValueError("Register/policy coverage mismatch")
    scope=str(uuid4());folder=root/"corpus-runs"/scope;folder.mkdir(parents=True,exist_ok=False)
    register=read_json(REGISTER)
    write_immutable(folder/"register.json",canonical(register));write_immutable(folder/"policy.json",canonical(policy))
    results=[];fixed={};scoped={}
    for case_id in ids:
        case_folder=folder/case_id
        row={"case_id":case_id,"passed":False}
        try:
            reality,baseline,doc,attachment,mutation,source_report=prepare(case_id)
            # Independent source evidence, outside the exchanged payload.
            for name,value in (("reality",reality),("baseline",baseline),("documentation-evidence",doc),
                               ("attachment",attachment),("mutation-evidence",mutation),("source-verification",source_report)):
                write_immutable(case_folder/(name+".json"),canonical(value))
            if not source_report["passed"]:raise ValueError("Source scenario contract failed")
            context=project_context(attachment,context_rows(reality))
            result=run_transaction(root,context,policy["variant"],base)
            row.update(attachment_run_id=attachment["attachment_run_id"],source_assertions=len(source_report["results"]),
                       source_report_sha256=digest(source_report),transaction_run_id=result["transaction_run_id"],
                       bundle_sha256=result["bundle_sha256"],assembly_passed=result["passed"],
                       validation_status=result["validation"]["status"],submission_candidate=result["submission_candidate"])
            tx=transaction_folder(root,result["transaction_run_id"])
            ctx=read_json(tx/"context-result.json");clinical=read_json(tx/"clinical-result.json")
            raw=export_transaction(root,result["transaction_run_id"])
            archive_ok=inspect_transaction(raw)==result
            write_immutable(case_folder/"transaction.research.zip",raw)
            if not result["passed"] or result["bundle"] is None:raise ValueError("Transaction assembly failed: "+str(result["assembly_error"]))
            bundle=result["bundle"]
            write_immutable(case_folder/"bundle.fhir.json",canonical(bundle))
            verification=verify_case(case_id,attachment,bundle,policy["variant"])
            validation=validation_contract(case_id,result,ctx,clinical,policy)
            isolation=[]
            for entry in bundle["entry"]:
                resource=entry["resource"];key=resource["resourceType"]+"/"+resource["id"]
                if resource["resourceType"] in ("Organization","Location"):
                    previous=fixed.setdefault(resource["resourceType"],(key,digest(resource)))
                    if previous!=(key,digest(resource)):isolation.append("Fixed context changed: "+key)
                elif scoped.setdefault(key,case_id)!=case_id:isolation.append("Resource shared between cases: "+key)
            write_immutable(case_folder/"fhir-verification.json",canonical(verification))
            write_immutable(case_folder/"validation-contract.json",canonical(validation))
            row.update(resources=len(bundle["entry"]),references=result["verification"]["reference_count"],
                       envelope_assertions=result["verification"]["assertion_count"],
                       fhir_assertions=len(verification["checks"]),
                       failed_fhir_checks=[c for c in verification["checks"] if not c["passed"]],
                       validation_contract=validation,archive_verified=archive_ok,isolation_failures=isolation,
                       representation_counts=dict(Counter(e["representation"] for e in verification["representations"])),
                       passed=bool(archive_ok and verification["passed"] and validation["passed"] and not isolation))
        except Exception as exc:row["error"]=str(exc)
        write_immutable(case_folder/"receipt.json",canonical(row));results.append(row)
        print(case_id,"PASS" if row["passed"] else "FAIL","resources",row.get("resources"),"FHIR checks",row.get("fhir_assertions"),"validation",row.get("validation_status"),"failures",row.get("error") or row.get("failed_fhir_checks") or (row.get("validation_contract") if not row.get("validation_contract",{}).get("passed") else []),flush=True)
    totals={k:sum(r.get(k,0) for r in results) for k in ("source_assertions","resources","references","envelope_assertions","fhir_assertions")}
    totals["cases"]=len(results);totals["passed_cases"]=sum(r["passed"] for r in results)
    report={"schema_version":1,"corpus_run_id":scope,"register_sha256":digest(register),"policy_sha256":digest(policy),
            "full_corpus":ids==list(catalog),"totals":totals,"cases":results,"completed_at":datetime.now(timezone.utc).isoformat()}
    report["passed"]=all(r["passed"] for r in results) and (not report["full_corpus"] or totals["source_assertions"]==policy["source_assertion_count"])
    write_immutable(folder/"report.json",canonical(report))
    print("D.5 corpus totals",totals,"passed",report["passed"],"report",str(folder/"report.json"),flush=True)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--store",type=Path,required=True)
    p.add_argument("--base",default=DEFAULT_BASE)
    p.add_argument("--case",action="append",dest="cases")
    args=p.parse_args()
    return 0 if run_corpus(args.store,args.base,args.cases)["passed"] else 1

if __name__=="__main__":raise SystemExit(main())
