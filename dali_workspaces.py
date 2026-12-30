"""D.7 local workspace and run manifests.

Metadata only: clinical data, stage outputs and their source IDs remain in existing
DuckDB tables and evidence stores. No clinical content is copied here.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
from uuid import uuid4


SCHEMA_VERSION = 1
STAGES = {"reality", "documentation", "attachment", "transformation", "hapi", "export"}


def _now():
    return datetime.now(timezone.utc).isoformat()


def _json(value):
    return json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _sha(data):
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _object(value, description):
    if not isinstance(value, dict):
        raise ValueError(f"{description} must be a JSON object")
    # Refuse non-JSON settings, rather than silently stringify an effective value.
    return json.loads(_json(value))


def _write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_text(_json(data), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def workspace_root(root=None):
    return Path(root or os.environ.get("MEDILACRA_WORKSPACES_HOME")
                or Path.home() / "dali-workspaces").expanduser().resolve()


def _workspace(workspace):
    directory = Path(workspace["directory"] if isinstance(workspace, dict) else workspace).expanduser().resolve()
    data = _read(directory / "workspace.json")
    if data.get("schema_version") != SCHEMA_VERSION or not data.get("workspace_id"):
        raise ValueError(f"Unsupported workspace metadata: {directory}")
    return {**data, "directory": str(directory)}


def list_workspaces(root=None):
    home = workspace_root(root)
    if not home.is_dir():
        return []
    return sorted(
        (_workspace(folder) for folder in home.iterdir()
         if folder.is_dir() and (folder / "workspace.json").is_file()),
        key=lambda w: (w["name"].casefold(), w["workspace_id"]),
    )


def create_workspace(name, *, root=None, existing_db=None, evidence_roots=None):
    name = name.strip()
    if not name or len(name) > 120:
        raise ValueError("Workspace name must contain 1–120 characters")
    if existing_db is not None:
        candidate = Path(existing_db).expanduser().resolve()
        if not candidate.is_file() or candidate.suffix.lower() != ".duckdb":
            raise ValueError("Existing workspace database must be an existing DuckDB file")
    home = workspace_root(root)
    home.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "workspace"
    directory = home / f"{slug}-{uuid4().hex[:12]}"
    directory.mkdir()
    for child in ("config", "artifacts", "runs"):
        (directory / child).mkdir()
    if existing_db is None:
        db = directory / "dali.duckdb"
    else:
        db = Path(existing_db).expanduser().resolve()
        if not db.is_file() or db.suffix.lower() != ".duckdb":
            raise ValueError("Existing workspace database must be an existing DuckDB file")
    roots = ([str(db.with_suffix(".transformation"))] if existing_db
             else [str(directory / "artifacts" / "transformation")])
    if evidence_roots is not None:
        if not isinstance(evidence_roots, (list, tuple)):
            raise ValueError("Evidence roots must be a list")
        roots = [str(Path(p).expanduser().resolve()) for p in evidence_roots]
    data = {"schema_version": SCHEMA_VERSION, "workspace_id": str(uuid4()),
            "name": name, "created_at": _now(), "db_path": str(db),
            "evidence_roots": list(dict.fromkeys(roots)),
            "legacy": existing_db is not None}
    _write(directory / "workspace.json", data)
    return _workspace(directory)


def _run_dir(workspace, run_id):
    # A run ID is a UUID, never an arbitrary filesystem path.
    try:
        from uuid import UUID
        if str(UUID(str(run_id))) != str(run_id):
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("Invalid run ID") from exc
    return Path(_workspace(workspace)["directory"]) / "runs" / run_id


def list_runs(workspace):
    directory = Path(_workspace(workspace)["directory"]) / "runs"
    if not directory.exists():
        return []
    return sorted((load_run(workspace, p.name) for p in directory.iterdir()
                   if p.is_dir() and (p / "manifest.json").is_file()),
                  key=lambda run: (run["created_at"], run["run_id"]), reverse=True)


def load_run(workspace, run_id):
    ws = _workspace(workspace)
    folder = _run_dir(ws, run_id)
    manifest = _read(folder / "manifest.json")
    if manifest.get("workspace_id") != ws["workspace_id"] or manifest.get("run_id") != run_id:
        raise ValueError("Run/workspace identity mismatch")
    snapshot = (folder / "config.json").read_text(encoding="utf-8")
    config = json.loads(snapshot)
    if _sha(_json(config)) != manifest["configuration_sha256"]:
        raise ValueError("Run configuration checksum mismatch")
    for stage, sha in manifest.get("stage_configuration_sha256", {}).items():
        path = folder / "stage-config" / f"{stage}.json"
        if _sha(_json(_read(path))) != sha:
            raise ValueError(f"Stage configuration checksum mismatch: {stage}")
    return {**manifest, "configuration": config}


def create_run(workspace, name, *, configuration=None, sources=None, parent_run_id=None):
    ws = _workspace(workspace)
    name = name.strip()
    if not name or len(name) > 120:
        raise ValueError("Run name must contain 1–120 characters")
    config = _object(configuration if configuration is not None else {}, "Configuration")
    sources = _object(sources if sources is not None else {}, "Source references")
    if parent_run_id is not None:
        load_run(ws, parent_run_id)
    run_id = str(uuid4())
    folder = _run_dir(ws, run_id)
    folder.mkdir(parents=True)
    _write(folder / "config.json", config)
    manifest = {"schema_version": SCHEMA_VERSION, "workspace_id": ws["workspace_id"],
                "run_id": run_id, "name": name, "created_at": _now(),
                "parent_run_id": parent_run_id, "configuration_sha256": _sha(_json(config)),
                "sources": sources, "stage_configuration_sha256": {}, "attempts": []}
    _write(folder / "manifest.json", manifest)
    return load_run(ws, run_id)


def update_draft(workspace, run_id, configuration):
    run = load_run(workspace, run_id)
    if run["attempts"]:
        raise ValueError("Executed run configuration is frozen; fork the run")
    config = _object(configuration, "Configuration")
    folder = _run_dir(workspace, run_id)
    _write(folder / "config.json", config)
    run.pop("configuration")
    run["configuration_sha256"] = _sha(_json(config))
    _write(folder / "manifest.json", run)
    return load_run(workspace, run_id)


def resolved_ids(run):
    ids = dict(run["sources"])
    for attempt in run["attempts"]:
        if attempt["status"] == "succeeded":
            ids.update(attempt["outputs"])
    return ids


def fork_run(workspace, run_id, name, *, configuration=None, reuse=None):
    previous = load_run(workspace, run_id)
    refs = resolved_ids(previous)
    keys = ("reality_run_id", "documentation_run_id") if reuse is None else tuple(reuse)
    return create_run(workspace, name,
                      configuration=previous["configuration"] if configuration is None else configuration,
                      sources={key: refs[key] for key in keys if key in refs},
                      parent_run_id=run_id)


def check_stage_configuration(workspace, run_id, stage, configuration=None):
    """Reject changed settings before a saved stage is rerun."""
    if stage not in STAGES:
        raise ValueError("Unknown stage")
    run = load_run(workspace, run_id)
    old = run["stage_configuration_sha256"].get(stage)
    if old is None:
        _object(configuration if configuration is not None else {}, "Effective stage configuration")
        return
    if configuration is None:
        return
    proposed = _object(configuration, "Effective stage configuration")
    if _sha(_json(proposed)) != old:
        raise ValueError("Effective stage configuration changed; fork the run")


def record_attempt(workspace, run_id, stage, status, *,
                   configuration=None, inputs=None, outputs=None, artifacts=None, error=None):
    """Append an attempt referencing authoritative IDs; never write clinical payloads.

    The first attempt freezes its effective stage configuration. A different
    configuration must be recorded in a fork, not on the prior run's history.
    """
    if stage not in STAGES or status not in {"succeeded", "failed", "blocked"}:
        raise ValueError("Unknown stage or attempt status")
    run = load_run(workspace, run_id)
    folder = _run_dir(workspace, run_id)
    config_path = folder / "stage-config" / f"{stage}.json"
    if configuration is None and config_path.exists():
        config = _read(config_path)
    else:
        config = _object(configuration if configuration is not None else {}, "Effective stage configuration")
    digest = _sha(_json(config))
    old_digest = run["stage_configuration_sha256"].get(stage)
    if old_digest is not None and digest != old_digest:
        raise ValueError("Effective stage configuration changed; fork the run")
    inputs = _object(inputs if inputs is not None else {}, "Input IDs")
    outputs = _object(outputs if outputs is not None else {}, "Output IDs")
    files = []
    for item in artifacts or []:
        ref = _object(item, "Artifact reference")
        if "path" in ref:
            path = Path(ref["path"]).expanduser().resolve()
            if not path.is_file():
                raise ValueError(f"Missing saved artifact: {path}")
            actual = hashlib.sha256(path.read_bytes()).hexdigest()
            if ref.get("sha256") not in (None, actual):
                raise ValueError(f"Artifact checksum mismatch: {path}")
            ref.update(path=str(path), sha256=actual)
        files.append(ref)
    if status == "succeeded" and error:
        raise ValueError("A successful attempt cannot have an error")
    if old_digest is None:
        _write(config_path, config)
        run["stage_configuration_sha256"][stage] = digest
    attempt = {"attempt_id": str(uuid4()), "recorded_at": _now(), "stage": stage,
               "status": status, "configuration_sha256": digest,
               "inputs": inputs, "outputs": outputs, "artifacts": files,
               "error": str(error) if error else None}
    run["attempts"].append(attempt)
    run.pop("configuration")
    _write(folder / "manifest.json", run)
    return attempt


def stage_configurations(workspace, run_id):
    """Return verified effective configuration snapshots for this run's stages."""
    run = load_run(workspace, run_id)
    folder = _run_dir(workspace, run_id)
    return {stage: _read(folder / "stage-config" / f"{stage}.json")
            for stage in run["stage_configuration_sha256"]}


def experiment_manifest(workspace, run, settings):
    """Consolidate a verified named run and its own settings, independent of UI state."""
    if workspace["workspace_id"] != run["workspace_id"]:
        raise ValueError("Run/workspace identity mismatch")
    if {stage: _sha(_json(value)) for stage, value in settings.items()} != run["stage_configuration_sha256"]:
        raise ValueError("Stage settings do not match the selected run")
    return _json({
        **run,
        "workspace_name": workspace["name"],
        "effective_references": resolved_ids(run),
        "stage_configurations": settings,
    })
