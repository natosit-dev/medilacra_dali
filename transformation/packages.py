"""Portable immutable execution JSON and checksum-verified research archive."""
import io
import zipfile
import hashlib
from pathlib import Path
from uuid import UUID
from .registry import canonical, digest, parse_json, write_immutable, read_json

MAX_PACKAGE=128*1024*1024

def check_record(record):
    if not isinstance(record,dict) or record.get("schema_version")!=1:
        raise ValueError("Unsupported execution record")
    eid=record.get("execution_id")
    if not isinstance(eid,str) or str(UUID(eid))!=eid:
        raise ValueError("Invalid execution ID")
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
            z.writestr(name,raw)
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
