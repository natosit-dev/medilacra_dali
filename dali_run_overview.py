"""Read-only D.7.2a presentation of a named run. Never load clinical payloads."""
from pathlib import Path

from dali_workspaces import resolved_ids, stage_configurations


STAGE_ROWS = (
    ("reality", "Synthetic reality", "reality_run_id"),
    ("documentation", "Clinical documentation", "documentation_run_id"),
    ("attachment", "Experimental attachment", "attachment_run_id"),
    ("transformation", "FHIR transformation", "transaction_run_id"),
    ("hapi", "HAPI submission", "hapi_run_id"),
    ("export", "Dataset export", "export_run_id"),
)


def _case(config):
    if isinstance(config, dict):
        value = config.get("case_id") or config.get("case")
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def run_label(workspace, run):
    """Only label an attachment case when this run produced an attachment."""
    run_id = run["run_id"]
    parts = [run["name"]]
    if any(a["stage"] == "attachment" and a["status"] == "succeeded"
           and a["outputs"].get("attachment_run_id") for a in run["attempts"]):
        settings = stage_configurations(workspace, run_id)
        case = _case(settings.get("attachment", {}).get("attachment"))
        if case:
            parts.append(case)
    return " · ".join([*parts, run_id[:8]])


def _missing_file(path):
    try:
        return not Path(path).is_file()
    except (OSError, ValueError, TypeError):
        return True


def summarize_run(run, settings, db):
    """Use load_run and stage_configurations results, independent of inspection."""
    refs = resolved_ids(run)
    rows = []
    for stage, label, key in STAGE_ROWS:
        attempts = [a for a in run["attempts"] if a["stage"] == stage]
        latest = attempts[-1]["status"].capitalize() if attempts else "No attempt"
        # A failed retry never supersedes an earlier successful output.
        saved = next((a for a in reversed(attempts)
                      if a["status"] == "succeeded" and a["outputs"].get(key)), None)
        ref = refs.get(key)
        result = "No saved reference"
        if ref:
            source = "Completed" if saved else "Inherited"
            result = f"{source} · {str(ref)[:8]}"
            if stage in ("reality", "documentation", "attachment") and _missing_file(db):
                result += " · Database unavailable"
        success = next((a for a in reversed(attempts) if a["status"] == "succeeded"), None)
        evidence = saved or success
        if evidence:
            paths = [a["path"] for a in evidence["artifacts"] if "path" in a]
            if paths and not ref:
                result = f"{len(paths)} file(s) recorded"
            if any(_missing_file(p) for p in paths):
                result += " · Evidence file unavailable"
        rows.append({"Stage": label, "Saved result": result, "Latest attempt": latest})
    declared = _case(run["configuration"])
    attachment = settings.get("attachment", {}).get("attachment")
    attempted = _case(attachment)
    mismatch = bool(declared and attempted and declared != attempted)
    return rows, declared, attempted, mismatch


def show_overview(run, settings, db):
    import streamlit as st

    rows, declared, attempted, mismatch = summarize_run(run, settings, db)
    if mismatch:
        st.warning(f"Case names differ. Run configuration: {declared}. "
                   f"Attachment settings: {attempted}. Check the saved result before using it as a control.")
    with st.expander("Run summary", expanded=True):
        if declared or attempted:
            st.text(f"Run case: {declared or 'Unspecified'}   |   "
                    f"Attachment settings: {attempted or 'None recorded'}")
        st.table(rows)
        st.caption("Inherited means the run reused a saved source. Results come from the run history. "
                   "Dataset contents and clinical changes have not been verified here.")
