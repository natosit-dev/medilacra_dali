"""Scenario-first navigation over saved registered experiment lineages."""
from collections import defaultdict
from clinical_registry import clinical_registry
from dataset_registry import dataset_registry
from experiment_registry import experiment_registry
from storage_dali import export_snapshot
from storage_documentation import export_documentation, export_attachment
from .scenarios import scenario_catalog, configuration_for, stored_report


def saved_scenarios(db):
    cases = scenario_catalog()
    reality_ids = {r["run_id"] for r in dataset_registry(db)}
    docs = {r["run_id"]: r for r in clinical_registry(db)}
    found, issues = defaultdict(list), []
    raw_cache, doc_cache = {}, {}
    for row in experiment_registry(db):
        case = cases.get(row["case_id"])
        if case is None:
            continue
        aid, did = row["run_id"], row["source_run_id"]
        rid = docs.get(did, {}).get("source_run_id")
        try:
            if rid not in reality_ids:
                raise ValueError("Missing source lineage")
            if rid not in raw_cache:
                raw_cache[rid] = export_snapshot(rid, db)
            if did not in doc_cache:
                doc_cache[did] = export_documentation(did, db)
            baseline, evidence = doc_cache[did]
            _, mutation = export_attachment(aid, db)
            if mutation["configuration"] != configuration_for(case, raw_cache[rid], baseline, evidence):
                raise ValueError("Configuration differs from current registered case")
            found[case["id"]].append({**row, "reality_run_id": rid, "documentation_run_id": did})
        except (ValueError, KeyError, TypeError) as exc:
            issues.append({"case_id": case["id"], "attachment_run_id": aid, "error": str(exc)})
    return {key: found[key] for key in cases}, issues


def scenario_page(db):
    import streamlit as st
    from reality_workbench import activate
    from clinical_context import activate_clinical
    from experiment_context import activate_experiment

    cases = scenario_catalog()
    available, issues = saved_scenarios(db)
    st.subheader("Clinical scenario catalog")
    st.caption(f"{len(cases)} registered scenarios · {sum(bool(v) for v in available.values())} available · "
               f"{sum(map(len, available.values()))} matching saved experiments")
    st.caption("Research review, not blinded assessment. Select a saved execution; nothing is generated or modified.")
    family = st.selectbox("Scenario family", ["All"] + sorted({c["family"] for c in cases.values()}),
                          key=f"scenario_family:{db}")
    keys = [k for k,c in cases.items() if family == "All" or c["family"] == family]
    case_id = st.selectbox("Clinical scenario", keys,
        format_func=lambda k: f"{k} — {cases[k]['title']} ({len(available[k])} saved)",
        key=f"scenario_case:{db}:{family}")
    case = cases[case_id]
    st.write(case["title"])
    st.caption(f"Required reality: {case['reality_fixture']} · Documentation: {case['documentation_profile']}")
    rows = {r["run_id"]: r for r in available[case_id]}
    if rows:
        aid = st.selectbox("Saved execution", list(rows), key=f"scenario_run:{db}:{case_id}",
            format_func=lambda k: f"{k[:8]} · {rows[k]['imported_at']} · {rows[k]['record_count']} records")
        row = rows[aid]
        rid, did = row["reality_run_id"], row["documentation_run_id"]
        st.caption(f"Reality {rid[:8]} · Documentation {did[:8]} · Experiment {aid[:8]}")
        def open_comparison():
            activate(db, rid)
            activate_clinical(db, rid, did)
            activate_experiment(db, did, aid)
            from dali_navigation import request_view
            request_view("Experiments", "Compare", "Research evidence")
        st.button("Open associated comparison", on_click=open_comparison,
                  key=f"scenario_open:{db}:{aid}")
        if st.button("Verify saved scenario", key=f"scenario_verify:{db}:{aid}"):
            try:
                report = stored_report(case_id, db, aid)
                if report["passed"]:
                    st.success(f"Expected contents: {len(report['results'])} assertions passed.")
                else:
                    st.error("Expected contents failed.")
                with st.expander("Research-only verification report"):
                    st.json(report)
            except (ValueError, KeyError, TypeError) as exc:
                st.error(str(exc))
    else:
        st.info("No matching saved execution. Generate the corpus or restore a research package in Datasets.")
    if issues:
        with st.expander("Saved runs not matching the current register"):
            st.json(issues)
