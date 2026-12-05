"""DALI-specific input boundary. Never expose hidden clinical reality to Matchbox.

The adapter only reads patients and encounters from reality. Attached assertions
are preserved separately and exactly; no baseline assertions or private evidence
are supplied to the transformation engine.
"""
from copy import deepcopy
from pathlib import Path
from collections import defaultdict
from documentation.attachment import index_records,validate_references
from documentation.generators import snapshot_tables,digest as clinical_digest
from transformation.registry import read_json,digest
from .identity import resource_id,reference,IDENTIFIER_SYSTEM
from .temporal import normalize_datetime
from zoneinfo import ZoneInfo

ROOT=Path(__file__).resolve().parents[1]
PROVIDER_ROLES=("ordering","attending","mid_level","referring")
PATIENT_FIELDS=("patient_id","patient_name","date_of_birth","sex","gender")
ENCOUNTER_FIELDS=("encounter_id","patient_id","patient_class","assigned_patient_location",
                  "admit_datetime","discharge_datetime")+tuple(
                      role+"_provider_"+suffix for role in PROVIDER_ROLES for suffix in ("id","name"))
CLINICAL_TARGETS={"recorded_allergies":"AllergyIntolerance","recorded_orders":"MedicationRequest",
                  "recorded_administrations":"MedicationAdministration","recorded_reactions":"Observation",
                  "recorded_outcomes":"Observation","clinical_notes":"DocumentReference","recorded_conditions":"Condition"}

def load_policy():
    return read_json(ROOT/"config/transformation/context.json")

def load_fixture():
    return read_json(ROOT/"ref/organizational_context.json")

def validate_policy(policy):
    if policy.get("schema_version")!=1 or policy.get("identity")!={"strategy":"uuid5","scope":"attachment_run_id","fixed_context_scope":"fixture_id"}:
        raise ValueError("Unsupported context identity policy")
    tz=policy["timezone"]
    if set(tz)!={"naive_source","output","display","ambiguous_time","nonexistent_time"} or tz["ambiguous_time"]!="reject" or tz["nonexistent_time"]!="reject":
        raise ValueError("Only explicit DST rejection policies supported")
    for k in ("naive_source","output","display"): ZoneInfo(tz[k])
    if policy["encounter_status_policy"]!="finished_if_discharge_recorded":
        raise ValueError("Unsupported encounter status policy")

def context_rows(reality):
    """Only two allowlisted tables, no encounter billing or clinical facts."""
    return {"patients":[{k:deepcopy(p[k]) for k in PATIENT_FIELDS if k in p} for p in reality["patients"]],
            "encounters":[{k:deepcopy(e[k]) for k in ENCOUNTER_FIELDS if k in e} for e in reality["encounters"]]}

def unique(rows,key):
    result={}
    for row in rows:
        value=row[key]
        if not isinstance(value,str) or not value or value in result:
            raise ValueError("Invalid or duplicate context identity: "+key)
        result[value]=row
    return result

def project_context(attachment,context,policy=None,fixture=None):
    policy=deepcopy(load_policy() if policy is None else policy)
    fixture=deepcopy(load_fixture() if fixture is None else fixture)
    validate_policy(policy)
    if set(context)!={"patients","encounters"}:
        raise ValueError("Context input must contain only patient and encounter tables")
    if any(set(p)-set(PATIENT_FIELDS) for p in context["patients"]) or any(set(e)-set(ENCOUNTER_FIELDS) for e in context["encounters"]):
        raise ValueError("Non-allowlisted context field")
    if fixture.get("schema_version")!=1 or not fixture.get("fixture_id") or not fixture.get("version") or fixture["location"]["managing_organization"]!=fixture["organization"]["identifier"]:
        raise ValueError("Invalid fixed organization/location fixture")
    index=index_records(attachment,"attachment_run_id")
    validate_references(index)
    scope=attachment["attachment_run_id"]
    patients=unique(context["patients"],"patient_id")
    encounters=unique(context["encounters"],"encounter_id")
    used_patients={r["patient_id"] for _,r in index.values()}
    used_encounters={r["encounter_id"] for _,r in index.values() if r["encounter_id"] is not None}
    missing=[]
    operations=[]
    sources=[]
    lookup={}
    fixed_scope=fixture["fixture_id"]
    def add(kind,key,values,identity_scope=scope):
        rid=resource_id(identity_scope,kind,key)
        logical={"resourceType":"Dali"+kind+"Context","fhir_id":rid,"identifier_system":IDENTIFIER_SYSTEM+"/"+kind.lower(),"source_identifier":key,**values}
        if (kind,key) in lookup:
            raise ValueError("Duplicate projected identity")
        lookup[kind,key]=kind+"/"+rid
        sources.append({"resource_type":kind,"source_key":key,"identity_scope":identity_scope,"source":logical})
        return kind+"/"+rid
    org=fixture["organization"]; loc=fixture["location"]
    org_ref=add("Organization",org["identifier"],{"name":org["name"],"active":org["active"],"organization_type":org["type"]},fixed_scope)
    loc_ref=add("Location",loc["identifier"],{"name":loc["name"],"status":loc["status"],"mode":loc["mode"],"organization_reference":org_ref},fixed_scope)
    for key in sorted(used_patients):
        if key not in patients:
            missing.append({"kind":"Patient","key":key,"reason":"missing_context"});continue
        p=patients[key]
        vals={}
        if p.get("patient_name"): vals["name_text"]=p["patient_name"]
        if p.get("date_of_birth"): vals["birth_date"]=p["date_of_birth"]
        # Synthetic source sex/gender are not unambiguously administrative gender.
        # Preserve source values as evidence; don't infer a FHIR gender.
        add("Patient",key,vals)
    # Providers may be resolved only within the patient's encounter context.
    # No new patient/encounter resource may be generated merely to resolve an actor.
    provider_candidates=defaultdict(set)
    for e in context["encounters"]:
        if e["patient_id"] not in used_patients: continue
        for role in PROVIDER_ROLES:
            pid=e.get(role+"_provider_id")
            if pid: provider_candidates[e["patient_id"],pid].add(e.get(role+"_provider_name") or "")
    actor_keys=set()
    for _,row in index.values():
        for field in ("author_id","reporter_id","administering_actor_id"):
            if row.get(field): actor_keys.add((row["patient_id"],row[field]))
    # Include only documented actors, not all providers embedded in reality.
    provider_names=defaultdict(set)
    for patient,key in sorted(actor_keys):
        if key==patient: continue
        names=provider_candidates.get((patient,key),set())
        if not names:
            missing.append({"kind":"Actor","key":key,"patient_id":patient,"reason":"unresolved_documented_actor"});continue
        provider_names[key].update(names)
    for key,names in sorted(provider_names.items()):
        nonempty=names-{""}
        if len(nonempty)>1:
            missing.append({"kind":"Practitioner","key":key,"reason":"conflicting_names"});continue
        add("Practitioner",key,{"name_text":next(iter(nonempty))} if nonempty else {})
    for key in sorted(used_encounters):
        e=encounters.get(key)
        if e is None:
            missing.append({"kind":"Encounter","key":key,"reason":"missing_context"});continue
        referenced_patients={r["patient_id"] for _,r in index.values() if r["encounter_id"]==key}
        if referenced_patients!={e["patient_id"]}:
            missing.append({"kind":"Encounter","key":key,"reason":"patient_mismatch"});continue
        patient_ref=lookup.get(("Patient",e["patient_id"]))
        if not patient_ref: continue
        vals={"patient_reference":patient_ref,"organization_reference":org_ref,"location_reference":loc_ref}
        if e.get("patient_class") in policy["encounter_class"]:
            vals["encounter_class"]=deepcopy(policy["encounter_class"][e["patient_class"]])
        else: missing.append({"kind":"Encounter","key":key,"reason":"unmapped_class","value":e.get("patient_class")})
        if e.get("discharge_datetime"): vals["status"]="finished"
        else: missing.append({"kind":"Encounter","key":key,"reason":"status_unavailable"})
        for field,target in (("admit_datetime","period_start"),("discharge_datetime","period_end")):
            if e.get(field):
                try:
                    normalized=normalize_datetime(e[field],policy["timezone"])
                    vals.setdefault("period",{})[target.removeprefix("period_")]=normalized
                    operations.append({"operation":"normalize_datetime","source_key":key,"field":field,"source":e[field],"target":normalized})
                except ValueError as exc:
                    missing.append({"kind":"Encounter","key":key,"reason":str(exc),"field":field})
        # Preserve raw local location separately; fixed fixture not a lookup claim.
        operations.append({"operation":"apply_fixed_location","source_key":key,"source_location":e.get("assigned_patient_location"),"target":loc_ref})
        add("Encounter",key,vals)
    clinical=[]
    for doc_id,(table,row) in sorted(index.items()):
        refs={}
        for field,kind in (("patient_id","Patient"),("encounter_id","Encounter")):
            key=row.get(field)
            if key is not None:
                refs[field]=lookup.get((kind,key))
        for field in ("author_id","reporter_id","administering_actor_id"):
            key=row.get(field)
            if key is not None:
                kind="Patient" if key==row["patient_id"] else "Practitioner"
                # Explicit actor type must agree with identity when available.
                if field=="administering_actor_id" and row.get("administering_actor_type") not in (None,"unspecified","patient" if kind=="Patient" else "provider"):
                    missing.append({"kind":"Actor","key":key,"reason":"actor_type_conflict"})
                    refs[field]=None
                elif kind=="Practitioner" and (row["patient_id"],key) not in provider_candidates:
                    refs[field]=None
                else: refs[field]=lookup.get((kind,key))
        for field,ref in refs.items():
            if ref is None: missing.append({"kind":"Reference","key":doc_id,"field":field,"reason":"unresolved"})
        # Clinical IDs allocated, not transformed in D.2. No merging duplicate assertions.
        target=CLINICAL_TARGETS[table]
        clinical.append({"table":table,"documentation_id":doc_id,"target_type":target,
                         "fhir_id":resource_id(scope,target,doc_id),"references":refs,"assertion":deepcopy(row)})
    permitted={"patients":[patients[k] for k in sorted(used_patients & patients.keys())],
               "encounters":[encounters[k] for k in sorted(used_encounters & encounters.keys())]}
    # Record only the actor evidence actually used, even for encounterless labels.
    actor_context=[{"patient_id":p,"actor_id":a,"names":sorted(provider_candidates.get((p,a),set()))}
                   for p,a in sorted(actor_keys) if p!=a]
    return {"schema_version":1,"attachment_run_id":scope,"attachment_sha256":clinical_digest(attachment),
            "policy":policy,"policy_sha256":digest(policy),"fixed_context":fixture,"fixed_context_sha256":digest(fixture),
            "permitted_context":permitted,"actor_context":actor_context,
            "sources":sources,"clinical_assertions":clinical,"context_operations":operations,"unresolved":missing}

def from_db(db,attachment_id,policy=None):
    """Resolve stored lineage; only allowlisted context and attachment leave this boundary."""
    from storage_documentation import export_attachment,export_documentation
    from storage_dali import export_snapshot
    attachment,mutation=export_attachment(attachment_id,db)
    _,evidence=export_documentation(mutation["documentation_run_id"],db)
    reality=export_snapshot(evidence["reality_run_id"],db)
    if clinical_digest(reality)!=evidence["reality_sha256"]:
        raise ValueError("Reality lineage mismatch")
    return project_context(attachment,context_rows(reality),policy)
