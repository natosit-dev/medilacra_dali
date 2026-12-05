"""Transport success, validation outcome and preservation are independent."""
def summarize(record):
    if record is None:
        return {"status":"not_run","issues":[],"terminology":"unverified"}
    payload=record.get("payload")
    if not 200 <= record.get("status",0)<300 or not isinstance(payload,dict) or payload.get("resourceType")!="OperationOutcome" or not isinstance(payload.get("issue"),list):
        return {"status":"unavailable","issues":[],"terminology":"unverified"}
    issues=payload["issue"]
    return {"status":"errors" if any(i.get("severity") in ("fatal","error") for i in issues) else "no_errors",
            "issues":issues,"terminology":"unverified"}
