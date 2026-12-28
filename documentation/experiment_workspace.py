"""Thin Streamlit UI for the existing attachment engine."""
from copy import deepcopy
import re
import json
from collections import Counter

import pandas as pd
import streamlit as st

from dataset_registry import dataset_registry
from reality_workbench import choose_dataset, active_reality, activate
from clinical_registry import clinical_registry, clinical_name
from clinical_context import active_clinical, activate_clinical
from experiment_registry import (experiment_registry, experiment_name, experiment_label,
                                 save_experiment_name)
from experiment_context import active_experiment, activate_experiment
from storage_documentation import export_documentation, export_attachment
from .attachment import CORE, validate_config
from .cases import mislabeled_reaction_config
from .chart import LABELS
from .chart_ui import chart_review
from .clinical_workspace import choose_clinical
from .experiments import (PRESETS, preset_config, scalar_fields, preview_experiment,
                          apply_preview, comparison_counts, change_kind,
                          configuration_label, custom_config, describe_operation, changed_fields)
from .generators import snapshot_tables, digest
from .experiment_packages import export_experiment_package, import_experiment_package
from dali_workspaces import load_run, resolved_ids, stage_configurations
from dali_workspaces_ui import active_run, can_execute, execution_conflict, note_attempt


def choose_experiment(db, source, purpose):
    rows = experiment_registry(db, source)
    selected = active_experiment(db, source)
    if not rows:
        st.info("No saved experiments for this clinical dataset.")
        return None
    labels = {r["run_id"]: experiment_label(r) for r in rows}
    key = f"experiment_select:{db}:{source}:{purpose}"
    if st.session_state.get(key) != selected:
        st.session_state[key] = selected
    return st.selectbox("Experiment", list(labels), format_func=labels.get, key=key,
        on_change=lambda: activate_experiment(db, source, st.session_state[key]))


def sidebar_experiment(db):
    reality = active_reality(db, dataset_registry(db))
    source = active_clinical(db, reality)
    state_config((db, reality, source))
    run = active_experiment(db, source)
    st.caption("Active experiment")
    if run:
        row = next(r for r in experiment_registry(db, source) if r["run_id"] == run)
        st.write(experiment_name(row))
        st.caption(f"{row['record_count']} records · {row['changed_count']} changes")
    else:
        st.write("None selected")


def state_config(scope, config=None):
    state = st.session_state
    if config is not None:
        state["experiment_draft"] = deepcopy(config)
        state["experiment_revision"] = state.get("experiment_revision", 0) + 1
        state.pop("experiment_preview", None)
    if state.get("experiment_scope") != scope:
        state["experiment_scope"] = scope
        state["experiment_draft"] = preset_config("Control")
        state["experiment_revision"] = state.get("experiment_revision", 0) + 1
        state.pop("experiment_preview", None)
    return state["experiment_draft"]


def guided_add(baseline, evidence, key, existing=None):
    reactions = {r["documentation_id"]: r for r in baseline["recorded_reactions"]
                 if r.get("classification") == "nonallergic_reaction"}
    ingredients = {e["code"]: {k: e[k] for k in ("system", "code", "display")}
                   for e in evidence["terminology_catalog"]["entries"] if e["role"] == "ingredient"}
    if not reactions or not ingredients:
        st.info("No recorded nonallergic reaction or ingredient available for this operation.")
        return None
    record = (existing or {}).get("record", {})
    details = record.get("reaction_details") or []
    original_reaction = details[0].get("reaction_documentation_id") if details else None
    original_ingredient = (record.get("substance") or {}).get("code")
    if existing and (original_reaction not in reactions or original_ingredient not in ingredients or
            mislabeled_reaction_config(baseline, original_reaction, ingredients[original_ingredient])["operations"][0] != existing):
        st.info("Edit this addition in Advanced configuration (JSON).")
        return None
    reaction = st.selectbox("Nonallergic reaction", list(reactions), key=key+":reaction",
        index=list(reactions).index(original_reaction) if original_reaction in reactions else 0,
        format_func=lambda k: reactions[k]["patient_id"]+" · "+reactions[k]["medication"]["display"])
    ingredient = st.selectbox("Asserted ingredient", list(ingredients), key=key+":ingredient",
                              index=list(ingredients).index(original_ingredient) if original_ingredient in ingredients else 0,
                              format_func=lambda k: ingredients[k]["display"])
    return mislabeled_reaction_config(baseline, reaction, ingredients[ingredient])["operations"][0]


def select_value(label, values, key, default=None):
    options = [json.dumps(v, ensure_ascii=False, sort_keys=True) for v in values]
    target = json.dumps(default, ensure_ascii=False, sort_keys=True)
    choice = st.selectbox(label, options, index=options.index(target) if target in options else 0, key=key)
    return json.loads(choice)


def replacement_input(value, key):
    if type(value) is bool:
        return st.checkbox("Replacement", value=value, key=key)
    if type(value) in (int, float):
        return st.number_input("Replacement", value=value, key=key)
    if isinstance(value, str):
        return st.text_input("Replacement", value=value, key=key)
    return json.loads(st.text_input("Replacement (JSON)", json.dumps(value), key=key))


def operation_editor(baseline, evidence, existing, key):
    existing = existing or {}
    actions = ["omit_record", "omit_field", "replace_field", "duplicate_record", "attach", "add_record"]
    action = st.selectbox("Operation", actions, index=actions.index(existing.get("operation", actions[0])),
        format_func={"omit_record":"Remove record","omit_field":"Remove field","replace_field":"Replace field value",
                     "duplicate_record":"Duplicate record","attach":"Include record","add_record":"Add unsupported allergy assertion"}.get,
        key=key+":action")
    if action == "add_record":
        return guided_add(baseline, evidence, key, existing if existing.get("operation")=="add_record" else None)
    entities = [t for t in snapshot_tables(baseline) if action in ("omit_record", "attach") or t != "clinical_notes"]
    entity = st.selectbox("Record type", entities, format_func=LABELS.get,
        index=entities.index(existing["entity"]) if existing.get("entity") in entities else 0,
        key=key+":entity:"+action)
    fields = scalar_fields(baseline[entity])
    if not fields:
        st.info("No available records of this type.")
        return None
    selector = existing.get("selector", {})
    default_field = next(iter(selector), None)
    if existing.get("entity") == entity and default_field and (default_field not in fields or not any(
            type(v) is type(selector[default_field]) and v == selector[default_field] for v in fields[default_field])):
        st.info("This selector is not available in source records. Edit in Advanced configuration (JSON).")
        return None
    options = list(fields)
    field = st.selectbox("Selector field", options,
        index=options.index(default_field) if default_field in options else 0, key=key+":selector:"+entity)
    value = select_value("Equals", fields[field], key+":value:"+entity+":"+field, selector.get(field))
    op = {"entity": entity, "operation": action, "selector": {field: value}}
    if action in ("omit_field", "replace_field"):
        # Include editable top-level compound fields for omission, but not identity or narrative.
        edit = dict(fields)
        for row in baseline[entity]:
            for k,v in row.items():
                edit.setdefault(k, [v])
        paths = [p for p in sorted(edit) if p.split(".")[0] not in CORE | {"text", "sections"}]
        if not paths:
            st.info("No editable fields.")
            return None
        target = st.selectbox("Field to edit", paths,
            index=paths.index(existing["field"]) if existing.get("field") in paths else 0,
            key=key+":edit:"+entity)
        if existing.get("entity")==entity and existing.get("operation")==action and existing.get("field") not in paths:
            st.info("This edit field is not available in the source records. Edit in Advanced configuration (JSON).")
            return None
        op["field"] = target
        if action == "replace_field":
            op["value"] = replacement_input(existing.get("value", edit[target][0]) if existing.get("field")==target else edit[target][0],
                                            key+":replacement:"+entity+":"+target)
    return op


def describe_configuration(config):
    if config["default_attachment"] == "exclude":
        st.warning("Start with no clinical records. Only explicit inclusion or addition operations populate the experiment.")
    else:
        st.caption("Start with all clinical records. Only the changes below will modify them.")
    if not config["operations"]:
        st.info("No information changes configured." if config["default_attachment"]=="include"
                else "No operations configured: this will produce an empty clinical dataset.")
    for i, op in enumerate(config["operations"], 1):
        st.write(f"{i}. {describe_operation(op)}")


def attachment_context(db, source, proposed):
    """Keep run lineage, the browser selection and the proposed configuration separate."""
    selected = active_run(db)
    run = load_run(*selected) if selected else None
    saved = resolved_ids(run).get("attachment_run_id") if run else None
    inspecting = active_experiment(db, source)
    cases = {r["run_id"]: r["case_id"] for r in experiment_registry(db)}

    def label(key):
        return f"{cases.get(key) or 'Case unavailable'} · {key[:8]}" if key else "None"

    with st.container(border=True):
        a, b, c = st.columns(3)
        a.markdown("**Saved in this run**")
        a.text(label(saved) if run else "No named run")
        b.markdown("**Currently inspecting**")
        b.text(label(inspecting))
        c.markdown("**Editor draft**")
        c.text(proposed["case_id"] if proposed else "Invalid configuration")
        st.caption(f"Preview uses the draft and clinical documentation {source[:8]}. "
                   "It does not change either saved record.")
        if saved and proposed:
            frozen = stage_configurations(*selected).get("attachment", {})
            config = frozen.get("attachment")
            if frozen.get("documentation_run_id") == source and config and config != proposed:
                st.warning("The draft differs from the saved attachment settings. "
                           "Preview to check compatibility, or fork this run to use different settings.")
                return config
    return None


def configure(db, source, scope):
    baseline, evidence = export_documentation(source, db)
    if evidence["generator_version"] == "1":
        st.warning("Legacy baseline: affected notes use the current renderer.")
    cfg = state_config(scope)
    rev = str(st.session_state["experiment_revision"])
    key = "exp:"+db+":"+source+":"+rev
    row = next(r for r in clinical_registry(db) if r["run_id"] == source)
    from .scenarios import scenario_catalog, compatible, configuration_for, preview_registered
    from storage_dali import export_snapshot
    registered = scenario_catalog()
    raw = export_snapshot(evidence["reality_run_id"], db) if evidence["generator_version"] == "3" else None
    available = {k: v for k, v in registered.items() if raw is not None and compatible(v, raw, evidence)}
    if available:
        with st.expander("Controlled clinical scenarios"):
            case_id = st.selectbox("Registered scenario", list(available),
                format_func=lambda k: k + " — " + available[k]["title"], key=key+":scenario")
            st.caption("Load the exact registered configuration for this reality and profile. This replaces the current draft.")
            if st.button("Load scenario configuration", key=key+":loadscenario"):
                state_config(scope, configuration_for(available[case_id], raw, baseline, evidence))
                st.rerun()
    if cfg["case_id"] in registered:
        st.caption("Registered scenario: " + cfg["case_id"] + " — strict expected contents and match counts.")
    context = st.empty()
    restore = st.empty()
    st.subheader("Define information changes")
    presets = list(PRESETS) + ["Misclassified reaction", "Custom"]
    selected = configuration_label(cfg)

    def select_preset():
        label = st.session_state[key+":preset"]
        candidate = preset_config("Custom" if label=="Misclassified reaction" else label)
        if label=="Misclassified reaction":
            candidate["case_id"] = "mislabeled-nonallergic-reaction"
            candidate["description"] = "Add an intentionally unsupported allergy assertion"
        state_config(scope, candidate)

    st.selectbox("Configuration", presets, index=presets.index(selected), key=key+":preset",
                 on_change=select_preset,
                 help="Selecting a preset immediately replaces the current changes. Choose Custom to start from scratch.")
    proposed = deepcopy(cfg)
    guided_pending = selected=="Misclassified reaction" and not cfg["operations"]
    if guided_pending:
        op = guided_add(baseline, evidence, key+":preset_add")
        if op is not None:
            proposed["operations"] = [op]

    with st.expander("Advanced configuration (JSON)"):
        advanced = st.checkbox("Edit raw JSON instead of using the operation editor", key=key+":advanced")
        if advanced:
            raw = st.text_area("Attachment configuration JSON", json.dumps(proposed, indent=2),
                               height=340, key=key+":json")
            try:
                candidate = json.loads(raw)
                validate_config(candidate)
                if candidate != proposed and candidate["case_id"] in {
                        "control", *(stem.replace("_","-") for stem in PRESETS.values())}:
                    if configuration_label(candidate) == "Custom":
                        candidate = custom_config(candidate)
                proposed = candidate
            except (ValueError, KeyError, TypeError) as exc:
                st.session_state.pop("experiment_preview", None)
                with context.container():
                    attachment_context(db, source, None)
                st.warning(f"Invalid configuration: {exc}")
                return
            st.caption("The JSON above is the active configuration while this mode is selected.")
            if st.button("Use JSON in manual editor", key=key+":loadjson"):
                state_config(scope, proposed)
                st.rerun()
        else:
            st.caption("Full configuration, including the advanced default-attachment policy.")
            st.json(proposed)

    st.markdown("**Information changes · "+configuration_label(proposed)+"**")
    describe_configuration(proposed)
    if not advanced:
        with st.expander("Add or edit information changes"):
            ops = proposed["operations"]
            position = st.selectbox("Edit operation", [None]+list(range(len(ops))),
                                    format_func=lambda x: "New operation" if x is None else f"Change {x+1}",
                                    key=key+":position")
            existing = ops[position] if position is not None else None
            # Do not silently rewrite complex advanced JSON or arbitrary additions.
            if existing and existing["operation"]!="add_record" and len(existing.get("selector",{}))!=1:
                st.info("Edit this operation in Advanced configuration (JSON), or remove and rebuild it.")
                new = None
            else:
                try:
                    new = operation_editor(baseline, evidence, existing, key+":op:"+str(position))
                except (ValueError, KeyError, TypeError) as exc:
                    st.warning(f"Invalid operation: {exc}")
                    new = None
            if st.button("Add information change" if position is None else "Save information change",
                         disabled=new is None, key=key+":saveop"):
                if position is None:
                    ops.append(new)
                else:
                    ops[position] = new
                state_config(scope, custom_config(proposed))
                st.rerun()
            if position is not None:
                a,b,c = st.columns(3)
                if a.button("Remove", key=key+":remove"):
                    ops.pop(position)
                    state_config(scope, custom_config(proposed))
                    st.rerun()
                if b.button("Move up", disabled=position==0, key=key+":up"):
                    ops[position-1],ops[position] = ops[position],ops[position-1]
                    state_config(scope, custom_config(proposed))
                    st.rerun()
                if c.button("Move down", disabled=position==len(ops)-1, key=key+":down"):
                    ops[position+1],ops[position] = ops[position],ops[position+1]
                    state_config(scope, custom_config(proposed))
                    st.rerun()

    with context.container():
        saved_config = attachment_context(db, source, proposed)
    if saved_config:
        restore.button("Replace draft with saved settings", key=key+":restore_saved",
                       on_click=state_config, args=(scope, saved_config))
    st.subheader("Preview and save")
    suffix = " · " + (proposed["case_id"] if proposed["case_id"] in registered else configuration_label(proposed))
    default_name = clinical_name(row)[:120-len(suffix)] + suffix
    name_key = "exp_name:"+db+":"+source
    auto_key = "exp_auto_name:"+db+":"+source
    state = st.session_state
    legacy_auto = clinical_name(row)[:107]+" · Experiment"
    if name_key not in state or state[name_key] == state.get(auto_key) or (
            auto_key not in state and state[name_key] == legacy_auto):
        state[name_key] = default_name
    state[auto_key] = default_name
    name = st.text_input("Experiment name", max_chars=120, key=name_key)
    blocked = guided_pending and not proposed["operations"]
    if st.button("Preview experiment", type="primary", key=key+":preview", disabled=blocked):
        state.pop("experiment_preview", None)
        try:
            if proposed["case_id"] in registered:
                if raw is None:
                    raise ValueError("Registered scenario requires v3 documentation")
                preview = preview_registered(proposed["case_id"], raw, baseline, evidence, proposed)
            else:
                preview = preview_experiment(baseline, proposed)
            state["experiment_preview"] = preview
            state.pop("exp_confirm_empty:"+digest(preview["variant"]), None)
        except (ValueError, KeyError, TypeError) as exc:
            st.warning(f"Cannot preview: {exc}")
    preview = state.get("experiment_preview")
    if not preview:
        return
    if preview["source_sha256"] != digest(baseline) or preview["proposed_sha256"] != digest(proposed):
        state.pop("experiment_preview", None)
        st.info("Configuration or source changed. Preview again.")
        return
    ev = preview["evidence"]
    count = sum(len(preview["variant"][t]) for t in snapshot_tables(baseline))
    a,b,c,d = st.columns(4)
    a.metric("Baseline records", sum(len(baseline[t]) for t in snapshot_tables(baseline)))
    b.metric("Experimental records", count)
    c.metric("Changed records", len(ev["changes"]))
    d.metric("Derived actions", sum(o["phase"]=="derived" for o in ev["operations"]))
    if preview["matches"]:
        for op,m in zip(preview["configuration"]["operations"],preview["matches"]):
            st.write(f"{describe_operation(op)} Matched records: {m['matches']}.")
    elif not ev["changes"]:
        st.info("No record contents or memberships changed.")
    else:
        st.warning("Record membership changed through the default-attachment policy, not targeted operations.")
    if "scenario_report" in preview:
        report = preview["scenario_report"]
        st.success(f"Expected contents: {len(report['results'])} assertions passed.")
        with st.expander("Research-only scenario verification"):
            st.json(report)
    st.caption("Reference integrity validated. Nothing persisted by preview.")
    with st.expander("Exact approved configuration and changes"):
        st.json(preview["configuration"])
        st.json(ev["changes"])
        st.json(ev["operations"])
    confirmed = True
    if count == 0:
        st.warning("This experiment contains zero clinical records. All source records will be absent from the variant; the source itself remains intact.")
        confirmed = st.checkbox("I intend to save an empty clinical dataset", key="exp_confirm_empty:"+digest(preview["variant"]))
    stage_config = {"documentation_run_id": source, "attachment": preview["configuration"]}
    conflict = execution_conflict(db, "attachment", stage_config, inputs={"documentation_run_id": source})
    if conflict:
        st.warning(f"Preview only. {conflict}. Use the saved input and settings, "
                   "or open Create or fork a run in the sidebar.")
    if st.button("Apply approved experiment", type="primary", key=key+":apply",
                 disabled=not confirmed or bool(conflict)):
        if not can_execute(db, "attachment", stage_config, inputs={"documentation_run_id": source}):
            return
        result = apply_preview(db, source, proposed, preview)
        activate_experiment(db, source, result["run_id"])
        save_experiment_name(db, result["run_id"], name.strip() or default_name)
        note_attempt(db, "attachment", configuration=stage_config,
                     inputs={"documentation_run_id": source},
                     outputs={"attachment_run_id": result["run_id"]})
        with context.container():
            attachment_context(db, source, proposed)
        st.success("Persisted attachment run "+result["run_id"])
        state.pop("experiment_preview", None)


def compare(db, source):
    run = choose_experiment(db, source, "compare")
    if not run:
        return
    baseline, _ = export_documentation(source, db)
    variant, ev = export_attachment(run, db)
    st.caption("Configuration: "+configuration_label(ev["configuration"]))
    with st.expander("Information changes", expanded=True):
        describe_configuration(ev["configuration"])
    clinical, structured = st.tabs(["Clinical comparison", "Structured differences"])
    with clinical:
        counts = Counter((c["after"] or c["before"])["patient_id"] for c in ev["changes"])
        patients = sorted({r["patient_id"] for snap in (baseline, variant) for t in snapshot_tables(baseline) for r in snap[t]},
                          key=lambda p: (-counts[p], p))
        if patients:
            patient = st.selectbox("Patient", patients, key="compare_patient:"+run,
                                   format_func=lambda p: f"{p} · {counts[p]} changed records" if counts[p] else p+" · unchanged")
            with st.expander("Research differences for selected patient", expanded=True):
                changes = [c for c in ev["changes"] if (c["after"] or c["before"])["patient_id"]==patient]
                if not changes:
                    st.info("No changed records for this patient.")
                notes = [c for c in changes if c["entity"]=="clinical_notes"]
                if notes:
                    st.caption(f"{len(notes)} changed clinical notes; full text differences in Structured differences below.")
                for change in changes:
                    if change["entity"]=="clinical_notes":
                        continue
                    st.markdown("**"+LABELS[change["entity"]]+" · "+change_kind(change)+"**")
                    if change_kind(change) != "Modified":
                        st.caption(change["documentation_id"])
                    else:
                        for field, before, after in changed_fields(change):
                            st.caption(field.replace("_"," ").capitalize())
                            left,right=st.columns(2)
                            left.caption("Baseline")
                            left.write(before)
                            right.caption("Experiment")
                            right.write(after)
            a,b = st.columns(2)
            with a:
                st.subheader("Baseline")
                chart_review(baseline, "baseline:"+run, patient=patient, history_only=True)
            with b:
                st.subheader("Experiment")
                chart_review(variant, "variant:"+run, patient=patient, history_only=True)
        else:
            st.info("No recorded patients.")
    with structured:
        cols = st.columns(4)
        for col,(label,value) in zip(cols,comparison_counts(baseline, ev).items()):
            col.metric(label,value)
        st.dataframe(pd.DataFrame([{"Entity":LABELS[t],"Baseline":len(baseline[t]),"Experimental":len(variant[t])}
                                   for t in snapshot_tables(baseline)]),hide_index=True)
        if not ev["changes"]:
            st.success(("Control: " if configuration_label(ev["configuration"])=="Control" else "")+
                       "all record contents and memberships unchanged.")
        else:
            patients = sorted({(c["after"] or c["before"])["patient_id"] for c in ev["changes"]})
            p = st.selectbox("Changed patient", [None]+patients, format_func=lambda x:x or "All", key="diff_p:"+run)
            t = st.selectbox("Changed entity", [None]+list(snapshot_tables(baseline)), format_func=lambda x:LABELS.get(x,"All"), key="diff_t:"+run)
            kind = st.selectbox("Change type", ["All","Added","Removed","Modified"], key="diff_k:"+run)
            changes = {c["documentation_id"]:c for c in ev["changes"]
                       if (p is None or (c["after"] or c["before"])["patient_id"]==p)
                       and (t is None or c["entity"]==t) and (kind=="All" or change_kind(c)==kind)}
            if changes:
                selected = st.selectbox("Changed record", list(changes),
                    format_func=lambda k: LABELS[changes[k]["entity"]]+" · "+k, key="diff_r:"+run)
                a,b = st.columns(2)
                for col,label,record in ((a,"Before",changes[selected]["before"]),(b,"After",changes[selected]["after"])):
                    with col:
                        st.subheader(label)
                        if record is None:
                            st.info("Record not attached")
                        else:
                            st.json(record)
            else:
                st.info("No matching changes.")
        with st.expander("Evaluation-only mutation log"):
            st.json(ev["operations"])


def package_controls(db,row):
    name=re.sub(r"[^A-Za-z0-9._-]+","-",experiment_name(row)).strip("-.") or "experiment"
    key="exp_package:"+db+":"+row["run_id"]+":"+experiment_name(row)
    st.markdown("**Export experiment**")
    st.caption("Research includes baseline, reality and evidence. Clinical-only excludes all three.")
    if st.button("Prepare experiment packages",key=key):
        st.session_state["prepared_experiment_packages"]=(key,export_experiment_package(db,row["run_id"]),
            export_experiment_package(db,row["run_id"],clinical_only=True))
    prepared=st.session_state.get("prepared_experiment_packages")
    if prepared and prepared[0]==key:
        for i,kind in enumerate(("research","clinical"),1):
            st.download_button("Download "+kind+" package",prepared[i],file_name=name+"-"+kind+".zip",
                               mime="application/zip",key=key+":"+kind)


def import_controls(db):
    from reality_workbench import activate
    from clinical_context import activate_clinical
    from experiment_context import activate_experiment
    with st.expander("Restore experiment research package"):
        archive=st.file_uploader("Experiment research ZIP",type=["zip"],key="experiment_package_import")
        if st.button("Restore experiment",disabled=archive is None):
            result=import_experiment_package(db,archive.getvalue())
            rid,did,aid=(result[k] for k in ("reality_run_id","documentation_run_id","attachment_run_id"))
            activate(db,rid)
            activate_clinical(db,rid,did)
            activate_experiment(db,did,aid)
            st.session_state["experiment_import_receipt"]=(db,aid)
            st.rerun()
    receipt=st.session_state.get("experiment_import_receipt")
    if receipt and receipt[0]==db:
        st.success("Restored experiment "+receipt[1])


def saved(db, source, scope):
    run = choose_experiment(db, source, "saved") if source else None
    if run:
        row = next(r for r in experiment_registry(db, source) if r["run_id"]==run)
        _, ev = export_attachment(run,db)
        st.caption(experiment_label(row))
        with st.form("experiment_rename:"+db+":"+run):
            name = st.text_input("Experiment name", row["display_name"] or "", max_chars=120,
                                 placeholder=experiment_name(row))
            if st.form_submit_button("Save name"):
                save_experiment_name(db,run,name)
                st.rerun()
        clinical = next(r for r in clinical_registry(db) if r["run_id"]==source)
        st.caption("Source: "+clinical_name(clinical)+" · v"+str(clinical["generator_version"])+
                   " · Imported: "+str(row["imported_at"]))
        with st.expander("Provenance"):
            st.json({k:v for k,v in ev.items() if k not in ("operations","changes")})
        def load():
            state_config(scope,ev["configuration"])
            from dali_navigation import request_view
            request_view("Experiments", "Configure")
        st.button("Load configuration into Configure", on_click=load)
        # Package controls are kept separate from configuration and comparison.
        package_controls(db, row)
    import_controls(db)


def experiment_page(db, view):
    st.header("Experiments")
    st.caption("Configure independent documentation variants. Reality and source records remain unchanged.")
    if view == "Scenarios":
        from .scenario_workspace import scenario_page
        scenario_page(db)
        return
    rows = dataset_registry(db)
    reality = choose_dataset(db,rows,"experiments") if rows else None
    source = choose_clinical(db,reality,"experiments") if reality else None
    scope = (db,reality,source)
    state_config(scope)
    active_experiment(db,source)
    if view=="Datasets":
        saved(db,source,scope)
    elif source:
        if view=="Configure":
            configure(db,source,scope)
        else:
            compare(db,source)
    else:
        st.info("Generate or import a clinical dataset first, or restore an experiment in Datasets.")
