"""Reality category: configuration, inspection and saved datasets."""
from datetime import date, datetime
from copy import deepcopy
import json

import pandas as pd
import streamlit as st

from dataset_registry import dataset_registry, dataset_name, dataset_label, save_dataset_name
from reality_settings import default_draft, draft_from_snapshot, validate_draft, population_preview
from hl7_demo.inspect_reality import generate
from hl7_demo.controlled_reality import fixture_options, generate_fixture
from hl7_demo.medication_reference import load_allergens
from storage_dali import persist_snapshot, export_snapshot
from storage_documentation import list_runs as documentation_runs
from workbench import entity_frame, run_counts
from workbench_ui import table, json_bytes
from dali_workspaces_ui import can_execute, note_attempt


def active_reality(db, rows):
    if not rows:
        return None
    active = st.session_state.setdefault("active_realities", {})
    ids = {r["run_id"] for r in rows}
    if active.get(db) not in ids:
        active[db] = rows[0]["run_id"]
    return active[db]


def activate(db, run_id):
    st.session_state.setdefault("active_realities", {})[db] = run_id


def choose_dataset(db, rows, purpose):
    run = active_reality(db, rows)
    if run is None:
        st.info("Generate or import a reality first.")
        return None
    labels = {r["run_id"]: dataset_label(r) for r in rows}
    key = f"reality_select:{purpose}:{db}"
    # The callback updates the shared context before the next script execution.
    if st.session_state.get(key) != run:
        st.session_state[key] = run
    return st.selectbox("Reality dataset", list(labels), format_func=labels.get, key=key,
                        on_change=lambda: activate(db, st.session_state[key]))


def related_runs(db, run):
    docs = [r for r in documentation_runs("documentation", db) if r["source_run_id"] == run]
    ids = {d["run_id"] for d in docs}
    variants = [r for r in documentation_runs("attachment", db) if r["source_run_id"] in ids]
    return docs, variants


def sidebar_summary(db):
    rows = dataset_registry(db)
    run = active_reality(db, rows)
    st.divider()
    st.caption("Active reality")
    if run is None:
        st.write("None selected")
        return
    row = next(r for r in rows if r["run_id"] == run)
    st.write(dataset_name(row))
    st.caption(f'{row["patient_count"]} patients · {run_counts(db, run)["encounters"]} encounters')
    docs, variants = related_runs(db, run)
    st.caption(f"{len(docs)} documentation runs · {len(variants)} attachments available")


def load_draft(db, draft):
    st.session_state.setdefault("reality_drafts", {})[db] = deepcopy(draft)
    versions = st.session_state.setdefault("reality_draft_versions", {})
    versions[db] = versions.get(db, 0) + 1


def generate_page(db):
    st.subheader("Generate reality")
    st.caption("Create a synthetic population. Configuration is not clinical prevalence or treatment guidance.")
    with st.expander("Controlled clinical reality fixtures"):
        options = fixture_options()
        fixture = st.selectbox("Reality fixture", list(options),
                               format_func=lambda x: f"{x} — {options[x]}",
                               key=f"controlled_fixture:{db}")
        st.caption("Fixed events and identifiers; independent of the population controls below.")
        if st.button("Generate and persist fixture", key=f"persist_fixture:{db}"):
            stage_config = {"mode": "fixture", "fixture": fixture}
            if not can_execute(db, "reality", stage_config):
                return
            snapshot = generate_fixture(fixture)
            result = persist_snapshot(snapshot, db)
            save_dataset_name(db, result["run_id"], f"{fixture} — {options[fixture]}")
            activate(db, result["run_id"])
            st.session_state.setdefault("reality_last_generation", {})[db] = result["run_id"]
            note_attempt(db, "reality", configuration=stage_config,
                         outputs={"reality_run_id": result["run_id"]})
            st.success(f"Saved {fixture}: {result['run_id']}")
    drafts = st.session_state.setdefault("reality_drafts", {})
    draft = deepcopy(drafts.get(db) or default_draft())
    version = st.session_state.setdefault("reality_draft_versions", {}).get(db, 0)
    prefix = f"generation:{db}:{version}:"
    def key(name):
        return prefix + name

    if st.button("Reset to defaults", key=key("reset")):
        load_draft(db, default_draft())
        st.rerun()

    exercise = st.radio("Generation mode", [True, False], format_func=lambda x:
                       "Controlled allergy exercise" if x else "Configurable population",
                       index=0 if draft["exercise"] else 1, key=key("exercise"))
    if exercise:
        st.info("One susceptibility per patient, one order and administration per encounter. Outcomes cycle: allergic reaction, nonallergic reaction, then no reaction. These are synthetic mechanism tests.")
    draft["exercise"] = exercise
    draft["name"] = st.text_input("Dataset name", draft["name"], max_chars=120, key=key("name"))
    left, right = st.columns(2)
    draft["count"] = int(left.number_input("Patients", min_value=1, max_value=max(1000, draft["count"]),
                                           value=draft["count"], step=1, key=key("count")))
    original_cutoff = datetime.fromisoformat(draft["cutoff"])
    day = right.date_input("History cutoff", original_cutoff.date(), key=key("day"))
    if day != original_cutoff.date():
        draft["cutoff"] = day.isoformat()
    elif original_cutoff.time() != datetime.min.time():
        st.caption(f"Preserving loaded cutoff time {original_cutoff.time()}. Changing the date resets time to midnight.")
    lock = st.checkbox("Use fixed medication/allergy seed", value=draft["seed"] is not None, key=key("lock"))
    if lock:
        draft["seed"] = int(st.number_input("Medication/allergy seed", value=draft["seed"] if draft["seed"] is not None else 43,
                                             step=1, key=key("seed")))
    else:
        draft["seed"] = None
    st.caption("This seed does not control all inherited patient/identifier randomness. Save the original snapshot for exact reuse.")

    cfg = deepcopy(draft["config"])
    editor = st.radio("Configuration editor", ["Manual controls", "Advanced JSON"],
                      horizontal=True, key=key("editor"))
    error = None
    if editor == "Advanced JSON":
        raw = st.text_area("Generation configuration JSON", json.dumps(cfg, indent=2),
                           height=400, key=key("json"))
        try:
            candidate = json.loads(raw)
            if not isinstance(candidate, dict):
                raise ValueError("Configuration must be a JSON object")
            draft["config"] = candidate
            cfg = validate_draft(draft)
        except (ValueError, TypeError, KeyError) as exc:
            error = str(exc)
            draft["config"] = deepcopy(drafts.get(db, default_draft())["config"])
    else:
        def integer(label, name, minimum=0, maximum=None):
            val = int(st.number_input(label, min_value=minimum,
                max_value=max(maximum, cfg[name]) if maximum is not None else None,
                value=cfg[name], step=1, key=key(name)))
            cfg[name] = val

        def probability(label, name):
            original = float(cfg[name])*100
            percent = st.number_input(label, min_value=0.0, max_value=100.0,
                value=original, step=1.0, key=key(name))
            if percent != original:
                cfg[name] = percent/100

        def pair(label, name, minimum=0):
            a,b = st.columns(2)
            cfg[name] = [
                int(a.number_input(label + " — minimum", min_value=minimum, value=cfg[name][0],
                                   step=1, key=key(name+":min"))),
                int(b.number_input(label + " — maximum", min_value=minimum, value=cfg[name][1],
                                   step=1, key=key(name+":max")))]

        integer("Encounters per patient", "encounters_per_patient", 1, 30)
        integer("History window (days)", "history_days", 1)
        with st.expander("Generation settings", expanded=not exercise):
            if not exercise:
                st.markdown("**Allergies**")
                probability("Allergy probability (%)", "allergy_probability")
                integer("Maximum allergies per patient", "max_allergies", 0, len(load_allergens()))
                st.markdown("**Medication exposure**")
                pair("Orders per encounter", "orders_per_encounter")
                cfg["allow_repeat_medications"] = st.checkbox("Allow repeat medications", cfg["allow_repeat_medications"], key=key("repeat"))
                probability("Allergen ordering probability (%)", "allergen_order_probability")
                probability("Administration probability (%)", "administration_probability")
                st.markdown("**Reaction generation**")
                probability("Allergic reaction probability (%)", "reaction_probability")
                probability("Nonallergic reaction probability (%)", "nonallergic_probability")
            else:
                st.caption("Probability controls overridden by the controlled exercise are hidden. Values are retained for configurable mode.")
            probability("Self-administration probability (%)", "self_administration_probability")
            integer("Outcome observation window (hours)", "observation_hours", 1)
            pair("Reaction duration (minutes)", "resolution_minutes", 1)
        draft["config"] = cfg
        try:
            cfg = validate_draft(draft)
        except (ValueError, TypeError, KeyError) as exc:
            error = str(exc)
    # Keep a valid schema even when an advanced edit is incomplete; preserve
    # invalid manual inputs so the user can correct them.
    if editor == "Advanced JSON" and not error:
        draft["config"] = cfg
    drafts[db] = deepcopy(draft)
    if error:
        st.warning(error)
    else:
        st.markdown("**Population preview**")
        preview = population_preview(draft["count"], cfg, exercise)
        st.dataframe(pd.DataFrame(list(preview.items()), columns=["Entity", "Expected"]),
                     hide_index=True, use_container_width=True)
        if exercise and cfg["encounters_per_patient"] % 3:
            st.caption("The final three-encounter cycle will be incomplete.")
        if exercise:
            st.caption("Expected controlled counts are conditional on successful generation, not measured results.")
    if st.button("Generate and persist", type="primary", disabled=bool(error), key=key("generate")):
        stage_config = {"mode": "population", "draft": draft, "validated_config": cfg}
        if not can_execute(db, "reality", stage_config):
            return
        with st.spinner("Generating synthetic reality"):
            snapshot = generate(draft["count"], draft["seed"], exercise, as_of=draft["cutoff"],
                                config_overrides=cfg)
            result = persist_snapshot(snapshot, db)
            activate(db, result["run_id"])
            st.session_state.setdefault("reality_last_generation", {})[db] = result["run_id"]
            note_attempt(db, "reality", configuration=stage_config,
                         outputs={"reality_run_id": result["run_id"]})
            if draft["name"].strip():
                try:
                    save_dataset_name(db, result["run_id"], draft["name"])
                except Exception as exc:
                    st.warning(f"Reality saved, but dataset name could not be saved: {exc}")
    last = st.session_state.setdefault("reality_last_generation", {}).get(db)
    if last and any(r["run_id"] == last for r in dataset_registry(db)):
        st.success(f"Persisted generation run {last}")
        counts = run_counts(db, last)
        st.dataframe(pd.DataFrame(list(counts.items()), columns=["Entity", "Count"]),
                     hide_index=True, use_container_width=True)
        st.download_button("Download raw reality JSON", json_bytes(export_snapshot(last, db)),
                           file_name=f'{last.replace(":", "-")}.json', mime="application/json")


def explorer_page(db, rows):
    st.subheader("Explore reality")
    run = choose_dataset(db, rows, "explore")
    if not run:
        return
    patients = entity_frame(db, run, "patients")
    if patients.empty:
        st.info("No patients in this run.")
        return
    counts = run_counts(db, run)
    for keys in (("patients", "encounters", "patient_allergies"),
                 ("medication_orders", "medication_administrations", "medication_outcomes")):
        for col, key in zip(st.columns(3), keys):
            col.metric({"patient_allergies": "Susceptibilities", "medication_orders": "Orders",
                        "medication_administrations": "Administrations",
                        "medication_outcomes": "Outcomes"}.get(key, key.capitalize()), counts[key])
    outcomes = entity_frame(db, run, "medication_outcomes")
    st.subheader("Population exposure outcomes")
    if not outcomes.empty:
        labels = {"allergic_reaction": "Allergic reaction",
                  "nonallergic_reaction": "Nonallergic reaction",
                  "no_reaction": "No reaction within window"}
        totals = outcomes.outcome_type.value_counts().rename(index=labels)
        st.bar_chart(totals)
    else:
        st.info("No administrations with outcomes in this population.")
    encounters_all = entity_frame(db, run, "encounters")
    allergies_all = entity_frame(db, run, "patient_allergies")
    allergens = entity_frame(db, run, "allergens")
    allergy_names = dict(zip(allergens.allergen_id, allergens.substance))
    inventory = patients[["patient_id", "patient_name"]].copy()
    inventory["Encounters"] = inventory.patient_id.map(encounters_all.groupby("patient_id").size()).fillna(0).astype(int)
    names_by_patient = allergies_all.assign(substance=allergies_all.allergen_id.map(allergy_names)).groupby("patient_id").substance.agg(", ".join)
    inventory["Susceptibility"] = inventory.patient_id.map(names_by_patient).fillna("None generated")
    with st.expander("Patient inventory", expanded=True):
        table(inventory, "patient_inventory", "inventory_csv")
    names = dict(zip(patients.patient_id, patients.patient_name))
    patient = st.selectbox("Patient", list(names),
                           format_func=lambda x: f"{names[x]} · {x}", key=f"patient_{run}")
    with st.expander("Patient demographics"):
        st.json(patients.loc[patients.patient_id == patient].iloc[0].drop("run_id").to_dict())
    allergies = entity_frame(db, run, "patient_allergies", patient_id=patient)
    st.subheader("Underlying susceptibility")
    if not allergies.empty:
        refs = entity_frame(db, run, "allergens")[["allergen_id", "substance"]]
        allergies = allergies.merge(refs, on="allergen_id", how="left")
    table(allergies, "patient_allergies", "allergy_csv")
    st.subheader("Longitudinal exposure history")
    history = entity_frame(db, run, "exposure_history", patient_id=patient)
    if history.empty:
        st.info("No medication administrations for this patient.")
    for item in history.sort_values("administered_at").itertuples():
        with st.container(border=True):
            st.caption(f"{item.administered_at} · {item.administration_actor_type} administration")
            st.write(f"**{item.ingredient_name}** · {item.dose:g} {item.dose_unit}")
            if item.outcome_type == "no_reaction":
                st.write("No reaction within modeled observation window")
            else:
                st.write(f"{item.reaction_name} · {item.reaction_severity} · {item.outcome_type.replace('_', ' ')}")
            st.caption(f"Observation: {item.observation_start_at} to {item.observation_end_at}")
    with st.expander("Exposure history table"):
        table(history, "exposure_history", "history_csv")
    encounters = entity_frame(db, run, "encounters", patient_id=patient).sort_values("admit_datetime")
    st.subheader("Encounters")
    table(encounters, "encounters", "encounters_csv")
    if encounters.empty:
        return
    enc_labels = {row.encounter_id: f"{row.admit_datetime} · {row.hospital_service} · {row.encounter_id}"
                  for row in encounters.itertuples()}
    chosen = st.selectbox("Encounter details", list(enc_labels), format_func=enc_labels.get,
                          key=f"encounter_{run}_{patient}")
    orders = entity_frame(db, run, "medication_orders", patient_id=patient, encounter_id=chosen)
    admins = entity_frame(db, run, "medication_administrations", patient_id=patient, encounter_id=chosen)
    reactions = entity_frame(db, run, "allergic_reactions", patient_id=patient)
    outcomes = entity_frame(db, run, "medication_outcomes", patient_id=patient)
    # Attribute post-discharge reactions by their originating administration,
    # not by reaction.encounter_id, which may correctly be NULL.
    ids = set(admins.administration_id)
    reactions = reactions[reactions.administration_id.isin(ids)]
    outcomes = outcomes[outcomes.administration_id.isin(ids)]
    tabs = st.tabs(["Orders", "Administrations", "Allergic reactions", "Outcomes"])
    for tab, frame, label in zip(tabs, [orders, admins, reactions, outcomes],
                                 ["orders", "administrations", "allergic_reactions", "outcomes"]):
        with tab:
            table(frame, label, f"enc_{label}")



def datasets_page(db, rows):
    st.subheader("Saved realities")
    if rows:
        registry = pd.DataFrame([{"Dataset": dataset_name(r), "Patients": r["patient_count"],
            "Imported": r["imported_at"], "Mode": "Controlled" if r["exercise_reactions"] else "Configurable",
            "Seed": r["seed"], "ID": r["run_id"][:8]} for r in rows])
        table(registry, "reality_datasets", "registry_csv")
        run = choose_dataset(db, rows, "datasets")
        row = next(r for r in rows if r["run_id"] == run)
        snapshot = export_snapshot(run, db)
        with st.form("rename:"+db+run):
            name = st.text_input("Dataset name", value=row["display_name"] or "", max_chars=120,
                                 placeholder=dataset_name(row))
            if st.form_submit_button("Save name"):
                save_dataset_name(db, run, name)
                st.rerun()
        docs, variants = related_runs(db, run)
        st.caption(f"{len(docs)} related documentation runs · {len(variants)} related attachments")
        if snapshot["generation"].get("fixture_id"):
            st.caption("Recreate this controlled history using the fixture selector in Generate.")
        elif st.button("Load configuration into Generate"):
            load_draft(db, draft_from_snapshot(snapshot, dataset_name(row)))
            st.session_state["reality_requested_view"] = "Generate"
            st.rerun()
        with st.expander("Generation configuration and provenance"):
            st.json(snapshot["generation"])
            st.write(f"Run ID: {run}")
            st.write(f"SHA-256: {row['snapshot_sha256']}")
        st.download_button("Export original reality JSON", json_bytes(snapshot),
                           file_name=f'{run.replace(":", "-")}.json', mime="application/json")
    else:
        st.info("No saved realities.")
    with st.expander("Import existing raw reality", expanded=not rows):
        upload = st.file_uploader("Longitudinal JSON snapshot", type=["json"], key="reality_import")
        name = st.text_input("Imported dataset name", max_chars=120, key="reality_import_name")
        if st.button("Import snapshot", disabled=upload is None):
            result = persist_snapshot(json.loads(upload.getvalue()), db)
            activate(db, result["run_id"])
            if name.strip():
                try:
                    save_dataset_name(db, result["run_id"], name)
                except Exception as exc:
                    st.warning(f"Reality imported, but name could not be saved: {exc}")
                    return
            st.session_state["reality_import_result"] = (db, result["run_id"])
            st.rerun()
        imported = st.session_state.get("reality_import_result")
        if imported and imported[0] == db:
            st.success(f"Selected imported reality {imported[1]}")


def reality_page(db):
    st.header("Reality")
    st.caption("Generate, inspect and preserve the synthetic world independently of its clinical documentation.")
    requested = st.session_state.pop("reality_requested_view", None)
    if requested:
        st.session_state["reality_view"] = requested
    view = st.radio("Reality workspace", ["Generate", "Explore", "Datasets"],
                    horizontal=True, key="reality_view")
    if view == "Generate":
        generate_page(db)
    elif view == "Explore":
        explorer_page(db, dataset_registry(db))
    else:
        datasets_page(db, dataset_registry(db))
