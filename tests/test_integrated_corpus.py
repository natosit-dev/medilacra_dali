import json
from copy import deepcopy
from pathlib import Path

import pytest

from documentation.scenarios import run, prepare, scenario_catalog, ROOT
from documentation.validate_corpus import artifact_case, validate_corpus
from documentation.scenario_workspace import saved_scenarios
from documentation.scenario_register_doc import render_register
from documentation.expected_contents import evaluate
from documentation.packages import import_package, create_package
from documentation.experiment_packages import import_experiment_package, create_experiment_package
from documentation.chart_ui import narrative_presentation
from experiment_registry import experiment_registry


def test_register_document_matches_source():
    assert (ROOT / "docs/CLINICAL-SCENARIO-REGISTER.md").read_text(encoding="utf-8") == render_register()


def test_saved_scenario_lookup_and_empty_catalog(tmp_path):
    db = tmp_path / "catalog.duckdb"
    found, issues = saved_scenarios(db)
    assert len(found) == 32 and not any(found.values()) and not issues
    receipt = run("C06.09", db)
    found, issues = saved_scenarios(db)
    assert not issues and sum(map(len, found.values())) == 1
    assert found["C06.09"][0]["run_id"] == receipt["attachment_run_id"]
    assert found["C06.09"][0]["documentation_run_id"] == receipt["documentation_run_id"]


def test_scenario_first_navigation(tmp_path, monkeypatch):
    from streamlit.testing.v1 import AppTest
    db = tmp_path / "navigation.duckdb"
    run("C03", db)
    target = run("C06.09", db)
    monkeypatch.setenv("MEDILACRA_DB_PATH", str(db))
    app = AppTest.from_file(str(ROOT / "medi_lacra_app.py"), default_timeout=30).run()
    app.radio(key="d7_destination").set_value("Research evidence").run()
    app.selectbox(key="d7_view:Research evidence").set_value("Scenario catalog").run()
    select = next(w for w in app.selectbox if w.label == "Clinical scenario")
    assert len(select.options) == 32
    select.set_value("C06.09").run()
    next(w for w in app.button if w.label == "Verify saved scenario").click().run()
    assert not app.exception and not app.error
    assert any("Expected contents:" in w.value for w in app.success)
    next(w for w in app.button if w.label == "Open associated comparison").click().run()
    assert not app.exception and not app.error
    assert app.radio(key="d7_destination").value == "Research evidence"
    assert app.selectbox(key="d7_view:Research evidence").value == "Experiment comparison"
    assert next(w for w in app.selectbox if w.label == "Reality dataset").value == target["reality_run_id"]
    assert next(w for w in app.selectbox if w.label == "Clinical dataset").value == target["documentation_run_id"]
    assert next(w for w in app.selectbox if w.label == "Experiment").value == target["attachment_run_id"]
    assert len(experiment_registry(db)) == 2


def test_import_routing_without_writes(tmp_path):
    raw, base, doc, variant, mutation, _ = prepare("C01")
    clinical = create_package(base, "Baseline", reality=raw, evidence=doc, reality_name="Reality")
    experiment = create_experiment_package(variant, "Experiment", baseline=base, reality=raw,
        documentation_evidence=doc, mutation_evidence=mutation)
    db = tmp_path / "wrong.duckdb"
    with pytest.raises(ValueError, match="Experiments > Datasets"):
        import_package(db, experiment)
    with pytest.raises(ValueError, match="Clinical Workflow > Datasets"):
        import_experiment_package(db, clinical)
    with pytest.raises(ValueError, match="cannot restore"):
        import_experiment_package(db, create_experiment_package(variant, "Clinical"))
    assert not db.exists()


def test_display_punctuation_does_not_mutate_canonical_note():
    raw, base, doc, variant, mutation, _ = prepare("C01")
    from documentation.generators import generate_documentation
    old, _ = generate_documentation(raw, version="3", profile="R01-unknown")
    note = old["clinical_notes"][0]
    original = deepcopy(note)
    assert "unknown.." in note["text"]
    assert "unknown.." not in narrative_presentation(note)
    assert note == original


def test_unchanged_selector_cannot_pass_vacuously():
    layers = {"baseline": {"records": []}, "clinical": {"records": []}}
    a = {"layer":"clinical", "entity":"records", "assertion":"unchanged", "selector":{"id":"missing"}}
    assert evaluate(a, layers)[0] is False
    assert evaluate({**a,"selector":{}}, layers)[0] is True


def test_artifact_checks_and_failure_before_restore(tmp_path):
    source = tmp_path / "source"
    receipt = run("C06.07", tmp_path / "original.duckdb", source)
    case = scenario_catalog()["C06.07"]
    folder = source / case["id"]
    assert artifact_case(folder, case, receipt)["report"]["passed"]
    target = tmp_path / "restore.duckdb"
    with pytest.raises(ValueError, match="Unexpected or missing files"):
        validate_corpus(source, target)
    assert not target.exists()
    p = folder / "clinical.zip"
    p.write_bytes(p.read_bytes() + b"x")
    with pytest.raises(ValueError, match="checksum"):
        artifact_case(folder, case, receipt)


def test_sidecar_cannot_replace_independent_contract(tmp_path):
    source = tmp_path / "source"
    receipt = run("C01", tmp_path / "original.duckdb", source)
    folder = source / "C01"
    path = folder / "expected.json"
    obj = json.loads(path.read_text())
    obj["assertions"].pop()
    path.write_text(json.dumps(obj))
    with pytest.raises(ValueError, match="contract"):
        artifact_case(folder, scenario_catalog()["C01"], receipt)
