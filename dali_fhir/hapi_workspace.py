"""Thin explicit receiving-server client. No automatic writes on rerun."""
import json
from pathlib import Path
import streamlit as st
from transformation.registry import read_json
from .transaction import load_transaction
from .hapi import Hapi,DEFAULT_HAPI,submit_saved
from dali_workspaces_ui import can_execute, note_attempt, preferred_output, run_widget_suffix

def hapi_page(root, db=None):
    st.subheader("Local HAPI receiver · D.6")
    st.caption("Dedicated synthetic-data lab only. No remote endpoints or automatic submission.")
    base=st.text_input("HAPI R4 endpoint",DEFAULT_HAPI,key="hapi_base")
    if st.button("Check receiving endpoint"):
        try:st.json(Hapi(base,timeout=5).metadata())
        except Exception as exc:st.error(str(exc))
    saved={}
    for path in (Path(root)/"transaction-runs").glob("*/result.json"):
        try:
            r=load_transaction(root,path.parent.name);saved[r["transaction_run_id"]]=r
        except (ValueError,KeyError,OSError):continue
    if not saved:
        st.info("Build a patient transaction first.");return
    ids=sorted(saved,key=lambda k:saved[k]["completed_at"],reverse=True)
    preferred=preferred_output(db,"transaction_run_id") if db else None
    selected=st.selectbox("Saved transaction",ids,index=ids.index(preferred) if preferred in ids else 0,
                          format_func=lambda k:saved[k]["completed_at"]+" · "+saved[k]["variant"]+" · "+k[:8],
                          key="hapi_transaction"+(run_widget_suffix(db) if db else ""))
    tx=saved[selected]
    st.json({"submission_candidate":tx["submission_candidate"],"variant":tx["variant"],"bundle_sha256":tx["bundle_sha256"]})
    if not tx["submission_candidate"] or tx["variant"]!="workflow":
        st.warning("Research-only transaction. Submission disabled.")
    approved=st.checkbox("I am using a dedicated local synthetic-data HAPI server",key="hapi_approve:"+selected)
    if st.button("Submit exact saved transaction and retrieve resources",disabled=not approved or not tx["submission_candidate"] or tx["variant"]!="workflow",type="primary"):
        stage_config = {"transaction_run_id": selected, "endpoint": base}
        if db and not can_execute(db, "hapi", stage_config,
                                  inputs={"transaction_run_id": selected}):
            return
        try:
            r=submit_saved(root,selected,base)
            st.session_state["hapi_latest"]=(str(root),selected,r["hapi_run_id"])
            if db:
                note_attempt(db, "hapi", status="succeeded" if r["passed"] else "failed",
                             configuration=stage_config, error=None if r["passed"] else r.get("error") or r.get("status"),
                             inputs={"transaction_run_id": selected},
                             outputs={"hapi_run_id": r["hapi_run_id"]},
                             artifacts=[{"path": str(Path(root)/"hapi-runs"/r["hapi_run_id"]/"result.json")}])
        except Exception as exc:st.error(str(exc))
    latest=st.session_state.get("hapi_latest")
    if latest and latest[:2]==(str(root),selected):
        r=read_json(Path(root)/"hapi-runs"/latest[2]/"result.json")
        if r["passed"]:st.success("Server accepted and retrieved content verified.")
        else:st.error(r["error"] or r["status"])
        st.json({k:r.get(k) for k in ("status","before_counts","after_counts","actual_count_delta","entry_receipts")})
        if "retrieval" in r:
            with st.expander("Stored resources and comparison"):
                st.json(r["retrieval"])
        with st.expander("Raw HTTP evidence"):
            st.json(r["http_operations"])
        st.download_button("Download receiving evidence JSON",json.dumps(r,indent=2),file_name=r["hapi_run_id"]+".hapi-result.json",mime="application/json")
