"""Only executable policies are accepted. Defaults live in actual StructureMap JSON."""
from .registry import digest, identify

def map_defaults(mapping):
    rows = []
    def walk(rules, prefix):
        for i, rule in enumerate(rules):
            path = prefix + "/rule/" + str(i)
            for j, source in enumerate(rule.get("source", [])):
                for key, value in source.items():
                    if key.startswith("defaultValue"):
                        rows.append({"path": path + "/source/" + str(j) + "/" + key,
                                     "element": source.get("element"), "value": value})
            walk(rule.get("rule", []), path)
    for i, group in enumerate(mapping.get("group", [])):
        walk(group.get("rule", []), "/group/" + str(i))
    return rows

def validate_config(config, mapping):
    required = {"schema_version","configuration_id","version","target_fhir_version",
                "mapping_sha256","defaults","preservation_paths"}
    if not isinstance(config, dict) or set(config) != required or config["schema_version"] != 1:
        raise ValueError("Unsupported configuration shape")
    if any(not isinstance(config[k], str) or not config[k].strip() for k in ("configuration_id","version")):
        raise ValueError("Configuration identity required")
    if config["target_fhir_version"] != "4.0.1" or config["mapping_sha256"] != identify(mapping)["sha256"]:
        raise ValueError("Configuration must identify the exact R4 map")
    if config["defaults"] != map_defaults(mapping):
        raise ValueError("Configured defaults disagree with executable map; select or register an explicit map variant")
    paths = config["preservation_paths"]
    if not isinstance(paths, list) or any(not isinstance(p, str) or not p or "." in p or "/" in p for p in paths) or len(set(paths)) != len(paths):
        raise ValueError("D.1 supports unique top-level preservation fields only")
    return digest(config)

def make_config(mapping, configuration_id=None, version="1", preservation_paths=()):
    return {"schema_version":1,"configuration_id":configuration_id or "local-"+identify(mapping)["sha256"][:12],"version":version,
            "target_fhir_version":"4.0.1","mapping_sha256":identify(mapping)["sha256"],
            "defaults":map_defaults(mapping),"preservation_paths":list(preservation_paths)}

class ConfigStore:
    """Immutable versioned executable configurations."""
    def __init__(self,root):
        from pathlib import Path
        self.root=Path(root)/"configurations"
    def list(self):
        from .registry import read_json
        rows=[]
        for p in sorted(self.root.glob("*.json")):
            row=read_json(p)
            if digest(row)!=p.stem:
                raise ValueError("Configuration digest mismatch")
            rows.append(row)
        return rows
    def save(self,config,mapping):
        from .registry import canonical,write_immutable
        sha=validate_config(config,mapping)
        for row in self.list():
            if (row["configuration_id"],row["version"])==(config["configuration_id"],config["version"]) and row!=config:
                raise ValueError("Configuration version already exists; increment version")
        write_immutable(self.root/(sha+".json"),canonical(config))
        return sha
