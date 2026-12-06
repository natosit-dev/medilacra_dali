"""Dataset isolation; fixed organizational context is an explicit exception."""
from uuid import NAMESPACE_URL, uuid5
from transformation.registry import canonical

IDENTIFIER_SYSTEM = "https://natosit-dev.github.io/medilacra_dali/identifier"

def resource_id(scope, kind, key):
    if any(not isinstance(x,str) or not x for x in (scope,kind,key)):
        raise ValueError("Identity requires nonempty scope, resource type and source key")
    return str(uuid5(NAMESPACE_URL,canonical(["dali-fhir-identity-v1",scope,kind,key]).decode()))

def reference(scope,kind,key):
    return kind+"/"+resource_id(scope,kind,key)
