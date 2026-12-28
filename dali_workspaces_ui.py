"""Thin D.7.1 Streamlit sidebar and opt-in stage bookkeeping."""
import json
from pathlib import Path

import streamlit as st

from dali_run_overview import run_label, show_overview, show_stage_guide
from dali_workspaces import (
    create_run, create_workspace, experiment_manifest, fork_run, list_runs, list_workspaces,
    load_run, record_attempt,
)


def sidebar_workspace(default_db, *, advanced):
    """Named selection; keep pre-D.7 DBs usable without moving them."""
    all_workspaces = list_workspaces()
    by_id = {row["workspace_id"]: row for row in all_workspaces}
    with advanced.expander("Create or register a workspace"):
        name = st.text_input("Workspace name", key="dali_new_workspace_name")
        if st.button("Create workspace", key="dali_create_workspace"):
            try:
                created = create_workspace(name)
                st.session_state["dali_workspace_choice"] = created["workspace_id"]
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        legacy_path = st.text_input("Existing DuckDB file to register", value=default_db,
                                    key="dali_register_path")
        if st.button("Register existing database", key="dali_register_workspace"):
            try:
                created = create_workspace(name, existing_db=legacy_path)
                st.session_state["dali_workspace_choice"] = created["workspace_id"]
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    options = list(by_id) + ["legacy"]
    if st.session_state.get("dali_workspace_choice") not in options:
        st.session_state["dali_workspace_choice"] = options[0] if by_id else "legacy"
    chosen = st.selectbox(
        "Workspace", options, key="dali_workspace_choice",
        format_func=lambda key: by_id[key]["name"] + " · " + key[:8] if key in by_id else "Legacy / unregistered database",
    )
    if chosen == "legacy":
        if st.session_state.get("dali_active_run"):
            st.session_state.pop("experiment_preview", None)
        st.session_state.pop("dali_active_workspace", None)
        st.session_state.pop("dali_active_run", None)
        st.session_state.pop("dali_last_restored_run", None)
        st.caption("Database: " + Path(default_db).name)
        advanced.expander("Database details").text(str(Path(default_db).expanduser().resolve()))
        st.caption("Legacy mode: register this database below to create named runs without moving data.")
        return default_db
    workspace = by_id[chosen]
    db = workspace["db_path"]
    st.session_state["dali_active_workspace"] = workspace["directory"]
    rows = list_runs(workspace)
    by_run = {row["run_id"]: row for row in rows}
    run_options = ["none"] + list(by_run)
    requested = st.session_state.pop("dali_requested_run", None)
    if requested in by_run:
        st.session_state["dali_run_choice"] = requested
    if st.session_state.get("dali_run_choice") not in run_options:
        st.session_state["dali_run_choice"] = "none"
    labels = {key: run_label(workspace, run) for key, run in by_run.items()}
    labels["none"] = "No run selected"
    run_id = st.selectbox("Run", run_options, key="dali_run_choice", format_func=labels.get)
    st.caption("Database: " + Path(db).name)
    selected_run = None if run_id == "none" else run_id
    if selected_run != st.session_state.get("dali_active_run"):
        st.session_state.pop("experiment_preview", None)
    st.session_state["dali_active_run"] = selected_run
    if run_id == "none":
        st.session_state.pop("dali_last_restored_run", None)
    with advanced.expander("Create or fork a run"):
        run_name = st.text_input("Run name", value="Research run", key="dali_new_run_name")
        raw = st.text_area("Draft configuration JSON", "{}", key="dali_new_run_config")
        try:
            config = json.loads(raw)
        except json.JSONDecodeError:
            config = None
        if st.button("Create run", key="dali_create_run"):
            try:
                if not isinstance(config, dict):
                    raise ValueError("Draft configuration must be a valid JSON object")
                # Reuse the operator's currently selected saved source IDs.
                sources = {}
                for key, state_name in (
                    ("reality_run_id", "active_realities"),
                    ("documentation_run_id", "active_clinical_runs"),
                ):
                    selected_source = st.session_state.get(state_name, {}).get(db)
                    if selected_source:
                        sources[key] = selected_source
                created = create_run(workspace, run_name, configuration=config,
                                     sources=sources)
                st.session_state["dali_requested_run"] = created["run_id"]
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
        if run_id != "none" and st.button("Fork selected run", key="dali_fork_run"):
            try:
                # Fork the saved effective configuration, not the unsaved JSON editor.
                created = fork_run(workspace, run_id, run_name)
                st.session_state["dali_requested_run"] = created["run_id"]
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))
    if run_id != "none":
        run = by_run[run_id]
        # Restore the saved dataset selections on initial selection/restart,
        # without forcing them again on every Streamlit rerun.
        restored_key = (db, run_id)
        if st.session_state.get("dali_last_restored_run") != restored_key:
            refs = _references(run)
            for key, state_name in (
                ("reality_run_id", "active_realities"),
                ("documentation_run_id", "active_clinical_runs"),
                ("attachment_run_id", "active_experiment_runs"),
            ):
                if refs.get(key):
                    st.session_state.setdefault(state_name, {})[db] = refs[key]
            st.session_state["dali_last_restored_run"] = restored_key
    with advanced.expander("Workspace and run details"):
        st.text(f"Database: {db}")
        st.text(f"Workspace ID: {chosen}")
        st.caption("Created: " + workspace["created_at"])
        st.caption(f"Evidence roots: {len(workspace['evidence_roots'])} registered")
        if workspace["legacy"]:
            st.caption("Registered legacy database · original location unchanged")
        if run_id != "none":
            st.text(f"Run ID: {run_id}")
            st.caption("Run created: " + run["created_at"])
    return db


def _references(run):
    from dali_workspaces import resolved_ids
    return resolved_ids(run)


def active_run(db):
    directory = st.session_state.get("dali_active_workspace")
    run_id = st.session_state.get("dali_active_run")
    if not directory or not run_id:
        return None
    from dali_workspaces import _workspace
    workspace = _workspace(directory)
    if Path(workspace["db_path"]).resolve() != Path(db).resolve():
        return None
    return workspace, run_id


def preferred_output(db, key):
    selected = active_run(db)
    if selected:
        from dali_workspaces import resolved_ids
        return resolved_ids(load_run(*selected)).get(key)
    return None


def run_widget_suffix(db):
    selected = active_run(db)
    return ":" + selected[1] if selected else ""


def execution_conflict(db, stage, configuration=None, inputs=None):
    """Check run's frozen stage settings BEFORE executing a side-effecting stage."""
    selected = active_run(db)
    if not selected:
        return None
    from dali_workspaces import check_stage_configuration, load_run, resolved_ids
    try:
        known = resolved_ids(load_run(*selected))
        for key, value in (inputs or {}).items():
            if key in known and known[key] != value:
                raise ValueError(f"{key} differs from the selected run; fork or select its saved input")
        check_stage_configuration(*selected, stage, configuration)
        return None
    except ValueError as exc:
        return str(exc)


def can_execute(db, stage, configuration=None, inputs=None):
    conflict = execution_conflict(db, stage, configuration, inputs)
    if conflict:
        st.error(f"Run not executed: {conflict}")
        return False
    return True


def note_attempt(db, stage, status="succeeded", *, configuration=None,
                 inputs=None, outputs=None, artifacts=None, error=None):
    """No second persistence; record only already-saved stage IDs and pointers."""
    selected = active_run(db)
    if not selected:
        return
    try:
        record_attempt(*selected, stage, status, configuration=configuration,
                       inputs=inputs, outputs=outputs, artifacts=artifacts, error=error)
    except (ValueError, OSError) as exc:
        st.error(f"Stage completed but run manifest was not updated: {exc}")


def show_run_context(db, *, stage=None, show_evidence=False):
    """Explicitly distinguish immutable run references from mutable inspection."""
    selected = active_run(db)
    if not selected:
        st.caption("No named run selected · dataset browsing is independent of run history.")
        if stage:
            show_stage_guide(stage)
        return
    workspace, run_id = selected
    run = load_run(workspace, run_id)
    from dali_workspaces import stage_configurations
    refs = _references(run)
    count = len(run["attempts"])
    st.caption(f"Saved run: {workspace['name']} / {run['name']} · {run_id[:8]} · {count} attempt{'s' if count != 1 else ''}")
    fields = (
        ("reality_run_id", "active_realities", "Reality"),
        ("documentation_run_id", "active_clinical_runs", "Documentation"),
        ("attachment_run_id", "active_experiment_runs", "Attachment"),
    )
    differences = []
    for field, state_name, label in fields:
        saved = refs.get(field)
        current = st.session_state.get(state_name, {}).get(db)
        if current != saved:
            if current or saved:
                differences.append(f"{label}: saved {saved or 'not bound'}, inspecting {current or 'none'}")
    if differences:
        st.warning("Inspection differs from selected run. This does not change saved lineage. "
                   + " · ".join(differences))
    settings = stage_configurations(workspace, run_id)
    show_overview(run, settings, db, stage=stage)
    if stage or show_evidence:
        st.download_button(
            "Download full manifest (JSON)", experiment_manifest(workspace, run, settings),
            file_name=f"dali-run-{run_id}.json", mime="application/json",
            key="d7_manifest_" + run_id, on_click="ignore",
        )
        st.caption("Saved run, sources, settings and attempt history. May include local file paths. "
                   "For datasets, open Research evidence → Saved experiments → Prepare experiment packages.")
    if stage:
        show_stage_guide(stage, run, settings)
    if show_evidence:
        with st.expander("Run history and saved references"):
            st.json({"parent_run_id": run["parent_run_id"], "inherited_sources": run["sources"],
                     "effective_references": refs,
                     "run_configuration": run["configuration"],
                     "stage_configuration_sha256": run["stage_configuration_sha256"],
                     "attempts": run["attempts"]})
        with st.expander("Executed stage settings"):
            st.caption("Saved settings for this run's own attempts; inherited datasets are identified above.")
            st.json(settings)
