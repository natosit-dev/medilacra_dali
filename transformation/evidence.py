"""Observed data correspondence is not a mapping-engine execution trace."""
from copy import deepcopy
from .registry import canonical

def state(row, key):
    if key not in row:
        return {"path":key,"state":"absent"}
    value = row[key]
    label = "null" if value is None else "empty" if value in ([], {}, "") else "present"
    return {"path":key,"state":label,"value_json":canonical(value).decode("utf-8")}

def project(source, config):
    if not isinstance(source, dict):
        raise ValueError("Source must be a JSON object")
    projection = deepcopy(source)
    paths = config["preservation_paths"]
    operations = []
    if paths:
        if "preservation" in source:
            raise ValueError("Source already contains reserved preservation adapter field")
        projection["preservation"] = [state(source, key) for key in paths]
        operations += [{"evidence_type":"adapter_operation","operation":"capture_source_state",
                        "source":entry,"target_path":"/preservation/"+str(i)}
                       for i, entry in enumerate(projection["preservation"])]
    return projection, operations

def pointer(value, path):
    if path == "":
        return {"state":"present","value":value}
    if not isinstance(path,str) or not path.startswith("/"):
        raise ValueError("Expected JSON pointer")
    current = value
    for token in path[1:].split("/"):
        token = token.replace("~1","/").replace("~0","~")
        if isinstance(current,dict) and token in current:
            current = current[token]
        elif isinstance(current,list) and token.isdigit() and str(int(token)) == token and int(token) < len(current):
            current = current[int(token)]
        else:
            return {"state":"absent"}
    return {"state":"present","value":current}

def correspondence(source, target, pairs):
    """Caller-declared correspondence only. No claim of complete field coverage."""
    return [{"evidence_type":"observed_correspondence","operation":"compare",
             "source_path":pair["source"],"target_path":pair["target"],
             "source":pointer(source,pair["source"]),"target":pointer(target,pair["target"]),
             "outcome":"equal" if pointer(source,pair["source"]) == pointer(target,pair["target"]) else "different"}
            for pair in pairs]
