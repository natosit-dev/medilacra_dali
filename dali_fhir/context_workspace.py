"""Thin clinical context UI, independent of the D.1 seed workbench."""
import json
import streamlit as st
from experiment_registry import experiment_registry,experiment_label
from transformation.registry import Registry,parse_json
from .context import from_db,load_policy
from .context_execution import artifacts,transform_context

def context_page(db,root,base):
    st.subheader("Clinical context · D.2")
    st.caption("Attached assertions plus explicitly permitted patient/encounter context. Fixed synthetic organization and location. No clinical FHIR mappings until D.3.")
    rows={r["run_id"]:r for r in experiment_registry(db)}
    if not rows:
        st.info("Generate or restore an attached clinical dataset first.")
        return
    selected=st.selectbox("Attached dataset",list(rows),format_func=lambda x:experiment_label(rows[x]),key="context_attachment")
    policy_raw=st.text_area("Context policy JSON",json.dumps(load_policy(),indent=2),height=300,key="context_policy")
    try:
        projection=from_db(db,selected,parse_json(policy_raw))
    except Exception as exc:
        st.error(str(exc));return
    st.caption("Attachment "+selected+" · projection checksum available in the result manifest.")
    left,right=st.columns(2)
    left.metric("Context resources",len(projection["sources"]))
    right.metric("Attached assertions",len(projection["clinical_assertions"]))
    if projection["unresolved"]: st.error("Unresolved context: "+str(len(projection["unresolved"])))
    else: st.success("All documented context references resolved.")
    with st.expander("Fixed organizational context"):
        st.json(projection["fixed_context"])
    with st.expander("Logical source documents"):
        st.json(projection["sources"])
    with st.expander("Clinical identity allocation and references (research only)"):
        st.json(projection["clinical_assertions"])
    with st.expander("Permitted context, normalization and unresolved references"):
        st.json({k:projection[k] for k in ("permitted_context","actor_context","context_operations","unresolved")})
    st.download_button("Download context projection JSON",json.dumps(projection,indent=2),file_name=selected+".context.json",mime="application/json")
    if st.button("Register five context mapping artifacts"):
        registry=Registry(root)
        for kind in ("Patient","Practitioner","Encounter","Organization","Location"):
            mapping,deps=artifacts(kind)
            for item in [*deps,mapping]: registry.add(item)
        st.success("Context maps registered; inspect them in Artifacts.")
    if st.button("Transform context",type="primary"):
        try:
            result=transform_context(root,projection,base)
            st.session_state["context_result"]=(str(root),selected,projection["policy_sha256"],result)
        except Exception as exc:
            st.error(str(exc))
    saved=st.session_state.get("context_result")
    if saved and saved[:3]==(str(root),selected,projection["policy_sha256"]):
        result=saved[3]
        if result["passed"]: st.success("Context transformation and independent verification passed.")
        else: st.error("Context run has unresolved references or failed checks; inspect evidence.")
        st.json(result)
        st.download_button("Download context result JSON",json.dumps(result,indent=2),file_name=result["context_run_id"]+".result.json",mime="application/json")
        st.caption("Individual raw execution evidence is available under Executions. Context output is not a complete clinical transaction.")
