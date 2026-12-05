from copy import deepcopy
from datetime import datetime
from collections import Counter

import pytest

from hl7_demo.controlled_reality import generate_fixture, fixture_options
from documentation.generators import generate_documentation
from storage_dali import validate_snapshot, persist_snapshot, export_snapshot, canonical_json


@pytest.mark.parametrize("case,allergies,orders,admins,reactions,outcomes", [
    ("R01", 1, 1, 1, 1, {"allergic_reaction": 1}),
    ("R02", 0, 1, 1, 0, {"nonallergic_reaction": 1}),
    ("R03", 1, 2, 2, 1, {"allergic_reaction": 1, "no_reaction": 1}),
    ("R04", 1, 3, 3, 1, {"allergic_reaction": 1, "no_reaction": 2}),
    ("R05", 1, 2, 1, 1, {"allergic_reaction": 1}),
    ("R06", 1, 1, 1, 1, {"allergic_reaction": 1}),
    ("R07", 0, 1, 1, 0, {"no_reaction": 1}),
    ("R08", 2, 2, 2, 2, {"allergic_reaction": 2}),
    ("R09", 1, 2, 2, 1, {"no_reaction": 1, "allergic_reaction": 1}),
    ("R10", 1, 2, 2, 2, {"allergic_reaction": 2}),
])
def test_controlled_fixture_contents(case, allergies, orders, admins, reactions, outcomes):
    data = generate_fixture(case)
    counts = validate_snapshot(data)
    assert counts["patients"] == 1
    assert counts["patient_allergies"] == allergies
    assert counts["medication_orders"] == orders
    assert counts["medication_administrations"] == admins
    assert counts["allergic_reactions"] == reactions
    assert Counter(o["outcome_type"] for o in data["medication_outcomes"]) == outcomes
    assert canonical_json(data) == canonical_json(generate_fixture(case))
    original = deepcopy(data)
    generate_documentation(data)
    assert data == original


def test_catalog_identity_and_distinct_patient_ids():
    assert set(fixture_options()) == {f"R{i:02}" for i in range(1, 11)}
    fixtures = [generate_fixture(case) for case in fixture_options()]
    assert len({x["patients"][0]["patient_id"] for x in fixtures}) == 10
    assert len({x["generation"]["run_id"] for x in fixtures}) == 10
    with pytest.raises(ValueError):
        generate_fixture("unknown")


def test_pre_onset_same_drug_and_persistent_susceptibility():
    data = generate_fixture("R04")
    a = data["patient_allergies"][0]
    admins = data["medication_administrations"]
    assert len({r["medication_id"] for r in admins}) == 1
    dt = datetime.fromisoformat
    assert dt(admins[0]["administered_at"]) < dt(a["onset_at"]) < dt(admins[1]["administered_at"])
    assert a["resolved_at"] is None
    assert data["allergic_reactions"][0]["administration_id"] == admins[1]["administration_id"]
    assert data["medication_outcomes"][2]["outcome_type"] == "no_reaction"
    invalid = deepcopy(data)
    invalid["patient_allergies"][0]["onset_at"] = "2025-01-01 00:00:00"
    with pytest.raises(ValueError, match="Reaction susceptibility mismatch"):
        validate_snapshot(invalid)


def test_prescription_only_does_not_create_outcome():
    data = generate_fixture("R05")
    last = data["medication_orders"][-1]
    assert last["status"] == "active"
    assert not any(a["order_id"] == last["order_id"] for a in data["medication_administrations"])
    assert len(data["medication_outcomes"]) == 1


def test_severe_and_multiple_allergy_cases():
    assert generate_fixture("R06")["allergic_reactions"][0]["severity"] == "severe"
    data = generate_fixture("R08")
    assert {r["allergy_id"] for r in data["allergic_reactions"]} == {
        a["allergy_id"] for a in data["patient_allergies"]
    }


def test_fixture_persistence_and_reimport(tmp_path):
    db = tmp_path / "clinical.duckdb"
    snapshot = generate_fixture("R04")
    result = persist_snapshot(snapshot, db)
    assert export_snapshot(result["run_id"], db) == snapshot
    assert not persist_snapshot(snapshot, db)["imported"]
