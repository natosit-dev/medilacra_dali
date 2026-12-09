"""Thin read-only Utilities workspace."""
from pathlib import Path
import pandas as pd
import streamlit as st

from dataset_registry import dataset_registry, dataset_label
from clinical_registry import clinical_registry, clinical_label
from clinical_context import active_clinical
from experiment_context import active_experiment
from reality_workbench import active_reality
from workbench import select_query
from workbench_ui import table, json_bytes
from utilities import (database_catalog, table_query, example_queries, reference_entities,
                       terminology_catalog, filter_terminology, lineage_inventory, database_counts,
                       verify_lineage, inspect_archive, runtime_information, utc_timestamp, report_filename)


def reconcile_utility_database(db):
    if st.session_state.get("utility_database") != db:
        st.session_state["utility_database"] = db
        st.session_state.pop("last_query", None)
        st.session_state.pop("utility_lineage_report", None)


def active_ids(db):
    reality = active_reality(db, dataset_registry(db))
    clinical = active_clinical(db, reality)
    experiment = active_experiment(db, clinical)
    return {"reality":reality,"clinical":clinical,"experiment":experiment}


def sql_page(db):
    st.header("SQL Viewer")
    st.caption("Local read-only SELECT queries. Include run_id in joins. The row cap limits returned rows, not query cost.")
    if not Path(db).is_file():
        st.info("Generate or import a run first.")
        return
    catalog = database_catalog(db)
    prefix = "utility_sql:"+db
    editor = prefix+":editor"
    if editor not in st.session_state:
        exposure = next((r for r in catalog if r["schema"]=="dali_reality" and r["name"]=="exposure_history"),None)
        st.session_state[editor] = ("SELECT * FROM dali_reality.exposure_history\nORDER BY run_id, patient_id, administered_at;"
                                    if exposure else "SELECT 1 AS example;")

    def load_sql(sql):
        st.session_state[editor]=sql
        st.session_state.pop("last_query",None)

    left,right=st.columns([1,2])
    with left:
        st.subheader("Database schema")
        schemas=sorted({r["schema"] for r in catalog})
        if schemas:
            schema=st.selectbox("Schema",schemas,key=prefix+":schema")
            choices={r["name"]:r for r in catalog if r["schema"]==schema}
            selected=st.selectbox("Table or view",list(choices),key=prefix+":object:"+schema)
            entry=choices[selected]
            st.caption(entry["type"])
            st.dataframe(pd.DataFrame(entry["columns"]),hide_index=True,use_container_width=True)
            st.button("Load table query",key=prefix+":table",on_click=load_sql,args=(table_query(entry),))
        else:
            st.info("No tables or views found in this database.")
    with right:
        try:
            ids=active_ids(db)
        except Exception as exc:
            st.warning("Active dataset context unavailable: "+str(exc))
            ids={}
        examples=example_queries(catalog,ids)
        choices={r["label"]:r for r in examples if not r["unavailable"]}
        if choices:
            label=st.selectbox("Example query",list(choices),key=prefix+":example")
            st.caption(choices[label]["description"])
            st.button("Load example query",key=prefix+":load",on_click=load_sql,args=(choices[label]["sql"],))
        unavailable=[r for r in examples if r["unavailable"]]
        if unavailable:
            with st.expander("Unavailable example queries"):
                for row in unavailable:
                    st.caption(row["label"]+": "+row["unavailable"])
        sql=st.text_area("SQL",height=220,key=editor)
        limit=int(st.number_input("Maximum returned rows",1,10000,1000,key=prefix+":limit"))
        if st.button("Run query",type="primary",key=prefix+":run"):
            try:
                df,truncated=select_query(db,sql,limit)
                st.session_state["last_query"]=(db,sql,limit,df,truncated)
            except Exception as exc:
                st.session_state.pop("last_query",None)
                st.error(str(exc))
    last=st.session_state.get("last_query")
    if last and last[:3]!=(db,sql,limit):
        st.session_state.pop("last_query",None)
        last=None
    if last:
        st.subheader("Query results")
        st.caption(f"{len(last[3])} rows returned")
        if last[4]:
            st.warning("Result truncated to the selected row limit.")
        table(last[3],"query",prefix+":csv")


def reference_page(db):
    st.header("Reference Data")
    st.caption("Synthetic reference entities and documentation terminology are separate catalogs.")
    ids=active_ids(db)
    prefix="utility_ref:"+db+":"+str(ids["reality"])+":"+str(ids["clinical"])
    entities,bindings=st.tabs(["Synthetic reference entities","Terminology bindings"])
    with entities:
        rows=dataset_registry(db)
        names={r["run_id"]:dataset_label(r) for r in rows}
        options=[None]+list(names)
        run=st.selectbox("Reference catalog source",options,
            index=options.index(ids["reality"]) if ids["reality"] in options else 0,
            format_func=lambda x:names.get(x,"Current local reference files"),
            key=prefix+":reality")
        report=reference_entities(db,run)
        st.caption("Source: "+report["source"])
        for name,records in report["entities"].items():
            st.subheader(name.capitalize())
            table(pd.DataFrame(records),name,prefix+":csv:"+name)
        with st.expander("Catalog provenance"):
            st.json({k:v for k,v in report.items() if k!="entities"})
    with bindings:
        rows=clinical_registry(db)
        names={r["run_id"]:clinical_label(r) for r in rows}
        options=[None]+list(names)
        run=st.selectbox("Terminology catalog source",options,
            index=options.index(ids["clinical"]) if ids["clinical"] in options else 0,
            format_func=lambda x:names.get(x,"Current local reference files"),
            key=prefix+":clinical")
        version = st.radio('Local catalog', ['2', '3'], index=1, horizontal=True,
                           key=prefix+':catalog_version') if run is None else '2'
        report=terminology_catalog(db,run,version=version)
        catalog=report["catalog"]
        entries=catalog["entries"]
        st.caption(f'{report["source"]} · catalog v{catalog.get("catalog_version","unknown")} · {len(entries)} bindings')
        releases=catalog.get("release_versions",{})
        if not releases or any(v is None for v in releases.values()):
            st.warning("One or more terminology release versions are unpinned. These are local bindings, not an authoritative terminology distribution.")
        systems=sorted({r["system"] for r in entries})
        roles=sorted({r["role"] for r in entries})
        a,b=st.columns(2)
        key=prefix+":term:"+str(run)
        system=a.selectbox("Coding system",[None]+systems,format_func=lambda v:v or "All",key=key+":system")
        role=b.selectbox("Role",[None]+roles,format_func=lambda v:v or "All",key=key+":role")
        search=st.text_input("Search bindings",key=key+":search")
        filtered=filter_terminology(entries,system,role,search)
        table(pd.DataFrame(filtered),"terminology-bindings",key+":csv")
        with st.expander("Catalog provenance"):
            st.json({**{k:v for k,v in report.items() if k!="catalog"},
                     **{k:v for k,v in catalog.items() if k!="entries"}})


def report_download(report,name,key):
    st.download_button("Download verification report (JSON)",json_bytes(report),
                       file_name=report_filename(name, report["verified_at"]),mime="application/json",key=key)


def lineage_page(db):
    st.subheader("Database and lineage")
    st.caption("Read-only inventory. Verify one dataset and its ancestors, not the entire database.")
    st.caption(db)
    counts=database_counts(db)
    for col,(label,count) in zip(st.columns(4),counts.items()):
        col.metric(label,count)
    rows=lineage_inventory(db)
    if not rows:
        st.info("No persisted DALI datasets.")
        return
    by_id={(r["kind"],r["run_id"]):r for r in rows}
    names={k:r["name"] for k,r in by_id.items()}
    parent_kind={"reality":None,"clinical":"reality","experiment":"clinical"}
    ordered=[]
    def visit(row,depth):
        key=(row["kind"],row["run_id"])
        if key in {(x["kind"],x["run_id"]) for x in ordered}:
            return
        ordered.append({**row,"depth":depth})
        next_kind={"reality":"clinical","clinical":"experiment","experiment":None}[row["kind"]]
        for child in rows:
            if child["kind"]==next_kind and child["source_run_id"]==row["run_id"]:
                visit(child,depth+1)
    for row in rows:
        if row["kind"]=="reality":
            visit(row,0)
    for row in rows:
        visit(row,0)
    for row in ordered:
        parent=parent_kind[row["kind"]]
        source=row["source_run_id"]
        detail=(f'{row["patient_count"]} patients' if row["kind"]=="reality" else f'{row["record_count"]} records')
        if row["kind"]=="experiment":
            detail+=f' · {row["changed_count"]} changes'
        st.write("　"*row["depth"]+("↳ " if row["depth"] else "")+
                 f'{row["kind"].capitalize()} · {row["name"]} · {detail} · {row["run_id"][:8]}')
        if parent and (parent,source) not in by_id:
            st.warning("Missing upstream dataset for "+row["run_id"])
    ids=active_ids(db)
    active=next(((k,ids[k]) for k in ("experiment","clinical","reality") if (k,ids[k]) in by_id),None)
    options=list(by_id)
    chosen=st.selectbox("Dataset to verify",options,index=options.index(active) if active in options else 0,
                        format_func=lambda k:f'{k[0].capitalize()} · {names[k]} · {k[1][:8]}',key="utility_lineage:"+db)
    scope=(db,*chosen)
    if st.button("Verify selected lineage",type="primary",key="utility_verify:"+db):
        try:
            report=verify_lineage(db,*chosen)
        except Exception as exc:
            report={"schema_version":1,"verified_at":utc_timestamp(),"status":"failed","selected":{"kind":chosen[0],"run_id":chosen[1]},"error":str(exc)}
        st.session_state["utility_lineage_report"]=(scope,report)
    saved=st.session_state.get("utility_lineage_report")
    if saved and saved[0]!=scope:
        st.session_state.pop("utility_lineage_report",None)
        saved=None
    if saved:
        report=saved[1]
        if report["status"]=="verified":
            st.success("Selected lineage verified.")
            for check in report["checks"]:
                st.write("Verified: "+check["check"])
            st.caption(report["limitations"])
        else:
            st.error(report["error"])
        with st.expander("Verification report"):
            st.json(report)
        report_download(report,"dali-lineage-verification","utility_lineage_download:"+db)


def package_page():
    from hashlib import sha256
    from documentation.packages import MAX_BYTES
    st.subheader("Package Inspector")
    st.caption("Verify a research or clinical-only ZIP without importing it. No database is required.")
    archive=st.file_uploader("DALI package ZIP",type=["zip"],key="utility_package")
    if archive is None:
        st.session_state.pop("utility_package_report",None)
        return
    if archive.size>MAX_BYTES:
        st.session_state.pop("utility_package_report",None)
        st.error("Package exceeds 128 MiB compressed limit")
        return
    data=archive.getvalue()
    identity=sha256(data).hexdigest()
    if st.button("Verify package",type="primary",key="utility_package_verify"):
        try:
            report=inspect_archive(data)
        except Exception as exc:
            report={"schema_version":1,"verified_at":utc_timestamp(),"status":"failed","archive_sha256":identity,
                    "archive_bytes":len(data),"error":str(exc)}
        st.session_state["utility_package_report"]=(identity,report)
    saved=st.session_state.get("utility_package_report")
    if saved and saved[0]!=identity:
        st.session_state.pop("utility_package_report",None)
        saved=None
    if saved:
        report=saved[1]
        if report["status"]=="verified":
            st.success("Package integrity verified.")
            st.caption(report["package_type"]+" · "+str(len(report["manifest"]["files"]))+" payload files")
            for check in report["checks"]:
                st.write(check["check"]+": "+check["status"])
            st.caption(report["limitations"])
            with st.expander("Manifest and file inventory"):
                st.json(report["manifest"])
        else:
            st.error(report["error"])
        report_download(report,"dali-package-verification","utility_package_download")


def diagnostics_page(db):
    st.subheader("Runtime information")
    st.caption("Running module versions and Git revision on disk are separate observations.")
    info=runtime_information(db)
    st.json(info)
    st.caption("Review local paths before sharing this report. No environment variables or logs are included.")
    st.download_button("Download runtime report (JSON)",json_bytes(info),
                       file_name=report_filename("dali-runtime", info["observed_at"]),mime="application/json",key="utility_runtime_download")


def inspection_page(db):
    st.header("Inspection")
    lineage,package,runtime=st.tabs(["Database and lineage","Package Inspector","Runtime information"])
    with lineage:
        # Keep package inspection available even when the database is damaged.
        try:
            lineage_page(db)
        except Exception as exc:
            st.error("Database inspection failed: "+str(exc))
    with package:
        package_page()
    with runtime:
        diagnostics_page(db)


def utilities_page(db, view):
    st.header("Utilities")
    {"SQL Viewer":sql_page,"Reference Data":reference_page,"Inspection":inspection_page}[view](db)
