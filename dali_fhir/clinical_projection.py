"""Normalize attached clinical assertions, not reality. All target construction is in StructureMaps.

The adapter prepares typed logical fields, references, temporal values, and residual
entries before the engine parses the source. No lookup of hidden clinical truth.
"""
from copy import deepcopy
from dataclasses import fields
from base64 import b64encode
from documentation.attachment import models_for
from transformation.registry import read_json,canonical,digest
from .context import ROOT
from .identity import resource_id,IDENTIFIER_SYSTEM
from .temporal import normalize_datetime

TABLES=("recorded_allergies","recorded_orders","recorded_administrations","recorded_reactions",
        "recorded_outcomes","recorded_conditions","clinical_notes")
KINDS=dict(zip(TABLES,("AllergyIntolerance","MedicationRequest","MedicationAdministration","Observation","Observation","Condition","DocumentReference")))
CORE=("documentation_id","patient_id","encounter_id","author_id","recorded_at","source_system_id")

def policy():
    return read_json(ROOT/"config/transformation/clinical.json")

def residual_entry(path,value=...,state=None):
    if value is ...:
        return {"path":path,"state":state or "absent"}
    if state is None:
        state="null" if value is None else "empty" if value in ("",[],{}) else "present"
    row={"path":path,"state":state,"value_json":canonical(value).decode()}
    if state=="present":
        # Typed scalar and Coding alongside exact JSON fallback. Types survive
        # decoding even for null, arrays, arbitrary objects and invalid codes.
        if type(value) is bool: row["boolean_value"]=value
        elif type(value) is int and -2147483648<=value<=2147483647: row["integer_value"]=value
        elif type(value) in (int,float): row["decimal_value"]=value
        elif isinstance(value,str) and value: row["string_value"]=value
        elif isinstance(value,dict) and value and set(value)<={"system","code","display"} and all(isinstance(v,str) and v for v in value.values()):
            row["coding_value"]=deepcopy(value)
    return row

def coding(value):
    if isinstance(value,dict):
        return {k:v for k,v in value.items() if k in ("system","code","display") and isinstance(v,str) and v}
    return {}

def concept(value):
    c=coding(value)
    if c: return {"coding":[c]}
    if isinstance(value,str) and value: return {"text":value}
    return None

def project_clinical(context,variant="workflow"):
    cfg=policy()
    if variant not in cfg["variants"]: raise ValueError("Unknown clinical map variant")
    if context["unresolved"]: raise ValueError("Resolve context before clinical projection")
    scope=context["attachment_run_id"]
    assertions=context["clinical_assertions"]
    index={r["documentation_id"]:r for r in assertions}
    if len(index)!=len(assertions): raise ValueError("Duplicate clinical assertion identity")
    sources=[]; operations=[]; medications={}
    tz=context["policy"]["timezone"]
    def docref(key,expected,patient):
        if key is None: return None
        row=index.get(key)
        if row is None or row["table"] not in expected or row["assertion"]["patient_id"]!=patient:
            raise ValueError("Unresolved or incompatible clinical reference: "+str(key))
        return row["target_type"]+"/"+row["fhir_id"]
    def medref(row,value):
        c=coding(value)
        if not c: return None
        # No repair from linked order, administration, ingredient or raw catalog.
        key=digest(value)
        rid=resource_id(scope,"Medication",key)
        if key not in medications:
            medications[key]={"table":"medication","target_type":"Medication","source_key":key,
                "source":{"resourceType":"DaliMedicationSource","fhir_id":rid,
                          "medication_code":concept(value)}}
        return "Medication/"+rid
    for entry in assertions:
        table=entry["table"]; r=entry["assertion"]; did=entry["documentation_id"]; refs=entry["references"]
        if KINDS.get(table)!=entry["target_type"]: raise ValueError("Clinical target type mismatch")
        s={"resourceType":"Dali"+table.replace("_"," ").title().replace(" ","")+"Source",
           "fhir_id":entry["fhir_id"],"source_identifier":did,"patient_reference":refs["patient_id"]}
        residual=[]; consumed={"documentation_id","patient_id"}
        def retain(path,value=...,state=None):
            residual.append(residual_entry(path,value,state))
        def mark(field):
            consumed.add(field)
        def copy(field,target=None,allowed=None):
            mark(field)
            v=r.get(field)
            if v is not None and v!="" and (allowed is None or v in allowed):
                s[target or field]=deepcopy(v)
            elif field in r and v not in (None,"") and allowed is not None:
                retain("/"+field,v)
        def time(field,target):
            mark(field)
            if r.get(field):
                try:
                    s[target]=normalize_datetime(r[field],tz)
                    operations.append({"documentation_id":did,"operation":"normalize_datetime","source_path":"/"+field,"source":r[field],"target":s[target]})
                except (ValueError,TypeError) as exc:
                    retain("/"+field,r[field]);operations.append({"documentation_id":did,"operation":"reject_datetime","source_path":"/"+field,"reason":str(exc)})
        def cc(field,target):
            mark(field)
            v=r.get(field); c=concept(v)
            if c: s[target]=c
            if isinstance(v,dict):
                for k in ("system","code","display"):
                    if k not in v: retain("/"+field+"/"+k)
                    elif not isinstance(v[k],str) or not v[k]: retain("/"+field+"/"+k,v[k])
                for k in sorted(set(v)-{"system","code","display"}): retain("/"+field+"/"+k,v[k])
        def link(field,target,expected):
            mark(field)
            if r.get(field) is not None:
                ref=docref(r[field],expected,r["patient_id"])
                if table in ("recorded_reactions","recorded_outcomes"):
                    rr=residual_entry("/"+field,r[field]);rr.pop("string_value",None)
                    rr["reference_value"]={"reference":ref};residual.append(rr)
                else:s[target]=ref
        def actor(field,target,allowed=None):
            mark(field)
            ref=refs.get(field)
            if ref and (allowed is None or ref.split("/")[0] in allowed): s[target]=ref
            elif r.get(field): retain("/"+field,r[field])
        def interval(start,end,target):
            time(start,"_start");time(end,"_end")
            p={k:s.pop("_"+k) for k in ("start","end") if "_"+k in s}
            if p:s[target]=p
        def dose():
            mark("dose");mark("dose_unit")
            v=r.get("dose");unit=coding(r.get("dose_unit"))
            q={}
            if type(v) in (int,float):q["value"]=v
            elif v is not None:retain("/dose",v)
            for k,t in (("system","system"),("code","code"),("display","unit")):
                if k in unit:q[t]=unit[k]
                elif isinstance(r.get("dose_unit"),dict):
                    retain("/dose_unit/"+k,r["dose_unit"].get(k, ...))
            if q:s["dose_quantity"]=q
            mark("route")
            if isinstance(r.get("route"),str) and r["route"]:s["route_concept"]={"text":r["route"]}
        if refs.get("encounter_id"):s["encounter_reference"]=refs["encounter_id"]
        mark("encounter_id")
        # Recording source is explicit residual, not an invented author of an event.
        if table=="recorded_allergies":
            actor("author_id","author_reference",{"Practitioner"})
            time("recorded_at","recorded_time");time("onset_at","onset_time")
            copy("asserted_type",allowed={"allergy","intolerance"})
            copy("clinical_status",allowed={"active","inactive","resolved"})
            copy("verification_status",allowed={"unconfirmed","confirmed","refuted","entered-in-error"})
            copy("criticality",allowed={"low","high","unable-to-assess"})
            cc("substance","substance_concept")
            mark("reaction_details")
            reactions=[]
            for i,detail in enumerate(r.get("reaction_details") or []):
                p="/reaction_details/"+str(i);out={}
                c=concept(detail.get("manifestation"))
                if c:out["manifestation_concept"]=c
                if "severity" in detail and detail["severity"] in ("mild","moderate","severe"):out["severity"]=detail["severity"]
                if out:reactions.append(out)
                for key in ("manifestation","severity","reaction_documentation_id"):
                    value=detail.get(key,...)
                    if key=="reaction_documentation_id" and value is not ... and value is not None:
                        ref=docref(value,("recorded_reactions",),r["patient_id"])
                        residual.append(residual_entry(p+"/"+key,value))
                        residual[-1].pop("string_value",None)
                        residual[-1]["reference_value"]={"reference":ref}
                    elif key not in detail or value is None or value in ("",[],{}) or key=="severity" and "severity" not in out:
                        retain(p+"/"+key,value)
                    elif key=="manifestation" and isinstance(value,dict):
                        for k in ("system","code","display"):
                            if k not in value or not value[k]:retain(p+"/manifestation/"+k,value.get(k,...))
                if not out:retain(p,detail)
            if reactions:s["reactions"]=reactions
        elif table=="recorded_orders":
            actor("author_id","author_reference",{"Practitioner"})
            copy("status",allowed={"active","on-hold","cancelled","completed","entered-in-error","stopped","draft","unknown"})
            time("ordered_at","ordered_time");dose()
            mark("medication");ref=medref(r,r.get("medication"))
            if ref:s["medication_reference"]=ref
            # Original coding retained on each assertion in addition to referenced Medication.
            if "medication" in r:retain("/medication",r["medication"])
        elif table=="recorded_administrations":
            actor("administering_actor_id","actor_reference")
            time("administered_at","administered_time");dose()
            link("order_documentation_id","order_reference",("recorded_orders",))
            mark("medication");ref=medref(r,r.get("medication"))
            if ref:s["medication_reference"]=ref
            if "medication" in r:retain("/medication",r["medication"])
        elif table in ("recorded_reactions","recorded_outcomes"):
            actor("reporter_id","reporter_reference")
            link("administration_documentation_id","administration_reference",("recorded_administrations",))
            time("recorded_at","recorded_time")
            s["observation_code"]={"coding":[{"system":cfg["observation_code_system"],"code":"documented-reaction" if table=="recorded_reactions" else "documented-exposure-outcome"}]}
            if table=="recorded_reactions":
                cc("manifestation","observation_value")
                interval("onset_at","resolved_at","effective_period")
            else:
                mark("outcome_type")
                if r.get("outcome_type"):s["observation_value"]={"coding":[{"system":cfg["observation_code_system"],"code":r["outcome_type"]}]}
                link("reaction_documentation_id","reaction_reference",("recorded_reactions",))
                interval("observation_start_at","observation_end_at","effective_period")
        elif table=="recorded_conditions":
            actor("author_id","author_reference",{"Practitioner"})
            time("recorded_at","recorded_time")
            copy("clinical_status",allowed={"active","recurrence","relapse","inactive","remission","resolved"})
            copy("verification_status",allowed={"unconfirmed","provisional","differential","confirmed","refuted","entered-in-error"})
            cc("condition","condition_concept")
        elif table=="clinical_notes":
            actor("author_id","author_reference")
            time("recorded_at","recorded_time");cc("document_type","document_concept")
            mark("text")
            if isinstance(r.get("text"),str) and r["text"]:
                s["note_data"]=b64encode(r["text"].encode("utf-8")).decode("ascii")
            # Section membership and original ordered IDs are residual, not inferred Composition.
            for i,sec in enumerate(r.get("sections") or []):
                for j,key in enumerate(sec["documentation_ids"]):
                    ref=docref(key,TABLES,r["patient_id"])
                    rr=residual_entry("/sections/"+str(i)+"/documentation_ids/"+str(j),key)
                    rr.pop("string_value",None);rr["reference_value"]={"reference":ref};residual.append(rr)
        if table=="recorded_orders":
            q=s.pop("dose_quantity",None);route=s.pop("route_concept",None)
            dosage={}
            if q:dosage["doseAndRate"]=[{"doseQuantity":q}]
            if route:dosage["route"]=route
            if dosage:s["dosage"]=dosage
        if table=="recorded_administrations":
            dosage={k:s.pop(k) for k in ("dose_quantity","route_concept") if k in s}
            if dosage:s["administration_dosage"]=dosage
        # Explicit missing/null/empty states for all defined fields, plus any unmapped content.
        # Don't double-capture a residual path already emitted.
        schema=2 if table=="recorded_conditions" or "criticality" in r or "reaction_uncertainty" in r else 1
        if table=="recorded_allergies": schema=2
        known={f.name for f in fields(models_for(schema)[table])}
        for field in sorted(known|set(r)):
            path="/"+field
            if any(e["path"]==path for e in residual):continue
            if field not in r:retain(path)
            elif field not in consumed or r[field] in (None,"",[],{}):retain(path,r[field])
        if residual:s["residual"]=residual
        sources.append({"table":table,"target_type":entry["target_type"],"source_key":did,"source":s})
    return {"schema_version":1,"attachment_run_id":scope,"context_sha256":digest(context),
            "policy":cfg,"policy_sha256":digest(cfg),"variant":variant,
            "sources":[medications[k] for k in sorted(medications)]+sources,"adapter_operations":operations}
