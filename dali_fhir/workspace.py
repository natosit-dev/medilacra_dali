"""Thin Streamlit client; execution and persistence delegated to framework."""
import json
import difflib
from pathlib import Path
import streamlit as st
from transformation.registry import parse_json
from transformation.configuration import ConfigStore,make_config
from transformation.matchbox import DEFAULT_BASE,Matchbox
from transformation.packages import ExecutionStore,export_package,restore_package
from .integration import seed,example,run,replay

def pretty(value):
    return json.dumps(value,indent=2,ensure_ascii=False)

def transformation_page(db):
    st.header("Transformation")
    st.caption("D.1–D.6 · transformation and local FHIR receiver. Terminology unverified.")
    default=str(Path(db).with_suffix(".transformation"))
    workspace_dir=st.session_state.get("dali_active_workspace")
    roots=[]
    if workspace_dir:
        from dali_workspaces import _workspace
        workspace=_workspace(workspace_dir)
        if Path(workspace["db_path"]).resolve()==Path(db).resolve():
            roots=workspace["evidence_roots"]
    if roots:
        default=roots[0]
        if len(roots)>1:
            default=st.selectbox("Registered evidence root",roots,key="dali_evidence_root")
    # Retain the existing explicit path override for historical evidence directories.
    if st.session_state.get("dali_evidence_database")!=db:
        st.session_state["transform_store"]=default
        st.session_state["dali_evidence_database"]=db
    root=Path(st.text_input("Transformation evidence directory",default,key="transform_store")).expanduser()
    base=st.text_input("Local Matchbox endpoint",DEFAULT_BASE,key="transform_base")
    registry,refs,examples=seed(root)
    store=ExecutionStore(root)
    configs=ConfigStore(root)
    if st.button("Check Matchbox connection"):
        try:
            st.json(Matchbox(base,timeout=5).metadata())
        except Exception as exc:
            st.error(str(exc))
    page=st.radio("Transformation workspace",["Artifacts","Configuration","Execute","Executions","Clinical context","Clinical mappings","Patient transaction","Local HAPI receiver"],horizontal=True,key="transform_page")
    if page=="Local HAPI receiver":
        from .hapi_workspace import hapi_page
        hapi_page(root, db)
        return
    if page=="Patient transaction":
        from .transaction_workspace import transaction_page
        transaction_page(db,root,base)
        return
    if page=="Clinical mappings":
        from .clinical_workspace import clinical_page
        clinical_page(db,root,base)
        return
    if page=="Clinical context":
        from .context_workspace import context_page
        context_page(db,root,base)
        return
    artifacts={a["sha256"]:a for a in registry.list()}
    def label(sha):
        a=artifacts[sha]
        return a["resource_type"]+" · "+a["url"].rsplit("/",1)[-1]+" · "+a["version"]+" · "+sha[:8]
    maps=[sha for sha,a in artifacts.items() if a["resource_type"]=="StructureMap"]
    if page=="Artifacts":
        sha=st.selectbox("Versioned artifact",list(artifacts),format_func=label)
        st.json(artifacts[sha])
        draft=st.text_area("Artifact JSON",pretty(registry.get(sha)),height=450,key="artifact_edit:"+sha)
        st.caption("Editing requires a new version. Matchbox D.1 executes by unversioned canonical; use a distinct canonical or a fresh server to avoid ambiguity.")
        if st.button("Register artifact version"):
            try:
                st.json(registry.add(parse_json(draft)))
            except Exception as exc:
                st.error(str(exc))
        st.download_button("Download artifact",pretty(registry.get(sha)),file_name=sha+".json",mime="application/json")
        return
    if page=="Configuration":
        sha=st.selectbox("Executable map",maps,format_func=label)
        st.caption("Defaults are read from the actual StructureMap; they cannot be changed independently of it.")
        existing=[c for c in configs.list() if c["mapping_sha256"]==sha]
        choices=["New configuration"]+[c["configuration_id"]+" v"+c["version"] for c in existing]
        choice=st.selectbox("Configuration",choices,key="config_choice:"+sha)
        draft=existing[choices.index(choice)-1] if choice!="New configuration" else make_config(registry.get(sha))
        edited=st.text_area("Configuration JSON",pretty(draft),height=350,key="config_edit:"+sha+":"+choice)
        if st.button("Save configuration"):
            try:
                st.success("Saved "+configs.save(parse_json(edited),registry.get(sha)))
            except Exception as exc:
                st.error(str(exc))
        return
    if page=="Execute":
        mode=st.radio("Input mode",["Seed example","Custom logical source"],horizontal=True)
        if mode=="Seed example":
            name=st.selectbox("Example",list(examples))
            mapping,dependencies,source,config=example(root,name)
            key=name
        else:
            sha=st.selectbox("Mapping",maps,format_func=label)
            mapping=registry.get(sha)
            selected=st.multiselect("Dependencies (registration order)",[s for s,a in artifacts.items() if a["resource_type"]!="StructureMap"],format_func=label)
            dependencies=[registry.get(s) for s in selected]
            source={}
            config=make_config(mapping)
            key=sha
        saved=[c for c in configs.list() if c["mapping_sha256"]==config["mapping_sha256"]]
        choices=["Example / new configuration"]+[c["configuration_id"]+" v"+c["version"] for c in saved]
        choice=st.selectbox("Policy",choices,key="exec_policy:"+key)
        if choice!=choices[0]:
            config=saved[choices.index(choice)-1]
        st.caption(mapping["url"]+" · "+mapping["version"])
        a,b=st.columns(2)
        with a:
            source_raw=st.text_area("Source JSON",pretty(source),height=360,key="exec_source:"+key)
        with b:
            conf_raw=st.text_area("Configuration JSON",pretty(config),height=360,key="exec_config:"+key+":"+choice)
        pair_raw=st.text_area("Optional independent JSON pointer correspondences","[]",key="exec_pairs:"+key)
        if st.button("Execute transformation",type="primary"):
            try:
                record=run(root,mapping,dependencies,parse_json(source_raw),parse_json(conf_raw),base,parse_json(pair_raw))
                st.session_state["last_transformation"]=(str(root),record["execution_id"])
            except Exception as exc:
                st.error(str(exc))
        latest=st.session_state.get("last_transformation")
        if latest and latest[0]==str(root):
            show_record(store.get(latest[1]))
        return
    uploaded=st.file_uploader("Restore research execution package",type=["zip"])
    if uploaded and st.button("Verify and restore execution"):
        try:
            st.success("Restored "+restore_package(uploaded.getvalue(),store))
        except Exception as exc:
            st.error(str(exc))
    records={r["execution_id"]:r for r in store.list()}
    if not records:
        st.info("No saved executions.")
        return
    eid=st.selectbox("Saved execution",list(records),format_func=lambda x: records[x]["started_at"]+" · "+x[:8]+" · "+records[x]["transform_status"])
    record=records[eid]
    show_record(record)
    other=st.selectbox("Compare target with",["None"]+list(records),key="compare:"+eid)
    if other!="None":
        diff="\n".join(difflib.unified_diff(pretty(record["target"]).splitlines(),pretty(records[other]["target"]).splitlines(),fromfile=eid[:8],tofile=other[:8]))
        st.code(diff or "Targets identical",language="diff")
    if st.button("Replay exact saved artifacts and configuration"):
        try:
            result,comparison=replay(root,record,base)
            if comparison["reproducible"]:
                st.success("Replay reproduced the target and substantive validation findings.")
            else:
                st.error("Replay did not reproduce the recorded conditions, target or validation findings.")
            st.caption("Exact validation summary equality includes elapsed-time telemetry; substantive equivalence excludes only the known Matchbox duration fields.")
            st.json({"execution_id":result["execution_id"],**comparison})
            show_record(result)
        except Exception as exc:
            st.error(str(exc))

def show_record(record):
    st.subheader("Execution evidence")
    st.write(record["execution_id"],record["transform_status"],record["validation"]["status"])
    if record["error"]:
        st.error(record["error"])
    st.caption("Field correspondence is observational. Native field-level trace unavailable. Terminology unverified.")
    left,right=st.columns(2)
    with left:
        st.caption("Source")
        st.json(record["source"])
    with right:
        st.caption("FHIR output")
        st.json(record["target"])
    if record["target"] is not None:
        st.download_button("Download FHIR resource",pretty(record["target"]),file_name=record["execution_id"]+".fhir.json",mime="application/fhir+json",key="target:"+record["execution_id"])
    with st.expander("Validation, projection and operation records"):
        st.json({"validation":record["validation"],"projection":record["projection"],"operations":record["operation_records"],"engine":record["engine"],"fingerprint":record.get("execution_fingerprint")})
    with st.expander("Raw HTTP evidence and effective artifacts"):
        st.json({"http":record["http_operations"],"artifacts":record["effective_artifacts"]})
    st.download_button("Download research evidence ZIP",export_package(record),file_name=record["execution_id"]+".zip",mime="application/zip",key="zip:"+record["execution_id"])
