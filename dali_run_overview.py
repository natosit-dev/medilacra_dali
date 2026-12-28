"""Read-only run summaries and stage navigation. Never load clinical payloads."""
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


def show_overview(run, settings, db, *, stage=None):
    import streamlit as st

    rows, declared, attempted, mismatch = summarize_run(run, settings, db)
    if mismatch:
        st.warning(f"Case names differ. Run configuration: {declared}. "
                   f"Attachment settings: {attempted}. Check the saved result before using it as a control.")
    if stage:
        show_stage_table(stage, rows)
    with st.expander("Run summary", expanded=not stage):
        if declared or attempted:
            st.text(f"Run case: {declared or 'Unspecified'}   |   "
                    f"Attachment settings: {attempted or 'None recorded'}")
        st.table(rows)
        st.caption("Inherited means the run reused a saved source. Results come from the run history. "
                   "Dataset contents and clinical changes have not been verified here.")
    if stage:
        show_stage_guide(stage, run, settings)


GUIDES = {
    "reality": ("What happened to the synthetic patients?",
                "Generate patients, encounters and outcomes. Later changes to the records leave these events intact."),
    "documentation": ("What did the healthcare system record?",
                      "Create a clinical chart from the synthetic events. Compare the chart with reality to see what was recorded or omitted."),
    "attachment": ("What information is available in the experimental record?",
                   "Apply an experiment to a copy of the documentation. Compare the result with the original chart to see what changed."),
    "transformation": ("What survived representation in FHIR?",
                       "Build a patient transaction from the attached dataset. Check the selected attachment before building. The original chart and reality are for review only."),
    "hapi": ("What survived exchange?",
             "Choose a saved transaction and review its eligibility. After submission, compare the resources retrieved from the local HAPI server with what you sent."),
}

REVIEW = {
    "reality": ("Explore population", "Reality", "Explore", "Inspect data"),
    "documentation": ("Review clinical charts", "Clinical Workflow", "Chart Review", "Inspect data"),
    "attachment": ("Compare records", "Experiments", "Compare", "Research evidence"),
}


def show_stage_table(current, rows):
    import streamlit as st
    from dali_navigation import DESTINATIONS, STAGE_VIEWS, request_view

    st.subheader("Your experiment")
    st.caption("Select a stage to open its tools. Opening a stage does not run it.")
    labels = {key: label for key, label, _ in STAGE_ROWS}
    results = {row["Stage"]: row for row in rows}
    with st.container(border=True):
        for col, title in zip(st.columns([5, 4, 3]), ("Stage", "Saved result", "Latest attempt")):
            col.markdown(f"**{title}**")
        for number, (key, view) in enumerate(STAGE_VIEWS.items(), 1):
            label = labels[key]
            row = results[label]
            action, saved, latest = st.columns([5, 4, 3], vertical_alignment="center")
            target = DESTINATIONS["Generate dataset"][view]
            action.button(f"{number}. {label}", key="d7_stage_" + key,
                          type="primary" if key == current else "secondary",
                          width="stretch", on_click=request_view, args=(*target, "Generate dataset"))
            saved.write(row["Saved result"].replace("No saved reference", "No saved result"))
            latest.write(row["Latest attempt"])


def stage_guidance(stage, run=None, settings=None):
    """Describe saved lineage, without claiming an intended change was verified."""
    question, explanation = GUIDES[stage]
    description = None
    if run:
        output = next(field for key, _, field in STAGE_ROWS if key == stage)
        if resolved_ids(run).get(output):
            own = any(a["stage"] == stage and a["status"] == "succeeded"
                      and a["outputs"].get(output) for a in run["attempts"])
            if own:
                explanation = "This run already has a saved result for this stage. " + explanation
                if stage == "attachment":
                    config = (settings or {}).get("attachment", {}).get("attachment")
                    value = config.get("description") if isinstance(config, dict) else None
                    if isinstance(value, str) and value.strip():
                        description = value.strip()
            else:
                explanation = "This run reuses a saved result. " + explanation
    return question, explanation, description


def show_stage_guide(stage, run=None, settings=None):
    import streamlit as st
    from dali_navigation import request_view

    question, explanation, description = stage_guidance(stage, run, settings)
    st.markdown(f"**{question}**")
    if st.session_state.get("d7_virgil", True):
        st.info("**Virgil**  \n" + explanation)
        if description:
            st.text("Saved experiment instructions: " + description)
    if stage in REVIEW:
        label, *target = REVIEW[stage]
        st.button(label, key="d7_review_" + stage, on_click=request_view, args=tuple(target))
