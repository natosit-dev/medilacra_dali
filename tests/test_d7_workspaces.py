"""D.7.1 workspace/run persistence over real DALI datasets."""
from pathlib import Path

import pytest

from dali_workspaces import (
    check_stage_configuration, create_run, create_workspace, fork_run,
    list_runs, list_workspaces, load_run, record_attempt, resolved_ids,
    update_draft,
)


def test_two_runs_share_one_saved_reality_but_not_attachments(tmp_path):
    from hl7_demo.inspect_reality import generate
    from storage_dali import persist_snapshot, export_snapshot
    from documentation.generators import generate_documentation
    from storage_documentation import (
        persist_documentation, persist_attachment, export_attachment,
    )
    from documentation.experiments import preset_config

    home = tmp_path / "workspaces"
    workspace = create_workspace("Allergy study", root=home)
    db = workspace["db_path"]
    reality = generate(3, 43, True, encounters_per_patient=3, as_of="2026-11-30")
    saved_reality = persist_snapshot(reality, db)["run_id"]
    documentation, evidence = generate_documentation(reality)
    saved_docs = persist_documentation(documentation, evidence, db)["run_id"]
    control = preset_config("Control")
    missing = preset_config("Missing reaction")
    attachment_one = persist_attachment(saved_docs, control, db)["run_id"]
    attachment_two = persist_attachment(saved_docs, missing, db)["run_id"]
    assert attachment_one != attachment_two

    sources = {"reality_run_id": saved_reality, "documentation_run_id": saved_docs}
    first = create_run(workspace, "Control", configuration={"case": "control"}, sources=sources)
    second = create_run(workspace, "Missing reaction", configuration={"case": "missing"}, sources=sources)
    for run, config, attachment in (
        (first, control, attachment_one), (second, missing, attachment_two)
    ):
        record_attempt(workspace, run["run_id"], "attachment", "succeeded",
                       configuration={"documentation_run_id": saved_docs, "attachment": config},
                       inputs={"documentation_run_id": saved_docs},
                       outputs={"attachment_run_id": attachment})
    # A genuine retry remains an independent attempt, even if the underlying
    # idempotent content ID is identical.
    repeat = record_attempt(
        workspace, first["run_id"], "attachment", "succeeded",
        configuration={"documentation_run_id": saved_docs, "attachment": control},
        inputs={"documentation_run_id": saved_docs},
        outputs={"attachment_run_id": attachment_one},
    )
    assert repeat["attempt_id"]

    reopened = list_workspaces(home)[0]
    assert reopened["workspace_id"] == workspace["workspace_id"]
    saved = {r["name"]: r for r in list_runs(reopened)}
    assert len(saved["Control"]["attempts"]) == 2
    assert saved["Control"]["attempts"][0]["attempt_id"] != repeat["attempt_id"]
    assert len(saved["Missing reaction"]["attempts"]) == 1
    assert saved["Control"]["configuration"] != saved["Missing reaction"]["configuration"]
    assert resolved_ids(saved["Control"])["reality_run_id"] == saved_reality
    assert resolved_ids(saved["Missing reaction"])["reality_run_id"] == saved_reality
    assert resolved_ids(saved["Control"])["attachment_run_id"] == attachment_one
    assert resolved_ids(saved["Missing reaction"])["attachment_run_id"] == attachment_two
    assert export_snapshot(saved_reality, db) == reality
    assert export_attachment(attachment_one, db)[0] != export_attachment(attachment_two, db)[0]

    # Manifests contain references and snapshots, not duplicated clinical rows.
    assert not list((Path(workspace["directory"]) / "runs").rglob("*.duckdb"))


def test_fork_freezes_executed_settings_and_retains_old_attempts(tmp_path):
    workspace = create_workspace("Research", root=tmp_path)
    run = create_run(workspace, "Draft", configuration={"seed": 43},
                     sources={"reality_run_id": "saved-reality-01"})
    edited = update_draft(workspace, run["run_id"], {"seed": 99})
    assert edited["configuration"] == {"seed": 99}
    check_stage_configuration(workspace, run["run_id"], "attachment", {"policy": "control"})
    attempt = record_attempt(workspace, run["run_id"], "attachment", "failed",
                             configuration={"policy": "control"},
                             inputs={"reality_run_id": "saved-reality-01"},
                             error="synthetic test failure")
    with pytest.raises(ValueError, match="fork"):
        update_draft(workspace, run["run_id"], {"seed": 43})
    with pytest.raises(ValueError, match="fork"):
        check_stage_configuration(workspace, run["run_id"], "attachment", {"policy": "missing"})
    with pytest.raises(ValueError, match="fork"):
        record_attempt(workspace, run["run_id"], "attachment", "succeeded",
                       configuration={"policy": "missing"})
    fork = fork_run(workspace, run["run_id"], "Alternative",
                    configuration={"seed": 7, "policy": "missing"})
    assert fork["parent_run_id"] == run["run_id"]
    assert fork["configuration"] == {"seed": 7, "policy": "missing"}
    assert fork["sources"]["reality_run_id"] == "saved-reality-01"
    assert fork["attempts"] == []
    original = load_run(workspace, run["run_id"])
    assert original["attempts"] == [attempt]


def test_existing_database_registration_never_moves_or_overwrites(tmp_path):
    home = tmp_path / "workspaces"
    old = tmp_path / "existing" / "historical.duckdb"
    old.parent.mkdir()
    old.write_bytes(b"unaltered-legacy")
    ws = create_workspace("Recovered", root=home, existing_db=old,
                          evidence_roots=[tmp_path / "evidence-A", tmp_path / "evidence-B"])
    assert ws["legacy"] is True
    assert ws["db_path"] == str(old)
    assert len(ws["evidence_roots"]) == 2
    assert old.read_bytes() == b"unaltered-legacy"
    assert not (Path(ws["directory"]) / "dali.duckdb").exists()
    assert list_workspaces(home)[0]["db_path"] == str(old)
    with pytest.raises(ValueError, match="existing DuckDB"):
        create_workspace("Broken", root=home, existing_db=tmp_path / "absent.duckdb")
    assert len(list_workspaces(home)) == 1


def test_artifact_digest_and_restart_verification(tmp_path):
    ws = create_workspace("Evidence", root=tmp_path)
    run = create_run(ws, "Saved outputs")
    file = tmp_path / "result.json"
    file.write_text('{"status":"saved"}', encoding="utf-8")
    attempt = record_attempt(ws, run["run_id"], "transformation", "succeeded",
                             configuration={"policy": "workflow"},
                             outputs={"transaction_run_id": "tx-001"},
                             artifacts=[{"path": str(file)}])
    assert len(attempt["artifacts"][0]["sha256"]) == 64
    assert load_run(ws, run["run_id"])["attempts"][0]["artifacts"] == attempt["artifacts"]
    with pytest.raises(ValueError, match="checksum mismatch"):
        record_attempt(ws, run["run_id"], "transformation", "succeeded",
                       configuration={"policy": "workflow"},
                       artifacts=[{"path": str(file), "sha256": "0" * 64}])
    assert len(load_run(ws, run["run_id"])["attempts"]) == 1
    config_path = Path(ws["directory"]) / "runs" / run["run_id"] / "stage-config" / "transformation.json"
    config_path.write_text('{"policy":"strict"}', encoding="utf-8")
    with pytest.raises(ValueError, match="checksum mismatch"):
        load_run(ws, run["run_id"])
