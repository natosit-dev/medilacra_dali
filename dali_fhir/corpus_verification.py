"""Independent FHIR-side reader for the bounded DALI v3 corpus.

No import of logical projection, map definitions, transformation execution or
previous verification functions. Read actual exchanged resources and typed
residuals, then compare the observed chart to the original attached chart.
This is not a generic FHIR-to-DALI inverse or a clinical assessment algorithm.
"""
from base64 import b64decode
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import json
from documentation.expected_contents import evaluate,lookup,MISSING
from documentation.scenarios import contract_for,get_scenario
from transformation.registry import read_json,digest

ROOT=Path(__file__).resolve().parents[1]
POLICY=ROOT/"expectations/fhir/corpus-policy.json"
SYSTEM="https://natosit-dev.github.io/medilacra_dali/identifier/"
RESIDUAL="https://natosit-dev.github.io/medilacra_dali/fhir/StructureDefinition/ClinicalSourceResidual"
OBS_SYSTEM="https://natosit-dev.github.io/medilacra_dali/CodeSystem/clinical-observation"
TABLES={"AllergyIntolerance":"recorded_allergies","MedicationRequest":"recorded_orders",
        "MedicationAdministration":"recorded_administrations","Condition":"recorded_conditions","DocumentReference":"clinical_notes"}
OBS_TABLES={"documented-reaction":"recorded_reactions","documented-exposure-outcome":"recorded_outcomes"}
ALL_TABLES=tuple(TABLES.values())+tuple(OBS_TABLES.values())
COMMON={"resourceType","id","identifier","extension","subject","encounter"}
ALLOWED={
    "AllergyIntolerance":{"patient","recorder","recordedDate","onsetDateTime","type","clinicalStatus","verificationStatus","criticality","code","reaction"},
    "MedicationRequest":{"requester","authoredOn","status","intent","medicationReference","dosageInstruction"},
    "MedicationAdministration":{"context","performer","effectiveDateTime","status","medicationReference","request","dosage"},
    "Observation":{"performer","issued","effectivePeriod","status","code","valueCodeableConcept"},
    "Condition":{"recorder","recordedDate","clinicalStatus","verificationStatus","code"},
    "DocumentReference":{"author","date","status","type","content","context"}}
CONTEXT_TYPES={"Patient","Practitioner","Encounter","Organization","Location"}

def require(ok,message):
    if not ok:raise ValueError(message)

def key(r):
    return r["resourceType"]+"/"+r["id"]

def identifier(r,kind):
    ids=r.get("identifier",[])
    require(len(ids)==1 and ids[0].get("system")==SYSTEM+kind and set(ids[0])=={"system","value"},"Unexpected identifier: "+key(r))
    require(isinstance(ids[0]["value"],str) and ids[0]["value"],"Invalid identifier value")
    return ids[0]["value"]

def one_coding(c):
    require(set(c)=={"coding"} and len(c["coding"])==1,"Expected single source coding")
    return deepcopy(c["coding"][0])

def concept(c):
    if set(c)=={"text"}:return c["text"]
    return one_coding(c)

def pointer_parts(path):
    require(isinstance(path,str) and path.startswith("/") and len(path)>1,"Invalid residual pointer")
    return [p.replace("~1","/").replace("~0","~") for p in path[1:].split("/")]

def pointer_get(obj,parts):
    for p in parts:
        if isinstance(obj,dict) and p in obj:obj=obj[p]
        elif isinstance(obj,list) and p.isdigit() and int(p)<len(obj):obj=obj[int(p)]
        else:return MISSING
    return obj

def pointer_set(obj,parts,value):
    # Parent containers must already be represented by native or whole residual
    # fields, except for a missing nested object member. Never fabricate arrays.
    parent=pointer_get(obj,parts[:-1])
    require(isinstance(parent,dict),"Missing residual parent: "+"/".join(parts))
    parent[parts[-1]]=deepcopy(value)

def read_residuals(r):
    rows={}
    for ext in r.get("extension",[]):
        require(ext.get("url")==RESIDUAL and set(ext)=={"url","extension"} and len(ext["extension"])==1,"Unexpected clinical extension")
        field=ext["extension"][0]
        require(field.get("url")=="field" and set(field)=={"url","extension"},"Invalid residual field")
        leaves={x["url"]:x for x in field["extension"]}
        require(len(leaves)==len(field["extension"]) and set(leaves)<={"path","state","value","typed"},"Invalid residual leaves")
        p=leaves["path"]["valueString"];state=leaves["state"]["valueString"]
        pointer_parts(p)
        require(p not in rows,"Duplicate residual pointer")
        require(state in ("absent","null","empty","present"),"Invalid residual state")
        if state=="absent":
            require(set(leaves)=={"path","state"},"Absent residual carries value")
            rows[p]=(state,MISSING,None);continue
        v=json.loads(leaves["value"]["valueString"])
        actual="null" if v is None else "empty" if v in ("",[],{}) else "present"
        require(actual==state,"Residual state/value mismatch")
        typed=leaves.get("typed")
        if typed:
            require(len(typed)==2,"Invalid typed residual")
            typ=next(k for k in typed if k!="url")
            require(typ in ("valueReference","valueString","valueBoolean","valueInteger","valueDecimal","valueCoding"),"Unexpected typed residual")
            if typ!="valueReference":require(typed[typ]==v,"Typed residual conflicts with raw value")
        rows[p]=(state,v,typed)
    return rows

def decode_bundle(bundle,variant="workflow",source_zone="America/New_York"):
    policy=read_json(POLICY)
    require(bundle.get("type")=="transaction" and bundle.get("resourceType")=="Bundle","Expected transaction")
    resources=[e["resource"] for e in bundle["entry"]]
    index={key(r):r for r in resources}
    require(len(index)==len(resources),"Duplicate FHIR resource identity")
    context_ids={k:identifier(r,r["resourceType"].lower()) for k,r in index.items() if r["resourceType"] in CONTEXT_TYPES}
    clinical_ids={k:identifier(r,"documentation") for k,r in index.items() if r["resourceType"] in ALLOWED}
    require(len(set(clinical_ids.values()))==len(clinical_ids),"Duplicate documentation identity")
    require(all(r["resourceType"] in set(ALLOWED)|CONTEXT_TYPES|{"Medication"} for r in resources),"Unexpected resource type")
    observed={t:[] for t in ALL_TABLES};evidence=[];used_meds=set()
    def ref(value,ids,types=None):
        require(set(value)=={"reference"} and value["reference"] in ids,"Reference does not resolve to appropriate source identity")
        target=value["reference"]
        if types:require(target.split("/")[0] in types,"Wrong reference type")
        return ids[target]
    def stamp(v):
        d=datetime.fromisoformat(v)
        require(d.tzinfo is not None,"FHIR timestamp missing timezone")
        return d.astimezone(ZoneInfo(source_zone)).replace(tzinfo=None).isoformat(sep=" ")
    for k,r in index.items():
        kind=r["resourceType"]
        if kind not in ALLOWED:continue
        require(set(r)<=COMMON|ALLOWED[kind],"Unexpected clinical content: "+k)
        if kind=="Observation":
            c=one_coding(r["code"])
            require(c.get("system")==OBS_SYSTEM and c.get("code") in OBS_TABLES,"Unknown Observation kind")
            table=OBS_TABLES[c["code"]]
        else:table=TABLES[kind]
        row={"documentation_id":clinical_ids[k]}
        native=set()
        def put(name,value):
            row[name]=value;native.add("/"+name)
        def get(name,field,convert=lambda v:v):
            if field in r:put(name,convert(r[field]))
        get("patient_id","patient" if kind=="AllergyIntolerance" else "subject",lambda v:ref(v,context_ids,{"Patient"}))
        enc=r.get("context",{}).get("encounter",[]) if kind=="DocumentReference" else [r["context"]] if kind=="MedicationAdministration" and "context" in r else [r["encounter"]] if "encounter" in r else []
        if enc:
            require(len(enc)==1,"Multiple encounter references");put("encounter_id",ref(enc[0],context_ids,{"Encounter"}))
        if kind in ("AllergyIntolerance","Condition","MedicationRequest"):
            get("author_id","requester" if kind=="MedicationRequest" else "recorder",lambda v:ref(v,context_ids,{"Practitioner"}))
        if kind=="DocumentReference" and "author" in r:
            require(len(r["author"])==1,"Multiple authors");put("author_id",ref(r["author"][0],context_ids,{"Patient","Practitioner"}))
        if kind in ("AllergyIntolerance","Condition"):get("recorded_at","recordedDate",stamp)
        if kind=="Observation":get("recorded_at","issued",stamp)
        if kind=="DocumentReference":get("recorded_at","date",stamp)
        if kind in ("AllergyIntolerance","Condition"):
            systems=("http://terminology.hl7.org/CodeSystem/allergyintolerance-clinical","http://terminology.hl7.org/CodeSystem/allergyintolerance-verification") if kind=="AllergyIntolerance" else ("http://terminology.hl7.org/CodeSystem/condition-clinical","http://terminology.hl7.org/CodeSystem/condition-ver-status")
            for name,field,system in zip(("clinical_status","verification_status"),("clinicalStatus","verificationStatus"),systems):
                if field in r:
                    c=one_coding(r[field]);require(set(c)=={"system","code"} and c["system"]==system,"Unexpected status coding");put(name,c["code"])
        if kind=="AllergyIntolerance":
            get("substance","code",concept);get("asserted_type","type");get("criticality","criticality");get("onset_at","onsetDateTime",stamp)
            if "reaction" in r:
                details=[]
                for d in r["reaction"]:
                    require(set(d)<={"manifestation","severity"},"Unexpected reaction content")
                    item={}
                    if "manifestation" in d:
                        require(len(d["manifestation"])==1,"Unexpected manifestation multiplicity");item["manifestation"]=concept(d["manifestation"][0])
                    if "severity" in d:item["severity"]=d["severity"]
                    details.append(item)
                put("reaction_details",details)
        if kind=="Condition":get("condition","code",concept)
        if kind in ("MedicationRequest","MedicationAdministration"):
            if "medicationReference" in r:
                med=r["medicationReference"]["reference"]
                require(set(r["medicationReference"])=={"reference"} and med in index and med.startswith("Medication/"),"Medication reference wrong")
                m=index[med];require(set(m)=={"resourceType","id","code"},"Unexpected Medication content");used_meds.add(med)
                put("medication",concept(m["code"]))
            if kind=="MedicationRequest":
                get("status","status");get("ordered_at","authoredOn",stamp)
                ds=r.get("dosageInstruction",[])
                require(len(ds)<=1,"Unexpected dosage count")
                d=ds[0] if ds else {}
                require(set(d)<={"doseAndRate","route"},"Unexpected dosage content")
                rates=d.get("doseAndRate",[]);require(len(rates)<=1,"Unexpected dose count")
                if rates:require(set(rates[0])=={"doseQuantity"},"Unexpected rate content")
                q=rates[0]["doseQuantity"] if rates else {}
            else:
                get("administered_at","effectiveDateTime",stamp);get("order_documentation_id","request",lambda v:ref(v,clinical_ids,{"MedicationRequest"}))
                if "performer" in r:
                    require(len(r["performer"])==1 and set(r["performer"][0])=={"actor"},"Unexpected administration performer")
                    put("administering_actor_id",ref(r["performer"][0]["actor"],context_ids,{"Patient","Practitioner"}))
                d=r.get("dosage",{});require(set(d)<={"dose","route"},"Unexpected administration dosage")
                q=d.get("dose",{})
            require(set(q)<={"value","system","code","unit"},"Unexpected dose Quantity")
            if "value" in q:put("dose",q["value"])
            unit={a:q[b] for a,b in (("system","system"),("code","code"),("display","unit")) if b in q}
            if unit:put("dose_unit",unit)
            if "route" in d:
                require(set(d["route"])=={"text"},"Unexpected route coding");put("route",d["route"]["text"])
        if kind=="Observation":
            if "performer" in r:
                require(len(r["performer"])==1,"Unexpected reporter multiplicity");put("reporter_id",ref(r["performer"][0],context_ids,{"Patient","Practitioner"}))
            start,end=("onset_at","resolved_at") if table=="recorded_reactions" else ("observation_start_at","observation_end_at")
            p=r.get("effectivePeriod",{})
            require(set(p)<={"start","end"},"Unexpected observation period")
            if "start" in p:put(start,stamp(p["start"]))
            if "end" in p:put(end,stamp(p["end"]))
            if table=="recorded_reactions":get("manifestation","valueCodeableConcept",concept)
            elif "valueCodeableConcept" in r:
                c=one_coding(r["valueCodeableConcept"]);require(c.get("system")==OBS_SYSTEM,"Unexpected outcome system");put("outcome_type",c["code"])
        if kind=="DocumentReference":
            get("document_type","type",concept)
            a=r["content"];require(len(a)==1 and set(a[0])=={"attachment"},"Unexpected document content")
            attachment=a[0]["attachment"];require(set(attachment)=={"contentType","data"} and attachment["contentType"]=="text/plain; charset=utf-8","Unexpected attachment metadata")
            put("text",b64decode(attachment["data"],validate=True).decode("utf-8"))
        defaults=policy["default_fields"].get(kind,{})
        for field,value in defaults.items():
            require((field in r and r[field]==value) if variant=="workflow" else field not in r,"Unexpected default "+kind+"."+field)
            evidence.append({"resource":k,"path":"/"+field,"representation":"introduced" if variant=="workflow" else "absent_default"})
        residuals=read_residuals(r)
        # Apply whole residual containers before nested paths. Redundant
        # values must agree; absence may never overwrite a native value.
        for p,(state,value,typed) in sorted(residuals.items(),key=lambda x:(len(pointer_parts(x[0])),x[0])):
            parts=pointer_parts(p);existing=pointer_get(row,parts)
            if state=="absent":
                require(existing is MISSING,"Absent residual contradicts native field: "+p)
            else:
                link_path=(p.endswith("/reaction_documentation_id") or p=="/administration_documentation_id" or (p.startswith("/sections/") and "/documentation_ids/" in p))
                if link_path and state=="present":
                    require(typed is not None and "valueReference" in typed,"Missing typed clinical association: "+p)
                if typed and "valueReference" in typed:
                    require(link_path,"Unexpected typed reference path: "+p)
                    require(ref(typed["valueReference"],clinical_ids)==value,"Residual reference contradicts original ID: "+p)
                if existing is MISSING:
                    pointer_set(row,parts,value)
                else:require(existing==value,"Residual contradicts native field: "+p)
            evidence.append({"resource":k,"path":p,"representation":"residual_"+state,"typed":bool(typed)})
        observed[table].append(row)
        evidence.extend({"resource":k,"path":p,"representation":"native"} for p in sorted(native))
    require(used_meds=={k for k in index if k.startswith("Medication/")},"Orphan or extra Medication resource")
    return observed,evidence

def verify_case(case_id,attachment,bundle,variant="workflow"):
    contract=contract_for(get_scenario(case_id))
    results=[];observed=None;representations=[]
    def check(name,ok,detail=None):results.append({"check":name,"passed":bool(ok),"observed":detail})
    try:observed,representations=decode_bundle(bundle,variant,read_json(POLICY)["source_zone"])
    except (ValueError,KeyError,TypeError,IndexError,AttributeError) as exc:
        check("independent FHIR decoding",False,str(exc))
        return {"case_id":case_id,"passed":False,"checks":results,"representations":[],"contract_sha256":digest(contract)}
    # Exact chart comparison is independent of adapter projection and checks
    # every actual source field, including note bytes, identity and relationships.
    for table in ALL_TABLES:
        expected={r["documentation_id"]:r for r in attachment[table]}
        actual={r["documentation_id"]:r for r in observed[table]}
        check(table+" identity inventory",set(expected)==set(actual),{"expected":len(expected),"actual":len(actual)})
        for did,row in expected.items():
            got=actual.get(did,{})
            for field in sorted(set(row)|set(got)):
                a=row.get(field,MISSING);b=got.get(field,MISSING)
                check(table+"/"+did+"/"+field,a==b,{"expected":None if a is MISSING else a,"actual":None if b is MISSING else b,"expected_present":a is not MISSING,"actual_present":b is not MISSING})
    # For each literal absence contract, require the explicit preservation
    # marker as well as absence in the reconstructed chart (no silent drop).
    by_doc={identifier(e["resource"],"documentation"):e["resource"] for e in bundle["entry"] if e["resource"]["resourceType"] in ALLOWED}
    from documentation.expected_contents import select
    for a in contract["assertions"]:
        if a["layer"]!="clinical" or a["assertion"]!="field_absent":continue
        matched=select(observed,a["entity"],a.get("selector",{}))
        p="/"+a["field"].replace(".","/")
        for row in matched:
            residue=read_residuals(by_doc[row["documentation_id"]])
            check("explicit absence "+row["documentation_id"]+p,p in residue and residue[p][0]=="absent")
    # Reuse the prior independently authored clinical literal expectations.
    # Unchanged baseline checks remain source-side; exact row checks above
    # verify the actual attachment-to-FHIR boundary instead.
    for i,a in enumerate(contract["assertions"],1):
        if a["layer"]!="clinical" or a["assertion"]=="unchanged":continue
        try:ok,detail=evaluate(a,{"clinical":observed})
        except (ValueError,KeyError,TypeError,AttributeError) as exc:ok,detail=False,str(exc)
        check("source contract "+str(i),ok,detail)
    # Additional bounded FHIR-side association probes; don't edit contributor's source contracts.
    if case_id=="C03.05":
        missing=[r for r in observed["recorded_administrations"] if "medication" not in r]
        negative=[r for r in observed["recorded_outcomes"] if r.get("outcome_type")=="no_reaction"]
        check("no-reaction points to exact administration with missing drug",len(missing)==len(negative)==1 and negative[0]["administration_documentation_id"]==missing[0]["documentation_id"])
    if case_id=="C03.04":
        links=[r["administration_documentation_id"] for r in observed["recorded_reactions"]]
        check("distinct reaction attribution",len(links)==len(set(links))==2)
    if case_id=="C03.03":
        negative=[r for r in observed["recorded_outcomes"] if r.get("outcome_type")=="no_reaction"]
        labels=observed["recorded_allergies"]
        check("negative observation ends before label onset",len(negative)==len(labels)==1 and negative[0]["observation_end_at"]<labels[0]["onset_at"])
    return {"case_id":case_id,"passed":all(c["passed"] for c in results),"checks":results,
            "representations":representations,"contract_sha256":digest(contract)}
