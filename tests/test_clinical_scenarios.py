from copy import deepcopy
import json

import pytest

from documentation.scenarios import (scenario_catalog, prepare, run, stored_report,
    contract_for, configuration_for, preview_registered)
from documentation.expected_contents import verify_contents
from documentation.generators import generate_documentation
from documentation.experiment_packages import import_experiment_package
from hl7_demo.controlled_reality import generate_fixture


CASES = tuple(scenario_catalog())


def test_register_coverage():
    assert len(CASES) == 32
    assert {s.split(".")[0] for s in CASES} == {"C01","C02","C03","C04","C05","C06",
        "C07","C09","C11","C12","C13"}
    assert {s for s in CASES if s.startswith("C06.")} == {f"C06.{i:02}" for i in range(1,16)}


@pytest.mark.parametrize("case_id", CASES)
def test_registered_contents(case_id):
    raw, base, doc, variant, mutation, report = prepare(case_id)
    failures = [r for r in report["results"] if not r["passed"]]
    assert report["passed"], json.dumps(failures, indent=2)
    assert prepare(case_id, reality=raw, baseline=base, doc=doc) == (raw, base, doc, variant, mutation, report)


@pytest.mark.parametrize("defect", ["null", "missing_record", "duplicate", "leaked_code", "leaked_text"])
def test_verifier_detects_information_defects(defect):
    case_id = "C06.10" if defect == "leaked_code" else "C06.08" if defect == "leaked_text" else "C06.07"
    raw, base, doc, variant, mutation, report = prepare(case_id)
    assert report["passed"]
    broken = deepcopy(variant)
    if defect == "null":
        broken["recorded_allergies"][0]["reaction_details"] = None
    elif defect == "missing_record":
        broken["recorded_reactions"].clear()
    elif defect == "duplicate":
        broken["recorded_reactions"].append(deepcopy(broken["recorded_reactions"][0]))
    elif defect == "leaked_code":
        broken["recorded_reactions"][0]["manifestation"]["code"] = "126485001"
    else:
        broken["clinical_notes"][0]["text"] += " Urticaria"
    checked = verify_contents(contract_for(scenario_catalog()[case_id]), raw, base, broken)
    assert not checked["passed"]


def test_matched_uncertainty_profile():
    raw, known, doc, _, _, _ = prepare("C01")
    _, unknown, alternate, _, _, report = prepare("C06.09", reality=raw)
    assert report["passed"]
    def without_identity(row):
        return {k: v for k, v in row.items() if k not in {"documentation_id", "reaction_details", "reaction_uncertainty"}}
    assert without_identity(known["recorded_allergies"][0]) == without_identity(unknown["recorded_allergies"][0])
    for t in ("recorded_conditions", "recorded_reactions"):
        a, b = known[t][0], unknown[t][0]
        assert {k:v for k,v in a.items() if k not in ("documentation_id","administration_documentation_id")} == {
               k:v for k,v in b.items() if k not in ("documentation_id","administration_documentation_id")}
    assert known["recorded_allergies"][0]["reaction_details"]
    assert unknown["recorded_allergies"][0]["reaction_details"] == []


def test_strict_registered_preview():
    raw, base, doc, variant, mutation, report = prepare("C06.07")
    cfg = mutation["configuration"]
    preview = preview_registered("C06.07", raw, base, doc, cfg)
    assert preview["variant"] == variant and preview["scenario_report"] == report
    edited = deepcopy(cfg)
    edited["operations"][0]["expected_matches"] = 2
    with pytest.raises(ValueError, match="edited"):
        preview_registered("C06.07", raw, base, doc, edited)
    wrong = generate_fixture("R02")
    b, d = generate_documentation(wrong, version="3", profile="R02")
    with pytest.raises(ValueError, match="matching"):
        configuration_for(scenario_catalog()["C06.07"], wrong, b, d)


def test_persist_export_restore_and_reverify(tmp_path):
    db = tmp_path / "source.duckdb"
    out = tmp_path / "evidence"
    receipt = run("C06.08", db, out)
    assert receipt["passed"] and all(receipt["imported"].values())
    repeat = run("C06.08", db)
    assert repeat["attachment_run_id"] == receipt["attachment_run_id"]
    assert not any(repeat["imported"].values())
    package = (out / "C06.08" / "research.zip").read_bytes()
    restored = tmp_path / "restored.duckdb"
    imported = import_experiment_package(restored, package)
    assert imported["attachment_run_id"] == receipt["attachment_run_id"]
    report = stored_report("C06.08", restored, receipt["attachment_run_id"])
    assert report == json.loads((out / "C06.08" / "verification.json").read_text())
    with pytest.raises(ValueError, match="fresh"):
        run("C06.08", db, out)


def test_workbench_registered_scenario(tmp_path, monkeypatch):
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    from pathlib import Path
    from experiment_registry import experiment_registry
    db = tmp_path / "ui.duckdb"
    run("C01", db)
    monkeypatch.setenv("MEDILACRA_DB_PATH", str(db))
    app = AppTest.from_file(str(Path(__file__).resolve().parents[1] / "medi_lacra_app.py"), default_timeout=30).run()
    assert app.selectbox(key="dali_workspace_choice").value == "legacy"
    app.radio(key="d7_destination").set_value("Generate dataset").run()
    app.selectbox(key="d7_view:Generate dataset").set_value("Experimental attachments").run()
    next(w for w in app.selectbox if w.label == "Registered scenario").set_value("C06.07").run()
    next(w for w in app.button if w.label == "Load scenario configuration").click().run()
    next(w for w in app.button if w.label == "Preview experiment").click().run()
    assert not app.exception and not app.error
    assert any("Expected contents:" in w.value for w in app.success)
    next(w for w in app.button if w.label == "Apply approved experiment").click().run()
    assert not app.exception and not app.error
    assert len(experiment_registry(db)) == 2
