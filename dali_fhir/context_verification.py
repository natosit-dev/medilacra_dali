"""Independent bounded assertions on actual context output, not map introspection."""
def verify_context(projection,resources):
    failures=[]
    actual={}
    for r in resources:
        key=r.get("resourceType","")+"/"+r.get("id","")
        if key in actual: failures.append("Duplicate target "+key)
        actual[key]=r
    expected={i["resource_type"]+"/"+i["source"]["fhir_id"]:i for i in projection["sources"]}
    if set(actual)!=set(expected): failures.append("Resource inventory differs")
    count=0
    def check(condition,label):
        nonlocal count
        count+=1
        if not condition: failures.append(label)
    def resolve(ref,kind,label):
        check(isinstance(ref,str) and ref.startswith(kind+"/") and ref in actual,label)
    for key,item in expected.items():
        if key not in actual: continue
        s=item["source"];r=actual[key];kind=item["resource_type"]
        check(r.get("identifier")==[{"system":s["identifier_system"],"value":s["source_identifier"]}],key+" identifier")
        allowed={"resourceType","id","identifier"}
        if kind in ("Patient","Practitioner"):
            allowed.add("name")
            check(r.get("name")==([{"text":s["name_text"]}] if "name_text" in s else None),key+" name")
            if kind=="Patient":
                allowed.add("birthDate")
                check(r.get("birthDate")==s.get("birth_date"),key+" birth date")
        if kind=="Organization":
            allowed.update(("name","active","type"))
            check(r.get("name")==s["name"] and r.get("active")==s["active"],key+" organization")
            check(r.get("type")==[{"coding":[s["organization_type"]]}],key+" type")
        if kind=="Location":
            allowed.update(("name","status","mode","managingOrganization"))
            check(all(r.get(k)==s[k] for k in ("name","status","mode")),key+" location")
            ref=r.get("managingOrganization",{}).get("reference")
            check(ref==s["organization_reference"],key+" organization")
            resolve(ref,"Organization",key+" organization resolution")
        if kind=="Encounter":
            allowed.update(("subject","serviceProvider","location","class","status","period"))
            check(r.get("class")==s.get("encounter_class") and r.get("status")==s.get("status"),key+" class/status")
            check(r.get("period")=={k:s["period_"+k] for k in ("start","end") if "period_"+k in s},key+" period")
            for field,source,typ in (("subject","patient_reference","Patient"),("serviceProvider","organization_reference","Organization")):
                ref=r.get(field,{}).get("reference")
                check(ref==s[source],key+" "+field)
                resolve(ref,typ,key+" "+field+" resolution")
            loc=r.get("location",[])
            check(loc==[{"location":{"reference":s["location_reference"]}}],key+" location")
            if loc: resolve(loc[0].get("location",{}).get("reference"),"Location",key+" location resolution")
        check(set(r)<=allowed,key+" unexpected content")
    for row in projection["clinical_assertions"]:
        for field,ref in row["references"].items():
            check(ref in actual,row["documentation_id"]+" "+field+" reference")
    return {"passed":not failures,"assertion_count":count,"failures":failures}
