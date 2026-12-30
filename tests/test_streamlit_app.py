"""Optional UI smoke tests; install requirements-ui.txt to run."""
from pathlib import Path
import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest
from dataset_registry import dataset_registry

APP = Path(__file__).resolve().parents[1] / "medi_lacra_app.py"


def launch(tmp_path, monkeypatch):
    db = tmp_path / "dali.duckdb"
    monkeypatch.setenv("MEDILACRA_DB_PATH", str(db))
    monkeypatch.setenv("MEDILACRA_WORKSPACES_HOME", str(tmp_path / "named"))
    return AppTest.from_file(str(APP), default_timeout=30).run(), db


def category(app, name, view=None):
    from dali_navigation import locate_view
    destination, label = locate_view(name, view, "Utilities" if name == "Utilities" else None)
    app.radio(key="d7_destination").set_value(destination).run()
    app.selectbox(key="d7_view:" + destination).set_value(label).run()
    assert not app.exception and not app.error


def click(app, label):
    next(b for b in app.button if b.label == label).click().run()
    assert not app.exception and not app.error


def test_workbench_navigation(tmp_path, monkeypatch):
    app, _ = launch(tmp_path, monkeypatch)
    assert not app.exception and not app.error
    for name, view in (("Reality", "Explore"), ("Reality", "Datasets"),
                       ("Utilities", "SQL Viewer"), ("Utilities", "Reference Data"),
                       ("Utilities", "Inspection"),
                       ("Clinical Workflow", "Generate"), ("Experiments", "Configure"),
                       ("Experiments", "Compare"), ("Reality", "Generate")):
        category(app, name, view)


def test_generate_and_explore(tmp_path, monkeypatch):
    app, db = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    assert any("Persisted generation run" in s.value for s in app.success)
    first = dataset_registry(db)[0]
    assert first["display_name"] == "Allergy exercise"
    category(app, "Reality", "Explore")
    assert any(m.label == "Patients" and m.value == "3" for m in app.metric)
    category(app, "Reality", "Datasets")
    click(app, "Load configuration into Generate")
    assert app.selectbox(key="d7_view:Generate dataset").value == "Synthetic reality"
    assert next(w for w in app.text_input if w.label == "Dataset name").value == "Allergy exercise — repeat"
    click(app, "Generate and persist")
    second = dataset_registry(db)[0]
    assert second["run_id"] != first["run_id"]
    category(app, "Reality", "Explore")
    assert next(w for w in app.selectbox if w.label == "Reality dataset").value == second["run_id"]
    category(app, "Utilities", "Reference Data")
    category(app, "Utilities", "SQL Viewer")
    click(app, "Run query")


def test_documentation_attachment_workbench(tmp_path, monkeypatch):
    app, _ = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    category(app, "Clinical Workflow", "Generate")
    click(app, "Generate and persist documentation")
    assert any("Persisted documentation run" in s.value for s in app.success)
    category(app, "Experiments", "Configure")
    click(app, "Preview experiment")
    click(app, "Apply approved experiment")
    assert any("Persisted attachment run" in s.value for s in app.success)
    category(app, "Experiments", "Compare")
    assert any("Control:" in s.value for s in app.success)
    assert [t.label for t in app.tabs] == ["Clinical comparison", "Structured differences"]
    category(app, "Experiments", "Datasets")
    click(app, "Prepare experiment packages")
    assert app.session_state["prepared_experiment_packages"][1][:2] == b"PK"
    click(app, "Load configuration into Configure")
    assert app.selectbox(key="d7_view:Generate dataset").value == "Experimental attachments"


def test_generation_manual_and_json_controls(tmp_path, monkeypatch):
    app, _ = launch(tmp_path, monkeypatch)
    mode = next(w for w in app.radio if w.label == "Generation mode")
    mode.set_value(False).run()
    assert not app.exception and not app.error
    assert any(w.label == "Allergy probability (%)" for w in app.number_input)
    next(w for w in app.number_input if w.label == "Allergy probability (%)").set_value(35.0).run()
    next(w for w in app.radio if w.label == "Configuration editor").set_value("Advanced JSON").run()
    import json
    raw = next(w for w in app.text_area if w.label == "Generation configuration JSON")
    cfg = json.loads(raw.value)
    assert cfg["allergy_probability"] == 0.35
    cfg["encounters_per_patient"] = 4
    raw.set_value(json.dumps(cfg)).run()
    assert not app.exception and not app.error
    next(w for w in app.radio if w.label == "Configuration editor").set_value("Manual controls").run()
    assert next(w for w in app.number_input if w.label == "Encounters per patient").value == 4
    click(app, "Reset to defaults")
    assert next(w for w in app.number_input if w.label == "Encounters per patient").value == 3


def test_clinical_workflow_context_and_packages(tmp_path, monkeypatch):
    from clinical_registry import clinical_registry
    app, db = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    reality = dataset_registry(db)[0]["run_id"]
    category(app, "Clinical Workflow", "Generate")
    assert next(w for w in app.text_input if w.label == "Clinical dataset name").value == "Allergy exercise · Clinical"
    click(app, "Generate and persist documentation")
    row = clinical_registry(db, reality)[0]
    assert row["record_count"] == 45
    assert row["display_name"] == "Allergy exercise · Clinical"
    category(app, "Clinical Workflow", "Chart Review")
    assert [tab.label for tab in app.tabs] == ["Clinical history", "Structured data"]
    category(app, "Clinical Workflow", "Datasets")
    click(app, "Prepare dataset packages")
    # Download controls are rendered after preparation; archive content is tested separately.
    assert app.session_state["prepared_clinical_packages"][1][:2] == b"PK"
    category(app, "Reality", "Generate")
    click(app, "Generate and persist")
    new_reality = dataset_registry(db)[0]["run_id"]
    assert new_reality != reality
    category(app, "Clinical Workflow", "Chart Review")
    assert not app.tabs
    assert any("No clinical dataset for this reality" in x.value for x in app.info)


def test_generation_selects_v2_with_legacy_run_present(tmp_path, monkeypatch):
    from clinical_registry import clinical_registry, clinical_label
    from storage_dali import export_snapshot
    from storage_documentation import persist_documentation, export_documentation
    from documentation import generators
    from documentation.packages import inspect_package

    app, db = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    rid = dataset_registry(db)[0]["run_id"]
    raw = export_snapshot(rid, db)
    with monkeypatch.context() as legacy:
        legacy.setattr(generators, "GENERATOR_VERSION", "1")
        legacy.setattr(generators, "render_note", lambda *args: "Legacy fixture note")
        old, old_ev = generators.generate_documentation(raw)
    persist_documentation(old, old_ev, db)
    category(app, "Clinical Workflow", "Datasets")
    assert next(w for w in app.selectbox if w.label == "Clinical dataset").value == old["documentation_run_id"]
    category(app, "Clinical Workflow", "Generate")
    click(app, "Generate and persist documentation")
    rows = clinical_registry(db, rid)
    versions = {row["generator_version"]: row for row in rows}
    assert set(versions) == {"1", "2"}
    assert " · v1 · " in clinical_label(versions["1"])
    assert " · v2 · " in clinical_label(versions["2"])
    new = versions["2"]["run_id"]
    assert new != old["documentation_run_id"]
    click(app, "Open generated dataset")
    assert app.selectbox(key="d7_view:Generate dataset").value == "Saved clinical datasets"
    assert next(w for w in app.selectbox if w.label == "Clinical dataset").value == new
    click(app, "Prepare dataset packages")
    manifest, baseline, _, evidence = inspect_package(app.session_state["prepared_clinical_packages"][1])
    assert manifest["generator_version"] == evidence["generator_version"] == "2"
    assert baseline["documentation_run_id"] == new
    assert export_documentation(old["documentation_run_id"], db) == (old, old_ev)


def test_experiment_preset_selection_and_preview_guard(tmp_path, monkeypatch):
    from experiment_registry import experiment_registry
    from storage_documentation import export_attachment

    app, db = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    category(app, "Clinical Workflow", "Generate")
    click(app, "Generate and persist documentation")
    category(app, "Experiments", "Configure")
    assert not any(b.label=="Load configuration" for b in app.button)
    assert not any(w.label=="Default attachment" for w in app.selectbox)

    def preset(name):
        next(w for w in app.selectbox if w.label=="Configuration").set_value(name).run()
        assert not app.exception and not app.error

    preset("Missing outcome")
    assert next(w for w in app.text_input if w.label=="Experiment name").value.endswith(" · Missing outcome")
    click(app, "Preview experiment")
    assert next(m for m in app.metric if m.label=="Experimental records").value=="42"
    assert next(m for m in app.metric if m.label=="Changed records").value=="6"
    assert not experiment_registry(db)

    # Switching presets must discard the previous preview, not just change its label.
    preset("Missing reaction")
    assert not any(b.label=="Apply approved experiment" for b in app.button)
    assert next(w for w in app.text_input if w.label=="Experiment name").value.endswith(" · Missing reaction")
    click(app, "Preview experiment")
    assert next(m for m in app.metric if m.label=="Experimental records").value=="45"
    assert next(m for m in app.metric if m.label=="Changed records").value=="4"
    click(app, "Apply approved experiment")
    row=experiment_registry(db)[0]
    assert row["display_name"].endswith(" · Missing reaction")
    _,ev=export_attachment(row["run_id"],db)
    assert ev["configuration"]["case_id"]=="missing-reaction"
    assert ev["configuration"]["operations"][0]["field"]=="reaction_details"

    category(app, "Experiments", "Compare")
    patient=next(w for w in app.selectbox if w.label=="Patient")
    assert patient.options[0].endswith("4 changed records")
    assert any("Reaction history: Not recorded" in m.value for m in app.markdown)

    category(app, "Experiments", "Configure")
    preset("Control")
    next(w for w in app.checkbox if w.label=="Edit raw JSON instead of using the operation editor").check().run()
    import json
    raw=next(w for w in app.text_area if w.label=="Attachment configuration JSON")
    cfg=json.loads(raw.value)
    cfg["default_attachment"]="exclude"
    raw.set_value(json.dumps(cfg)).run()
    click(app, "Preview experiment")
    assert next(m for m in app.metric if m.label=="Experimental records").value=="0"
    assert next(b for b in app.button if b.label=="Apply approved experiment").disabled
    next(w for w in app.checkbox if w.label=="I intend to save an empty clinical dataset").check().run()
    click(app, "Apply approved experiment")
    row=experiment_registry(db)[0]
    _,ev=export_attachment(row["run_id"],db)
    assert ev["configuration"]["case_id"]=="custom"
    assert row["record_count"]==0


def test_utilities_sql_examples_and_database_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDILACRA_WORKSPACES_HOME", str(tmp_path / "named"))
    app, db = launch(tmp_path, monkeypatch)
    click(app, "Generate and persist")
    rid=dataset_registry(db)[0]["run_id"]
    category(app, "Utilities", "SQL Viewer")
    example=next(w for w in app.selectbox if w.label=="Example query")
    assert "Dataset inventory" not in example.options
    example.set_value("Patient inventory").run()
    click(app, "Load example query")
    sql=next(w for w in app.text_area if w.label=="SQL")
    assert rid in sql.value and "WHERE run_id" in sql.value
    click(app, "Run query")
    assert len(app.session_state["last_query"][3])==3
    next(w for w in app.text_area if w.label=="SQL").set_value("SELECT 99 AS custom").run()
    click(app, "Run query")
    assert int(app.session_state["last_query"][3].iloc[0,0])==99
    category(app, "Utilities", "Reference Data")
    assert [t.label for t in app.tabs]==["Synthetic reference entities","Terminology bindings"]
    category(app, "Utilities", "Inspection")
    click(app, "Verify selected lineage")
    assert any("Selected lineage verified" in s.value for s in app.success)
    assert app.session_state["utility_lineage_report"][1]["status"]=="verified"
    # D.7.1 replaces free-text DB switching with named workspaces. Verify
    # switching to an empty workspace clears DB-scoped diagnostic state.
    next(w for w in app.text_input if w.label=="Workspace name").set_value("Empty study").run()
    click(app, "Create workspace")
    from dali_workspaces import list_workspaces
    selected = list_workspaces(tmp_path / "named")[0]
    assert next(w for w in app.selectbox if w.label=="Workspace").value == selected["workspace_id"]
    assert not app.exception and not app.error
    assert "last_query" not in app.session_state
    assert "utility_lineage_report" not in app.session_state
    assert not Path(selected["db_path"]).exists()


def test_utilities_complete_lineage(tmp_path, monkeypatch):
    app, db=launch(tmp_path,monkeypatch)
    click(app,"Generate and persist")
    category(app,"Clinical Workflow","Generate")
    click(app,"Generate and persist documentation")
    category(app,"Experiments","Configure")
    click(app,"Preview experiment")
    click(app,"Apply approved experiment")
    category(app,"Utilities","Inspection")
    click(app,"Verify selected lineage")
    report=app.session_state["utility_lineage_report"][1]
    assert [r["kind"] for r in report["lineage"]]==["reality","clinical","experiment"]
    assert len(report["checks"])==3
    category(app,"Utilities","SQL Viewer")
    next(w for w in app.selectbox if w.label=="Example query").set_value("Dataset inventory").run()
    click(app,"Load example query")
    click(app,"Run query")
    assert list(app.session_state["last_query"][3]["runs"])==[1,1,1,2]


def test_d7_named_workspace_and_run_reopen(tmp_path, monkeypatch):
    """D.7.1 integration: persistent selection over real stage outputs."""
    from dali_workspaces import list_workspaces, load_run
    monkeypatch.setenv("MEDILACRA_WORKSPACES_HOME", str(tmp_path / "named"))
    app, legacy_db = launch(tmp_path, monkeypatch)
    assert next(w for w in app.selectbox if w.label == "Workspace").value == "legacy"
    next(w for w in app.text_input if w.label == "Workspace name").set_value("Shared study").run()
    click(app, "Create workspace")
    workspace = list_workspaces(tmp_path / "named")[0]
    assert next(w for w in app.selectbox if w.label == "Workspace").value == workspace["workspace_id"]
    assert not Path(workspace["db_path"]).exists()
    click(app, "Create run")
    run_id = next(w for w in app.selectbox if w.label == "Run").value
    assert run_id != "none"
    click(app, "Generate and persist")
    saved = load_run(workspace, run_id)
    assert len(saved["attempts"]) == 1
    rid = saved["attempts"][0]["outputs"]["reality_run_id"]
    assert rid in {r["run_id"] for r in dataset_registry(workspace["db_path"])}
    assert not legacy_db.exists()

    # Simulate new Streamlit session: run is selectable from persisted JSON.
    restarted = AppTest.from_file(str(APP), default_timeout=30).run()
    ws_widget = next(w for w in restarted.selectbox if w.label == "Workspace")
    assert ws_widget.value == workspace["workspace_id"]
    next(w for w in restarted.selectbox if w.label == "Run").set_value(run_id).run()
    assert restarted.session_state["active_realities"][workspace["db_path"]] == rid
    assert not restarted.exception and not restarted.error


def test_d7_all_approved_routes(tmp_path, monkeypatch):
    """Exercise every unique original view and check the full crosswalk."""
    from dali_navigation import DESTINATIONS, locate_view
    expected = {
        "Reality": {"Generate", "Explore", "Datasets"},
        "Clinical Workflow": {"Generate", "Chart Review", "Datasets"},
        "Experiments": {"Configure", "Compare", "Datasets", "Scenarios"},
        "Transformation": {"Artifacts", "Configuration", "Execute", "Executions",
                           "Clinical context", "Clinical mappings", "Patient transaction", "Local HAPI receiver"},
        "Utilities": {"SQL Viewer", "Reference Data", "Inspection"},
    }
    actual = {target for routes in DESTINATIONS.values() for target in routes.values()}
    assert actual == {(group, view) for group, views in expected.items() for view in views}
    app, db = launch(tmp_path, monkeypatch)
    assert app.radio(key="d7_destination").options == list(DESTINATIONS)
    for destination, views in DESTINATIONS.items():
        app.radio(key="d7_destination").set_value(destination).run()
        assert app.selectbox(key="d7_view:" + destination).options == list(views)
        for label, target in views.items():
            assert locate_view(*target, destination) == (destination, label)
    assert not db.exists()
    assert not app.error and not app.exception


def test_d7_inspection_context_and_run_restore(tmp_path, monkeypatch):
    from dali_workspaces import list_workspaces, load_run, resolved_ids, stage_configurations
    app, _ = launch(tmp_path, monkeypatch)
    next(w for w in app.text_input if w.label == "Workspace name").set_value("Two runs").run()
    click(app, "Create workspace")
    ws = list_workspaces(tmp_path / "named")[0]
    click(app, "Create run")
    parent = next(w for w in app.selectbox if w.label == "Run").value
    click(app, "Generate and persist")
    category(app, "Clinical Workflow", "Generate")
    click(app, "Generate and persist documentation")
    category(app, "Experiments", "Configure")
    click(app, "Preview experiment")
    click(app, "Apply approved experiment")
    first = resolved_ids(load_run(ws, parent))
    next(w for w in app.text_input if w.label == "Run name").set_value("Missing reaction").run()
    click(app, "Fork selected run")
    child = next(w for w in app.selectbox if w.label == "Run").value
    next(w for w in app.selectbox if w.label == "Configuration").set_value("Missing reaction").run()
    click(app, "Preview experiment")
    click(app, "Apply approved experiment")
    second = resolved_ids(load_run(ws, child))
    assert first["attachment_run_id"] != second["attachment_run_id"]
    assert first["reality_run_id"] == second["reality_run_id"]
    assert first["documentation_run_id"] == second["documentation_run_id"]
    assert stage_configurations(ws, parent)["attachment"] != stage_configurations(ws, child)["attachment"]
    # A control draft must not pass as the saved missing-reaction attachment.
    next(w for w in app.selectbox if w.label == "Configuration").set_value("Control").run()
    assert any(t.value == "missing-reaction · " + second["attachment_run_id"][:8] for t in app.text)
    assert any(t.value == "control" for t in app.text)
    click(app, "Preview experiment")
    assert next(b for b in app.button if b.label == "Apply approved experiment").disabled
    assert any("Preview only" in w.value for w in app.warning)
    click(app, "Replace draft with saved settings")
    assert next(w for w in app.selectbox if w.label == "Configuration").value == "Missing reaction"
    click(app, "Preview experiment")
    assert not next(b for b in app.button if b.label == "Apply approved experiment").disabled
    app.selectbox(key="dali_run_choice").set_value(parent).run()
    assert not any(b.label == "Apply approved experiment" for b in app.button)
    assert resolved_ids(load_run(ws, child)) == second
    category(app, "Experiments", "Compare")
    next(w for w in app.selectbox if w.label == "Run").set_value(parent).run()
    experiment = next(w for w in app.selectbox if w.label == "Experiment")
    assert experiment.value == first["attachment_run_id"]
    experiment.set_value(second["attachment_run_id"]).run()
    assert any("Inspection differs from selected run" in w.value for w in app.warning)
    assert resolved_ids(load_run(ws, parent)) == first
    next(w for w in app.selectbox if w.label == "Run").set_value(child).run()
    assert next(w for w in app.selectbox if w.label == "Experiment").value == second["attachment_run_id"]
    next(w for w in app.selectbox if w.label == "Run").set_value(parent).run()
    assert next(w for w in app.selectbox if w.label == "Experiment").value == first["attachment_run_id"]
    assert not any("Inspection differs from selected run" in w.value for w in app.warning)


def test_run_overview_case_difference(tmp_path, monkeypatch):
    from dali_workspaces import create_workspace, create_run, record_attempt
    ws = create_workspace("Overview", root=tmp_path / "named")
    run = create_run(ws, "Control", configuration={"case": "control"})
    record_attempt(ws, run["run_id"], "attachment", "blocked",
                   configuration={"attachment": {"case_id": "missing-reaction"}})
    app, _ = launch(tmp_path, monkeypatch)
    app.selectbox(key="dali_run_choice").set_value(run["run_id"]).run()
    assert not app.exception and not app.error
    assert any("Case names differ" in w.value and "missing-reaction" in w.value for w in app.warning)
    assert any(e.label == "Run summary" for e in app.expander)
    assert any(b.proto.label == "Download full manifest (JSON)" for b in app.get("download_button"))
    evidence = {"Run history and saved references", "Executed stage settings"}
    assert evidence.isdisjoint(e.label for e in app.expander)
    assert "Workspace and run details" in {e.label for e in app.sidebar.expander}
    app.radio(key="d7_destination").set_value("Research evidence").run()
    assert not app.error and not app.exception
    assert evidence <= {e.label for e in app.expander}
    assert any(b.proto.label == "Download full manifest (JSON)" for b in app.get("download_button"))
    assert evidence.isdisjoint(e.label for e in app.sidebar.expander)
    app.selectbox(key="dali_run_choice").set_value("none").run()
    assert evidence.isdisjoint(e.label for e in app.expander)
    assert not any("Case names differ" in w.value for w in app.warning)
    assert not any(b.proto.label == "Download full manifest (JSON)" for b in app.get("download_button"))


def test_stage_navigation_and_virgil_are_read_only(tmp_path, monkeypatch):
    from dali_workspaces import create_workspace, create_run, load_run
    from dali_navigation import STAGE_VIEWS
    from dali_run_overview import GUIDES
    ws = create_workspace("Stages", root=tmp_path / "named")
    key = create_run(ws, "Review")["run_id"]
    before = load_run(ws, key)
    app, _ = launch(tmp_path, monkeypatch)
    app.selectbox(key="dali_run_choice").set_value(key).run()
    selector = "d7_view:Generate dataset"
    assert app.selectbox(key=selector).label == "Stage"
    for stage, label in STAGE_VIEWS.items():
        app.button(key="d7_stage_" + stage).click().run()
        assert not app.exception and not app.error
        assert app.selectbox(key=selector).value == label
        assert any(GUIDES[stage][0] in m.value for m in app.markdown)
        assert any("Virgil" in item.value for item in app.info)
    app.checkbox(key="d7_virgil").uncheck().run()
    app.selectbox(key=selector).set_value("Synthetic reality").run()
    assert not any("Virgil" in item.value for item in app.info)
    assert any(GUIDES["reality"][0] in m.value for m in app.markdown)
    click(app, "Explore population")
    assert app.radio(key="d7_destination").value == "Inspect data"
    assert app.selectbox(key="d7_view:Inspect data").value == "Explore reality"
    app.radio(key="d7_destination").set_value("Generate dataset").run()
    assert not app.checkbox(key="d7_virgil").value
    assert load_run(ws, key) == before
    assert not Path(ws["db_path"]).exists()
