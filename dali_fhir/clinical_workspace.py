"""Thin D.3 interface for attached clinical assertions."""
import json
import streamlit as st
from experiment_registry import experiment_registry,experiment_label
from transformation.registry import digest,Registry
from .context import from_db
from .clinical_projection import project_clinical
from .clinical_execution import transform_clinical,artifacts

def clinical_page(db,root,base):
    st.subheader("Clinical mappings · D.3")
    st.caption("Clinical assertions only. Workflow defaults are explicit; validation errors remain visible. Not a transaction Bundle.")
    rows={r["run_id"]:r for r in experiment_registry(db)}
    if not rows:
        st.info("Generate or restore an attached clinical dataset first.");return
    selected=st.selectbox("Attached clinical dataset",list(rows),format_func=lambda x:experiment_label(rows[x]),key="clinical_mapping_attachment")
    variant=st.radio("Executable policy variant",["workflow","strict"],horizontal=True,key="clinical_mapping_variant")
    try:
        context=from_db(db,selected)
        projection=project_clinical(context,variant)
    except Exception as exc:
        st.error(str(exc));return
    st.metric("Clinical resources planned",len(projection["sources"]))
    with st.expander("Clinical mapping policy"):
        st.json(projection["policy"])
    with st.expander("Logical clinical source and residual fields"):
        st.json(projection["sources"])
    if st.button("Register clinical mapping artifacts"):
        registry=Registry(root)
        for item in projection["sources"]:
            mapping,deps=artifacts(item["table"],variant)
            for a in [*deps,mapping]:registry.add(a)
        st.success("Artifacts registered.")
    st.download_button("Download clinical projection JSON",json.dumps(projection,indent=2),file_name=selected+".clinical-projection.json",mime="application/json")
    if st.button("Transform clinical assertions",type="primary"):
        try:
            result=transform_clinical(root,context,variant,base)
            st.session_state["clinical_mapping_result"]=(str(root),digest(projection),result)
        except Exception as exc:st.error(str(exc))
    saved=st.session_state.get("clinical_mapping_result")
    if saved and saved[:2]==(str(root),digest(projection)):
        result=saved[2]
        if result["passed"]:st.success("Clinical mapping checks passed (separate from validation).")
        else:st.error("Clinical mapping or verification failed.")
        st.json(result["validation_counts"])
        st.json(result)
        st.download_button("Download clinical result JSON",json.dumps(result,indent=2),file_name=result["clinical_run_id"]+".clinical-result.json",mime="application/json")
        st.caption("Raw evidence is in Executions. Context and clinical outputs are assembled in D.4.")
