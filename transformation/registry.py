"""Immutable JSON artifacts; canonical identity is distinct from content hash."""
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from urllib.parse import urlsplit

TYPES = {"StructureDefinition", "StructureMap", "ConceptMap"}
HASH = re.compile(r"[0-9a-f]{64}")

def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")

def digest(value):
    return hashlib.sha256(canonical(value)).hexdigest()

def parse_json(raw):
    def pairs(items):
        obj = {}
        for key, value in items:
            if key in obj:
                raise ValueError("Duplicate JSON key: " + key)
            obj[key] = value
        return obj
    def invalid(value):
        raise ValueError("Invalid JSON number: " + value)
    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)

def read_json(path):
    return parse_json(Path(path).read_bytes())

def write_immutable(path, raw):
    """Atomic create; identical writes are idempotent, never overwrite."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if path.read_bytes() != raw:
                raise ValueError("Immutable content collision: " + str(path))
    finally:
        os.unlink(temp)

def identify(resource):
    if not isinstance(resource, dict) or resource.get("resourceType") not in TYPES:
        raise ValueError("Expected versioned FHIR conformance artifact")
    url, version = resource.get("url"), resource.get("version")
    if not isinstance(url, str) or not isinstance(version, str) or not version.strip():
        raise ValueError("Canonical URL and explicit version required")
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.netloc or "|" in url or u.fragment or u.query:
        raise ValueError("Expected absolute canonical HTTP(S) URL")
    return {"resource_type": resource["resourceType"], "url": url, "version": version, "sha256": digest(resource)}

class Registry:
    def __init__(self, root):
        self.root = Path(root) / "artifacts"

    def list(self):
        return [identify(self.get(p.stem)) for p in sorted(self.root.glob("*.json"))]

    def get(self, sha):
        if not isinstance(sha, str) or not HASH.fullmatch(sha):
            raise ValueError("Invalid artifact digest")
        resource = read_json(self.root / (sha + ".json"))
        if identify(resource)["sha256"] != sha:
            raise ValueError("Artifact hash mismatch")
        return resource

    def add(self, resource):
        ref = identify(resource)
        # One immutable blob per canonical version. Single writer local workbench.
        for previous in self.list():
            if all(previous[k] == ref[k] for k in ("resource_type","url","version")) and previous != ref:
                raise ValueError("Canonical/version already registered with different content; increment version")
        write_immutable(self.root / (ref["sha256"] + ".json"), canonical(resource))
        return ref
