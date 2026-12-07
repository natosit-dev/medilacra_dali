"""Integrated D.4 client. Research-only source review never feeds the engine."""
import json
from pathlib import Path
import streamlit as st
from experiment_registry import experiment_registry,experiment_label
from transformation.registry import digest
from .context import from_db
from .clinical_projection import project_clinical
from .transaction import run_transaction,load_transaction
from .transaction_package import export_transaction
from dali_workspaces_ui import can_execute, note_attempt, preferred_output, run_widget_suffix

def review_layers(db,attachment_id):
    from storage_documentation import export_attachment,export_documentation
    from storage_dali import export_snapshot
    from documentation.generators import digest as source_digest
    attachment,mutation=export_attachment(attachment_id,db)
    baseline,doc=export_documentation(mutation["documentation_run_id"],db)
    reality=export_snapshot(doc["reality_run_id"],db)
    if source_digest(reality)!=doc["reality_sha256"]:raise ValueError("Reality lineage mismatch")
    return {"reality":reality,"documentation":baseline,"attachment":attachment}

def transaction_page(db,root,base):
    st.subheader("Patient transaction · D.4")
    st.caption("One patient per attachment. Local transformation and validation only; no server submission.")
    rows={r["run_id"]:r for r in experiment_registry(db)}
    if not rows:
        st.info("Generate or restore an attached clinical dataset first.");return
    selected=st.selectbox("Attached dataset",list(rows),format_func=lambda x:experiment_label(rows[x]),key="transaction_attachment")
    variant=st.radio("Executable policy variant",["workflow","strict"],horizontal=True,key="transaction_variant")
    try:
        context=from_db(db,selected)
        projection=project_clinical(context,variant)
    except Exception as exc:
        st.error(str(exc));return
    a,b,c=st.columns(3)
    a.metric("Context resources",len(context["sources"]))
    b.metric("Clinical resources",len(projection["sources"]))
    c.metric("Planned Bundle entries",len(context["sources"])+len(projection["sources"]))
    with st.expander("Review source layers (research only)"):
        st.caption("Reality and baseline are inspection-only and are never inputs to clinical transformation. Do not exchange these as FHIR.")
        if st.checkbox("Reveal synthetic reality and original documentation",key="transaction_review"):
            try:
                layers=review_layers(db,selected)
                tab=st.radio("Review layer",list(layers),horizontal=True,key="transaction_review_layer")
                st.json(layers[tab])
            except Exception as exc:st.error(str(exc))
        else:st.json([x["assertion"] for x in context["clinical_assertions"]])
    with st.expander("Permitted projection, identity and policy"):
        st.json({"context_sources":context["sources"],"clinical_sources":projection["sources"],"policy":projection["policy"],"context_policy":context["policy"]})
    if st.button("Build patient transaction",type="primary"):
        stage_config = {"attachment_run_id": selected, "policy": variant,
                        "matchbox_url": base}
        if not can_execute(db, "transformation", stage_config,
                           inputs={"attachment_run_id": selected}):
            return
        try:
            result=run_transaction(root,context,variant,base)
            st.session_state["transaction_latest"]=(str(root),digest(projection),base,result["transaction_run_id"])
            note_attempt(db, "transformation", configuration=stage_config,
                         inputs={"attachment_run_id": selected},
                         outputs={"transaction_run_id": result["transaction_run_id"]},
                         artifacts=[{"path": str(Path(root)/"transaction-runs"/result["transaction_run_id"]/"result.json")}])
        except Exception as exc:st.error(str(exc))
    latest=st.session_state.get("transaction_latest")
    # Persistent results remain available after refresh, scoped to selected input.
    saved={}
    for path in sorted((Path(root)/"transaction-runs").glob("*/result.json")):
        try:
            r=load_transaction(root,path.parent.name)
            if r["attachment_run_id"]==selected and r["projection_sha256"]==digest(projection):
                saved[r["transaction_run_id"]]=r
        except (ValueError,KeyError,OSError):continue
    if not saved:return
    ids=sorted(saved,key=lambda k:saved[k]["completed_at"],reverse=True)
    preferred=preferred_output(db,"transaction_run_id")
    chosen=st.selectbox("Saved transaction",ids,index=ids.index(preferred) if preferred in ids else 0,
                        format_func=lambda k:saved[k]["completed_at"]+" · "+k[:8],
                        key="transaction_saved:"+digest(projection)+run_widget_suffix(db))
    result=saved[chosen]
    if result["passed"]:st.success("Transaction assembly and reference closure passed.")
    else:st.error(result["assembly_error"] or "Transaction assembly failed.")
    if result["submission_candidate"]:
        st.success("No resource or Bundle validation errors reported. Receiving-system submission is separate; use Local HAPI receiver.")
    else:st.warning("Research only: validation errors, unavailable validation or incomplete assembly. Not a submission candidate.")
    st.json({"bundle_validation":result["validation"]["status"],"server_submission":result["server_submission"],"bundle_sha256":result["bundle_sha256"]})
    if result["bundle"] is not None:
        v=result["verification"]
        st.json(v["resource_counts"])
        st.metric("Resolved reference checks",sum(x["resolved"] for x in v["references"]))
        with st.expander("Reference graph and verification"):
            st.json(v)
        entries={e["request"]["url"]:e["resource"] for e in result["bundle"]["entry"]}
        selected_resource=st.selectbox("Inspect resource",list(entries),key="transaction_resource:"+chosen)
        st.json(entries[selected_resource])
        with st.expander("Complete transaction Bundle"):
            st.json(result["bundle"])
        st.download_button("Download FHIR transaction JSON",json.dumps(result["bundle"],indent=2,ensure_ascii=False),file_name=chosen+".fhir.json",mime="application/fhir+json",key="transaction_fhir:"+chosen)
        other=[k for k in ids if k!=chosen and saved[k]["bundle"] is not None]
        if other:
            compare=st.selectbox("Compare saved payload with",["None"]+other,key="transaction_compare:"+chosen)
            if compare!="None":
                st.json({"canonical_payload_equal":result["bundle_sha256"]==saved[compare]["bundle_sha256"],"bundle_sha256":saved[compare]["bundle_sha256"]})
    with st.expander("Bundle validator evidence"):
        st.json({"validation":result["validation"],"error":result["bundle_validation_error"],"http":result["bundle_http_operations"]})
    if st.checkbox("Prepare verified research archive",key="transaction_archive:"+chosen):
        try:
            raw=export_transaction(root,chosen)
            st.download_button("Download transaction research ZIP",raw,file_name=chosen+".research.zip",mime="application/zip",key="transaction_zip:"+chosen)
        except Exception as exc:st.error(str(exc))
