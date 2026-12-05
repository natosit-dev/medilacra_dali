"""Portable immutable execution JSON and checksum-verified research archive."""
import io
import base64
import zipfile
import hashlib
from pathlib import Path
from uuid import UUID
from .registry import canonical, digest, parse_json, write_immutable, read_json, identify
from .configuration import validate_config
from .evidence import project, correspondence

MAX_PACKAGE=128*1024*1024

def check_record(record):
    if not isinstance(record,dict) or record.get("schema_version")!=1:
        raise ValueError("Unsupported execution record")
    eid=record.get("execution_id")
    if not isinstance(eid,str) or str(UUID(eid))!=eid:
        raise ValueError("Invalid execution ID")
    artifacts=record["artifacts"]
    if not artifacts or record["artifact_refs"]!=[identify(a) for a in artifacts]:
        raise ValueError("Artifact identities disagree")
    validate_config(record["configuration"],artifacts[-1])
    projected,ops=project(record["source"],record["configuration"])
    if projected!=record["projection"]:
        raise ValueError("Projection differs from recorded source/configuration")
    expected=ops+(correspondence(record["source"],record["target"],record["correspondence_pairs"]) if record["target"] is not None else [])
    if record["operation_records"]!=expected:
        raise ValueError("Operation evidence differs")
    if "execution_fingerprint" in record:
        effective=[{k:v for k,v in a.items() if k!="meta"} for a in record["effective_artifacts"]]
        expected_fingerprint=digest({"source":record["source"],"projection":projected,"configuration":record["configuration"],
            "artifacts":record["artifact_refs"],"effective_artifacts":effective,"engine":record["engine"],
            "correspondence_pairs":record["correspondence_pairs"]})
        if record["execution_fingerprint"]!=expected_fingerprint:
            raise ValueError("Execution fingerprint mismatch")
    for op in record["http_operations"]:
        body=base64.b64decode(op["response_b64"],validate=True)
        if hashlib.sha256(body).hexdigest()!=op["response_sha256"]:
            raise ValueError("HTTP response checksum mismatch")
        request=op["request"]
        if op["request_sha256"]!=(digest(request) if request is not None else None):
            raise ValueError("HTTP request checksum mismatch")
        try:
            decoded=parse_json(body)
        except (ValueError,UnicodeError):
            decoded=None
        if decoded!=op["payload"]:
            raise ValueError("HTTP parsed response mismatch")
    return eid

class ExecutionStore:
    def __init__(self,root):
        self.root=Path(root)/"executions"
    def save(self,record):
        eid=check_record(record)
        write_immutable(self.root/(eid+".json"),canonical(record))
        return eid
    def get(self,eid):
        if str(UUID(eid))!=eid:
            raise ValueError("Invalid execution ID")
        record=read_json(self.root/(eid+".json"))
        if check_record(record)!=eid:
            raise ValueError("Execution identity mismatch")
        return record
    def list(self):
        return [self.get(p.stem) for p in sorted(self.root.glob("*.json"))]

def export_package(record):
    check_record(record)
    execution=canonical(record)
    ops=b"".join(canonical(op)+b"\n" for op in record["operation_records"])
    content={"execution.json":execution,"operations.jsonl":ops}
    manifest={"schema_version":1,"scope":"research execution evidence; not clinical-only exchange",
              "files":{name:{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)} for name,raw in content.items()}}
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w",zipfile.ZIP_DEFLATED) as z:
        for name,raw in {**content,"manifest.json":canonical(manifest)}.items():
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0))
            z.writestr(info,raw,compress_type=zipfile.ZIP_DEFLATED)
    return buffer.getvalue()

def inspect_package(raw):
    if len(raw)>MAX_PACKAGE:
        raise ValueError("Package exceeds size limit")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        infos=z.infolist()
        if len(infos)!=3 or {i.filename for i in infos}!={"execution.json","operations.jsonl","manifest.json"} or sum(i.file_size for i in infos)>MAX_PACKAGE:
            raise ValueError("Unexpected package inventory or expanded size")
        manifest=parse_json(z.read("manifest.json"))
        if manifest.get("schema_version")!=1 or set(manifest.get("files",{}))!={"execution.json","operations.jsonl"}:
            raise ValueError("Invalid manifest")
        content={}
        for name,expected in manifest["files"].items():
            content[name]=z.read(name)
            if expected!={"sha256":hashlib.sha256(content[name]).hexdigest(),"bytes":len(content[name])}:
                raise ValueError("Package checksum mismatch")
        record=parse_json(content["execution.json"])
        check_record(record)
        if content["operations.jsonl"]!=b"".join(canonical(op)+b"\n" for op in record["operation_records"]):
            raise ValueError("Operation record mismatch")
        return record

def restore_package(raw,store):
    return store.save(inspect_package(raw))
