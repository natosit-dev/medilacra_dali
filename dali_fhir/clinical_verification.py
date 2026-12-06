"""Bounded independent output checks. D.5 adds scenario-authored clinical contracts."""
import json
from base64 import b64decode
from transformation.registry import digest
from .identity import resource_id
from .temporal import normalize_datetime

RESIDUAL="https://natosit-dev.github.io/medilacra_dali/fhir/StructureDefinition/ClinicalSourceResidual"

def read_residual(resource):
    result={}
    for e in resource.get("extension",[]):
        if e.get("url")!=RESIDUAL:continue
        for field in e["extension"]:
            if field["url"]!="field":raise ValueError("Unknown residual field slice")
            leaves={}
            for leaf in field["extension"]:
                if leaf["url"] in leaves:raise ValueError("Duplicate residual leaf")
                leaves[leaf["url"]]=leaf
            path=leaves["path"]["valueString"]
            if path in result:raise ValueError("Duplicate residual path: "+path)
            state=leaves["state"]["valueString"]
            row={"path":path,"state":state}
            if "value" in leaves:row["value_json"]=leaves["value"]["valueString"]
            if "typed" in leaves:
                values={k:v for k,v in leaves["typed"].items() if k.startswith("value")}
                if len(values)!=1:raise ValueError("Invalid typed residual")
                row.update(values)
            result[path]=row
    return result

def verify_clinical(context,projection,resources):
    failures=[];checks=0
    def check(ok,message):
        nonlocal checks
        checks+=1
        if not ok:failures.append(message)
    actual={}
    for r in resources:
        key=r.get("resourceType","")+"/"+r.get("id","")
        check(key not in actual,"Duplicate resource: "+key)
        actual[key]=r
    expected={i["target_type"]+"/"+i["source"]["fhir_id"]:i for i in projection["sources"]}
    check(set(actual)==set(expected),"Clinical target inventory differs")
    source_rows={r["documentation_id"]:r for r in context["clinical_assertions"]}
    context_refs={i["resource_type"]+"/"+i["source"]["fhir_id"] for i in context["sources"]}
    def resolve(node):
        if isinstance(node,dict):
            for k,v in node.items():
                if k=="reference":
                    check(v in actual or v in context_refs,"Unresolved target reference: "+str(v))
                else:resolve(v)
        elif isinstance(node,list):
            for v in node:resolve(v)
    typed={"string_value":"valueString","boolean_value":"valueBoolean","integer_value":"valueInteger","decimal_value":"valueDecimal","coding_value":"valueCoding","reference_value":"valueReference"}
    variant=projection["variant"]
    for key,item in expected.items():
        if key not in actual:continue
        r=actual[key];s=item["source"];table=item["table"]
        resolve(r)
        if table=="medication":
            check(r.get("code")==s.get("medication_code"),key+" exact documented medication coding")
            check(set(r)<={"resourceType","id","code"},key+" unexpected medication content")
            continue
        original=source_rows[item["source_key"]]
        row=original["assertion"];refs=original["references"]
        check(r.get("identifier")==[{"system":"https://natosit-dev.github.io/medilacra_dali/identifier/documentation","value":row["documentation_id"]}],key+" source identity")
        pfield="patient" if table=="recorded_allergies" else "subject"
        check(r.get(pfield,{}).get("reference")==refs["patient_id"],key+" patient")
        encounter=refs.get("encounter_id")
        if table=="clinical_notes":
            check(r.get("context",{}).get("encounter",[])==([{"reference":encounter}] if encounter else []),key+" encounter")
        else:
            field="context" if table=="recorded_administrations" else "encounter"
            check(r.get(field)==({"reference":encounter} if encounter else None),key+" encounter")
        author=refs.get("author_id")
        if table in ("recorded_allergies","recorded_conditions","recorded_orders"):
            field="requester" if table=="recorded_orders" else "recorder"
            check(r.get(field)==({"reference":author} if author and author.startswith("Practitioner/") else None),key+" recording actor")
        elif table=="clinical_notes":
            check(r.get("author",[])==([{"reference":author}] if author else []),key+" document author")
        elif table in ("recorded_reactions","recorded_outcomes"):
            reporter=refs.get("reporter_id")
            check(r.get("performer",[])==([{"reference":reporter}] if reporter else []),key+" reporter")
        try:res=read_residual(r)
        except (KeyError,ValueError,TypeError) as exc:
            failures.append(key+" residual parse: "+str(exc));res={}
        wanted={}
        for entry in s.get("residual",[]):
            obj={k:v for k,v in entry.items() if k in ("path","state","value_json")}
            obj.update({typed[k]:v for k,v in entry.items() if k in typed})
            wanted[entry["path"]]=obj
        check(res==wanted,key+" exact residual content and typed values")
        # Source-derived checks for required and deliberately missing fields.
        def check_cc(field,target):
            v=row.get(field)
            coding={k:x for k,x in v.items() if k in ("system","code","display") and isinstance(x,str) and x} if isinstance(v,dict) else {}
            exp={"coding":[coding]} if coding else {"text":v} if isinstance(v,str) and v else None
            check(r.get(target)==exp,key+" "+target)
        def check_status(field,target,system):
            v=row.get(field)
            if v is not None and field in s:
                check(r.get(target)=={"coding":[{"system":system,"code":v}]},key+" "+target+" expected "+repr({"coding":[{"system":system,"code":v}]})+" actual "+repr(r.get(target)))
            else:check(target not in r,key+" absent "+target)
        def check_date(field,target):
            v=row.get(field)
            if v:
                try:exp=normalize_datetime(v,context["policy"]["timezone"])
                except (ValueError,TypeError):exp=None
            else:exp=None
            check(r.get(target)==exp,key+" "+target)
        if table=="recorded_allergies":
            check_cc("substance","code")
            check_status("clinical_status","clinicalStatus","http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical")
            check_status("verification_status","verificationStatus","http://terminology.hl7.org/CodeSystem/allergyintolerance-verification")
            check(r.get("type")==s.get("asserted_type"),key+" allergy type")
            check(r.get("criticality")==s.get("criticality"),key+" criticality")
            check_date("onset_at","onsetDateTime")
            check_date("recorded_at","recordedDate")
            reactions=[{**({"manifestation":[v["manifestation_concept"]]} if "manifestation_concept" in v else {}),**({"severity":v["severity"]} if "severity" in v else {})} for v in s.get("reactions",[])]
            check(r.get("reaction",[])==reactions,key+" reaction details")
        elif table in ("recorded_orders","recorded_administrations"):
            if row.get("medication") and isinstance(row["medication"],dict) and any(isinstance(x,str) and x for x in row["medication"].values()):
                med="Medication/"+resource_id(context["attachment_run_id"],"Medication",digest(row["medication"]))
                check(r.get("medicationReference",{}).get("reference")==med,key+" medication reference")
            else:check("medicationReference" not in r and "medicationCodeableConcept" not in r,key+" missing medication not repaired")
            if table=="recorded_orders":
                check(r.get("status")==s.get("status"),key+" order status")
                check(r.get("intent")==("order" if variant=="workflow" else None),key+" order intent policy")
                check_date("ordered_at","authoredOn")
                check(r.get("dosageInstruction")==([s["dosage"]] if "dosage" in s else None),key+" dosage")
            else:
                check(r.get("status")==("completed" if variant=="workflow" else None),key+" administration status policy")
                check_date("administered_at","effectiveDateTime")
                check(r.get("performer",[])==([{"actor":{"reference":refs["administering_actor_id"]}}] if "administering_actor_id" in refs else []),key+" administering actor")
                if row.get("order_documentation_id"):
                    ref=source_rows[row["order_documentation_id"]]["fhir_id"]
                    check(r.get("request",{}).get("reference")=="MedicationRequest/"+ref,key+" order link")
                d=s.get("administration_dosage")
                check(r.get("dosage")==({k:d[v] for k,v in (("dose","dose_quantity"),("route","route_concept")) if v in d} if d else None),key+" administration dosage")
        elif table in ("recorded_reactions","recorded_outcomes"):
            check(r.get("status")==("final" if variant=="workflow" else None),key+" observation status policy")
            check(r.get("code")==s["observation_code"],key+" observation kind")
            check(r.get("valueCodeableConcept")==s.get("observation_value"),key+" observation value")
            check(r.get("effectivePeriod")==s.get("effective_period"),key+" observation interval")
            check_date("recorded_at","issued")
            check("partOf" not in r and "derivedFrom" not in r,key+" no inferred causal or derivational relation")
        elif table=="recorded_conditions":
            check_cc("condition","code")
            check_status("clinical_status","clinicalStatus","http://terminology.hl7.org/CodeSystem/condition-clinical")
            check_status("verification_status","verificationStatus","http://terminology.hl7.org/CodeSystem/condition-ver-status")
            check_date("recorded_at","recordedDate")
        elif table=="clinical_notes":
            check(r.get("status")==("current" if variant=="workflow" else None),key+" document status policy")
            check_cc("document_type","type")
            check_date("recorded_at","date")
            try: text=b64decode(r["content"][0]["attachment"]["data"],validate=True).decode("utf-8")
            except (KeyError,IndexError,ValueError,TypeError):text=None
            check(text==row.get("text"),key+" exact note bytes")
    return {"passed":not failures,"assertion_count":checks,"failures":failures}
