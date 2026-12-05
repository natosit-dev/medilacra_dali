"""R4 Matchbox HTTP adapter harvested from D.0. Local disposable endpoint only."""
import base64
import hashlib
import urllib.error
import urllib.parse
import urllib.request
from .registry import canonical, parse_json, identify

IMAGE = "europe-west6-docker.pkg.dev/ahdis-ch/ahdis/matchbox@sha256:d73b558b87ead55a63c35174b53bca655d48f77abdd22db3ca5f68032533f51a"
DEFAULT_BASE = "http://127.0.0.1:8080/matchboxv3/fhir"
MAX_RESPONSE = 32 * 1024 * 1024

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def successful(record):
    return 200 <= record["status"] < 300

def normalized(resource, original):
    value = dict(resource)
    if "meta" not in original:
        value.pop("meta", None)
    if "id" not in original:
        value.pop("id", None)
    if resource.get("resourceType") == "StructureDefinition" and "snapshot" not in original:
        value.pop("snapshot", None)
    return value

class Matchbox:
    def __init__(self, base=DEFAULT_BASE, timeout=90):
        u = urllib.parse.urlsplit(base)
        if u.scheme != "http" or u.hostname not in ("127.0.0.1","localhost","::1") or u.username or u.password or u.query or u.fragment:
            raise ValueError("Use a local HTTP Matchbox endpoint; remote/credentialed endpoints are not supported in D.1")
        self.base = base.rstrip("/")
        self.timeout = timeout
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.operations = []

    def request(self, method, path, body=None):
        data = None if body is None else canonical(body)
        request = urllib.request.Request(self.base+path, data=data, method=method, headers={
            "Accept":"application/fhir+json","Content-Type":"application/fhir+json"})
        status, headers, raw = 0, {}, b""
        error = None
        try:
            try:
                response = self.opener.open(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                response = exc
            with response:
                status, headers = response.status, dict(response.headers)
                raw = response.read(MAX_RESPONSE+1)
                if len(raw)>MAX_RESPONSE:
                    error = "response exceeded byte limit"
                    raw = raw[:MAX_RESPONSE]
        except (OSError, urllib.error.URLError) as exc:
            error = str(exc)
        try:
            payload = parse_json(raw)
        except (ValueError, UnicodeError):
            payload = None
        record = {"evidence_type":"engine_http","method":method,"path":path,
                  "request":body,"request_sha256":hashlib.sha256(data).hexdigest() if data is not None else None,
                  "status":status,"headers":headers,"response_b64":base64.b64encode(raw).decode("ascii"),
                  "response_sha256":hashlib.sha256(raw).hexdigest(),"payload":payload,"error":error}
        self.operations.append(record)
        if error:
            raise RuntimeError(error)
        return record

    def metadata(self):
        r = self.request("GET","/metadata")
        m = r["payload"]
        if not successful(r) or not isinstance(m,dict) or m.get("resourceType")!="CapabilityStatement" or m.get("fhirVersion")!="4.0.1":
            raise RuntimeError("Matchbox R4 metadata unavailable")
        return {"fhir_version":m["fhirVersion"],"software":m.get("software",{}),
                "declared_image":IMAGE,"image_verification":"declared; verify Docker runtime separately","base":self.base}

    def lookup(self, resource):
        ref = identify(resource)
        r = self.request("GET","/"+ref["resource_type"]+"?"+urllib.parse.urlencode({"url":ref["url"]}))
        b = r["payload"]
        if not successful(r) or not isinstance(b,dict) or b.get("resourceType")!="Bundle":
            raise RuntimeError("Canonical lookup failed")
        if any(link.get("relation")=="next" for link in b.get("link",[])):
            raise RuntimeError("Canonical lookup paginated; refuse ambiguous selection")
        return [e["resource"] for e in b.get("entry",[]) if isinstance(e.get("resource"),dict)
                and e["resource"].get("resourceType")==ref["resource_type"] and e["resource"].get("url")==ref["url"]]

    def register(self, resource):
        ref = identify(resource)
        matches = self.lookup(resource)
        if not matches:
            r = self.request("POST","/"+ref["resource_type"],resource)
            if not successful(r):
                raise RuntimeError("Artifact registration failed: "+ref["url"])
            matches = self.lookup(resource)
        if len(matches)!=1 or matches[0].get("version")!=ref["version"]:
            raise RuntimeError("Canonical/version collision on server; use a clean engine or unique canonical")
        effective = matches[0]
        # Fail closed if executable map/concept differs. Allow only generated snapshot
        # and server identity metadata to differ for StructureDefinition.
        if normalized(effective,resource)!=resource:
            raise RuntimeError("Registered artifact differs from submitted content: "+ref["url"])
        if ref["resource_type"]=="StructureDefinition" and not effective.get("snapshot",{}).get("element"):
            raise RuntimeError("Missing effective snapshot")
        return effective

    def transform(self,mapping,source):
        return self.request("POST","/StructureMap/$transform?"+urllib.parse.urlencode({"source":mapping["url"]}),source)

    def validate(self,target):
        kind=target.get("resourceType","")
        if not kind.isascii() or not kind.isalpha():
            raise ValueError("Invalid target resource type")
        return self.request("POST","/"+kind+"/$validate",target)
