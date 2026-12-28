"""Read-only summaries using real manifests in disposable workspaces."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from dali_run_overview import run_label, summarize_run, STAGE_ROWS
from dali_workspaces import (create_workspace, create_run, fork_run, load_run,
                             record_attempt, stage_configurations, STAGES)


class OverviewTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.ws = create_workspace("Sample", root=self.root)
        self.db = Path(self.ws["db_path"])
        self.run = create_run(self.ws, "Control", configuration={"case": "control"})["run_id"]

    def summary(self):
        return summarize_run(load_run(self.ws, self.run),
                             stage_configurations(self.ws, self.run), self.db)

    def test_duplicate_names_use_saved_attachment_case(self):
        def label(key):
            return run_label(self.ws, load_run(self.ws, key))

        self.assertEqual(label(self.run), f"Control · {self.run[:8]}")
        child = fork_run(self.ws, self.run, "Control")["run_id"]
        for key, case in ((self.run, "control"), (child, "missing-reaction")):
            record_attempt(self.ws, key, "attachment", "succeeded",
                           configuration={"attachment": {"case_id": case}},
                           outputs={"attachment_run_id": case})
            self.assertEqual(label(key), f"Control · {case} · {key[:8]}")

    def test_empty(self):
        rows, _, case, warn = self.summary()
        self.assertEqual({stage for stage, _, _ in STAGE_ROWS}, STAGES)
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(row["Saved result"] == "No saved reference" for row in rows))
        self.assertIsNone(case)
        self.assertEqual(run_label(self.ws, load_run(self.ws, self.run)), f"Control · {self.run[:8]}")
        self.assertFalse(warn)
        self.assertFalse(self.db.exists())

    def test_control_fork_and_failed_retry(self):
        self.db.touch()
        for stage, key, value in (("reality", "reality_run_id", "e17e4648"),
                                  ("documentation", "documentation_run_id", "bd49e9d0")):
            record_attempt(self.ws, self.run, stage, "succeeded", outputs={key: value})
        self.run = fork_run(self.ws, self.run, "Control")["run_id"]
        record_attempt(self.ws, self.run, "attachment", "succeeded",
                       configuration={"attachment": {"case_id": "missing-reaction"}},
                       outputs={"attachment_run_id": "5a54a208"})
        record_attempt(self.ws, self.run, "attachment", "failed", error="retry failed")
        def snapshot():
            return {f: f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        before = snapshot()
        rows, declared, attempted, warn = self.summary()
        self.assertEqual(before, snapshot())
        self.assertEqual((declared, attempted, warn), ("control", "missing-reaction", True))
        self.assertEqual([r["Saved result"] for r in rows[:3]],
                         ["Inherited · e17e4648", "Inherited · bd49e9d0", "Completed · 5a54a208"])
        self.assertEqual(rows[2]["Latest attempt"], "Failed")

    def test_blocked_matching_settings(self):
        record_attempt(self.ws, self.run, "attachment", "blocked",
                       configuration={"attachment": {"case_id": "control"}})
        rows, _, _, warn = self.summary()
        self.assertEqual(run_label(self.ws, load_run(self.ws, self.run)), f"Control · {self.run[:8]}")
        self.assertFalse(warn)
        self.assertEqual(rows[2]["Latest attempt"], "Blocked")
        self.assertEqual(rows[2]["Saved result"], "No saved reference")

    def test_missing_files_and_later_stages(self):
        file = self.root / "result.json"
        file.write_text("{}")
        record_attempt(self.ws, self.run, "reality", "succeeded", outputs={"reality_run_id": "r"})
        record_attempt(self.ws, self.run, "transformation", "succeeded",
                       outputs={"transaction_run_id": "tx"}, artifacts=[{"path": str(file)}])
        record_attempt(self.ws, self.run, "hapi", "failed", outputs={"hapi_run_id": "bad"})
        file.unlink()
        rows = self.summary()[0]
        self.assertIn("Database unavailable", rows[0]["Saved result"])
        self.assertIn("tx · Evidence file unavailable", rows[3]["Saved result"])
        self.assertEqual(rows[4]["Saved result"], "No saved reference")
        self.assertFalse(file.exists())

    def test_stage_guidance_uses_saved_outputs(self):
        from dali_navigation import STAGE_VIEWS, DESTINATIONS
        from dali_run_overview import GUIDES, stage_guidance
        self.assertEqual(list(GUIDES), list(STAGE_VIEWS))
        self.assertEqual(set(GUIDES), STAGES - {"export"})
        for key, view in STAGE_VIEWS.items():
            self.assertIn(view, DESTINATIONS["Generate dataset"])
            self.assertIsNone(stage_guidance(key)[2])
        record_attempt(self.ws, self.run, "reality", "succeeded", outputs={"reality_run_id": "r"})
        child = fork_run(self.ws, self.run, "Variant")["run_id"]
        self.assertIn("reuses", stage_guidance("reality", load_run(self.ws, child))[1])
        config = {"attachment": {"case_id": "variant", "description": "Omit reaction detail"}}
        record_attempt(self.ws, child, "attachment", "blocked", configuration=config)
        settings = stage_configurations(self.ws, child)
        self.assertIsNone(stage_guidance("attachment", load_run(self.ws, child), settings)[2])
        record_attempt(self.ws, child, "attachment", "succeeded", outputs={"attachment_run_id": "a"})
        self.assertEqual(stage_guidance("attachment", load_run(self.ws, child), settings)[2],
                         "Omit reaction detail")

    def test_full_manifest_preserves_lineage_and_attempts(self):
        import json
        from dali_workspaces import experiment_manifest
        record_attempt(self.ws, self.run, "documentation", "succeeded",
                       outputs={"documentation_run_id": "docs"})
        child = fork_run(self.ws, self.run, "Variant")["run_id"]
        evidence = self.root / "report.json"
        evidence.write_text('{"payload": "excluded"}')
        record_attempt(self.ws, child, "attachment", "succeeded",
                       configuration={"attachment": {"case_id": "missing-reaction"}},
                       inputs={"documentation_run_id": "docs"},
                       outputs={"attachment_run_id": "saved"}, artifacts=[{"path": str(evidence)}])
        record_attempt(self.ws, child, "attachment", "failed", error="retry")
        run = load_run(self.ws, child)
        settings = stage_configurations(self.ws, child)
        text = experiment_manifest(self.ws, run, settings)
        exported = json.loads(text)
        self.assertEqual({k: exported[k] for k in run}, run)
        self.assertEqual(exported["workspace_name"], "Sample")
        self.assertEqual(exported["parent_run_id"], self.run)
        self.assertEqual(exported["stage_configurations"], settings)
        self.assertEqual(exported["effective_references"],
                         {"documentation_run_id": "docs", "attachment_run_id": "saved"})
        self.assertNotIn("excluded", text)
        self.assertEqual(load_run(self.ws, child), run)
        with self.assertRaises(ValueError):
            experiment_manifest(self.ws, run, {})
