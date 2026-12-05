"""Transport success, validation outcome and preservation are independent."""
from copy import deepcopy
import re


def summarize(record):
    if record is None:
        return {"status":"not_run","issues":[],"terminology":"unverified"}
    payload=record.get("payload")
    if not 200 <= record.get("status",0)<300 or not isinstance(payload,dict) or payload.get("resourceType")!="OperationOutcome" or not isinstance(payload.get("issue"),list):
        return {"status":"unavailable","issues":[],"terminology":"unverified"}
    issues=payload["issue"]
    return {"status":"errors" if any(i.get("severity") in ("fatal","error") for i in issues) else "no_errors",
            "issues":issues,"terminology":"unverified"}

# Matchbox 4.1.21's informational validation report includes elapsed time twice.
# Only these two documented fields are volatile in the observed local replay.
MATCHBOX_METADATA = "http://matchbox.health/validation"
DURATION = re.compile(r"(?<=\. Duration: )\d+(?:\.\d+)?(?=s\. powered by matchbox )")

def comparison_view(validation):
    """Comparison-only projection; never modify stored validation or HTTP evidence.

    Preserve issue ordering, multiplicity, all findings, package/profile/validator
    metadata, session ID and every other value. Normalize only the known paired
    elapsed-time fields in a recognizable Matchbox informational report.
    Unknown or malformed metadata is compared exactly.
    """
    view = deepcopy(validation)
    for issue in view.get("issues", []):
        if issue.get("severity") != "information" or issue.get("code") != "informational":
            continue
        diagnostic = issue.get("diagnostics", "")
        if not isinstance(diagnostic, str) or not diagnostic.startswith("Validation for profile "):
            continue
        matches = [e for e in issue.get("extension", []) if e.get("url") == MATCHBOX_METADATA]
        if len(matches) != 1 or len(DURATION.findall(diagnostic)) != 1:
            continue
        totals = [e for e in matches[0].get("extension", []) if e.get("url") == "total"]
        if len(totals) != 1:
            continue
        duration = totals[0].get("valueDuration", {})
        if not isinstance(duration, dict) or duration.get("unit") != "ms":
            continue
        value = duration.get("value")
        if type(value) not in (int, float) or not 0 <= value < float("inf"):
            continue
        issue["diagnostics"] = DURATION.sub("<elapsed>", diagnostic)
        duration["value"] = "<elapsed>"
    return view

def compare_validation(original, replayed):
    """Exact summary equality and narrowly defined substantive equivalence."""
    usable = {"no_errors", "errors"}
    return {
        "validation_equal": original == replayed,
        "validation_equivalent": (
            original.get("status") in usable
            and replayed.get("status") in usable
            and comparison_view(original) == comparison_view(replayed)
        ),
    }
