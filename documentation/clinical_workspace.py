"""Clinical Workflow category: generation, chart review and dataset management."""
import json
import re
import streamlit as st
import pandas as pd

from dataset_registry import dataset_registry, dataset_name
from reality_workbench import choose_dataset, active_reality, activate
from clinical_registry import clinical_registry, clinical_name, clinical_label, save_clinical_name
from clinical_context import active_clinical, activate_clinical
from storage_dali import export_snapshot
from dali_workspaces_ui import can_execute, note_attempt
from storage_documentation import export_documentation, persist_documentation
from . import generators
from .chart import LABELS, identity_context
from .chart_ui import chart_review


def choose_clinical(db, reality, purpose):
    rows = clinical_registry(db, reality)
    selected = active_clinical(db, reality)
    if not rows:
        st.info("No clinical dataset for this reality. Generate or import one first.")
        return None
    labels = {r["run_id"]: clinical_label(r) for r in rows}
    key = f"clinical_select:{db}:{reality}:{purpose}"
    if st.session_state.get(key) != selected:
        st.session_state[key] = selected
    return st.selectbox("Clinical dataset", list(labels), format_func=labels.get, key=key,
        on_change=lambda: activate_clinical(db, reality, st.session_state[key]))


def generate_page(db, reality, row):
    st.subheader("Generate clinical records")
    from .extended import profile_options
    raw = export_snapshot(reality, db)
    options = profile_options(raw)
    version = st.radio("Documentation generator", ["2", "3"],
                       index=1 if len(options) > 1 else 0, horizontal=True,
                       format_func=lambda v: f"v{v}", key=f"doc_version:{db}:{reality}")
    profile = st.selectbox("Assertion profile", options, key=f"doc_profile:{db}:{reality}") if version == "3" else None
    st.caption("Deterministic documentation, not a clinical workflow simulator. v3 profiles are explicit synthetic assertions; unconfigured adds no condition assertions.")
    name = st.text_input("Clinical dataset name", value=(dataset_name(row)[:109] + " · Clinical"),
                         max_chars=120, key=f"clinical_name:{db}:{reality}")
    with st.expander("What's being generated?"):
        st.caption(f"Generator module: {generators.__file__}")
        st.write("Recorded orders, administrations, unconfirmed allergy assertions, provider observations "
                 "or patient reports, bounded exposure outcomes and one note per encounter. "
                 "No automatic allergy removal. No mutation of reality.")
    if st.button("Generate and persist documentation", type="primary"):
        stage_config = {"generator_version": version, "assertion_profile": profile,
                        "reality_run_id": reality}
        if not can_execute(db, "documentation", stage_config, inputs={"reality_run_id": reality}):
            return
        baseline, evidence = generators.generate_documentation(raw, version=version, profile=profile)
        result = persist_documentation(baseline, evidence, db)
        note_attempt(db, "documentation", configuration=stage_config,
                     inputs={"reality_run_id": reality},
                     outputs={"documentation_run_id": result["run_id"]})
        st.success(f"Persisted documentation run {result['run_id']} · generator v{evidence['generator_version']} "
                   f"({'created' if result['imported'] else 'existing identical run'})")
        activate_clinical(db, reality, result["run_id"])
        if name.strip():
            try:
                save_clinical_name(db, result["run_id"], name)
            except Exception as exc:
                st.warning(f"Clinical records saved, but name could not be saved: {exc}. Retry in Datasets.")
        st.session_state["clinical_generation_receipt"] = (db, reality, result["run_id"], evidence["generator_version"])
        st.dataframe(pd.DataFrame([{"Record type": LABELS[t], "Count": len(baseline[t])}
                                   for t in LABELS if t in baseline]), hide_index=True)
    selected = active_clinical(db, reality)
    if selected:
        active = next(r for r in clinical_registry(db, reality) if r["run_id"] == selected)
        st.caption("Active clinical dataset: " + clinical_label(active))
    receipt = st.session_state.get("clinical_generation_receipt")
    if receipt and receipt[:2] == (db, reality):
        def open_generated():
            activate_clinical(db, reality, receipt[2])
            st.session_state["clinical_view"] = "Datasets"
        st.caption(f"Last generated: {receipt[2]} · generator v{receipt[3]}")
        st.button("Open generated dataset", on_click=open_generated)


def saved_page(db, reality):
    st.subheader("Saved clinical datasets")
    run = choose_clinical(db, reality, "saved") if reality else None
    if run:
        row = next(r for r in clinical_registry(db, reality) if r["run_id"] == run)
        baseline, evidence = export_documentation(run, db)
        with st.form(f"clinical_rename:{db}:{run}"):
            name = st.text_input("Clinical dataset name", row["display_name"] or "", max_chars=120,
                                 placeholder=clinical_name(row))
            if st.form_submit_button("Save name"):
                save_clinical_name(db, run, name)
                st.rerun()
        st.caption(f"{row['record_count']} records · generator {evidence['generator_version']}")
        if evidence["generator_version"] == "1":
            st.warning("Legacy note template: preserved as generated. For narrative-controlled experiments, generate a new v2 baseline from this reality.")
        with st.expander("Provenance"):
            st.json({k: v for k,v in evidence.items() if k != "links"})
        package_controls(db, reality, row, baseline, evidence)
    import_controls(db)


def clinical_page(db):
    st.header("Clinical Workflow")
    st.caption("Generate and review recorded clinical assertions from a synthetic reality.")
    view = st.radio("Clinical workspace", ["Generate", "Chart Review", "Datasets"],
                    horizontal=True, key="clinical_view")
    rows = dataset_registry(db)
    reality = choose_dataset(db, rows, "clinical") if rows else None
    if view == "Datasets":
        saved_page(db, reality)
    elif reality is None:
        st.info("Generate or import a reality first, or import a research package in Datasets.")
    elif view == "Generate":
        generate_page(db, reality, next(r for r in rows if r["run_id"] == reality))
    else:
        run = choose_clinical(db, reality, "chart")
        if run:
            baseline, _ = export_documentation(run, db)
            chart_review(baseline, "clinical_chart:"+db+":"+run,
                         identity_context(export_snapshot(reality, db)))


def sidebar_clinical(db):
    reality = active_reality(db, dataset_registry(db))
    run = active_clinical(db, reality)
    st.caption("Active clinical dataset")
    if run:
        row = next(r for r in clinical_registry(db, reality) if r["run_id"] == run)
        st.write(clinical_name(row))
        st.caption(f"Generator v{row['generator_version'] or 'unknown'} · {row['record_count']} records")
    else:
        st.write("None selected")

def package_controls(db, reality, row, baseline, evidence):
    from .packages import export_package
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", clinical_name(row)).strip("-.") or "clinical"
    st.markdown("**Export dataset**")
    st.caption("Research includes source reality and evaluation-only evidence. Clinical-only excludes both.")
    key = "package:"+db+":"+row["run_id"]+":"+clinical_name(row)
    if st.button("Prepare dataset packages", key=key):
        st.session_state["prepared_clinical_packages"] = (
            key, export_package(db, row["run_id"]), export_package(db, row["run_id"], clinical_only=True))
    prepared = st.session_state.get("prepared_clinical_packages")
    if prepared and prepared[0] == key:
        st.download_button("Download full research package", prepared[1],
                           file_name=name+"-research.zip", mime="application/zip", key=key+":research")
        st.download_button("Download clinical-only package", prepared[2],
                           file_name=name+"-clinical.zip", mime="application/zip", key=key+":clinical")


def import_controls(db):
    from .packages import import_package
    with st.expander("Import research package"):
        archive = st.file_uploader("DALI research ZIP", type=["zip"], key="clinical_package_import")
        if st.button("Import package", disabled=archive is None):
            result = import_package(db, archive.getvalue())
            activate(db, result["reality_run_id"])
            activate_clinical(db, result["reality_run_id"], result["documentation_run_id"])
            st.session_state["clinical_import_result"] = (db, result["documentation_run_id"])
            st.rerun()
    imported = st.session_state.get("clinical_import_result")
    if imported and imported[0] == db:
        st.success("Selected imported clinical dataset "+imported[1])
    with st.expander("Advanced: import existing documentation and evidence"):
        baseline = st.file_uploader("Documentation JSON", type=["json"], key="clinical_import_doc")
        evidence = st.file_uploader("Evidence JSON", type=["json"], key="clinical_import_ev")
        if st.button("Import documentation", disabled=baseline is None or evidence is None):
            ev = json.loads(evidence.getvalue())
            result = persist_documentation(json.loads(baseline.getvalue()), ev, db)
            activate(db, ev["reality_run_id"])
            activate_clinical(db, ev["reality_run_id"], result["run_id"])
            st.session_state["clinical_import_result"] = (db, result["run_id"])
            st.rerun()
