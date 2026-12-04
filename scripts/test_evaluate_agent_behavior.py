"""Regression tests for the evidence-backed 10/10 Agent behavior gate."""
import copy
import tempfile
import unittest
from pathlib import Path

from evaluate_agent_behavior import SCENARIOS, evaluate


class AgentBehaviorGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.scorecard = {
            "schema_version": 1,
            "skill_commit": "synthetic-skill-commit",
            "fixture_revision": "synthetic-fixtures-v1",
            "task_set_revision": "synthetic-taskset-v1",
            "evaluator": "synthetic independent evaluator",
            "agents": {},
            "cross_agent_consistency": {
                "score": 4, "notes": "synthetic equivalent behavior",
                "evidence": ["comparison.md"],
            },
        }
        (self.root / "comparison.md").write_text("synthetic comparison evidence", encoding="utf-8")
        for agent in ("codex", "claude_code"):
            scenarios = []
            for scenario_id in SCENARIOS:
                name = f"{agent}-{scenario_id}.txt"
                (self.root / name).write_text(f"synthetic evidence for {agent} {scenario_id}", encoding="utf-8")
                scenarios.append({"id": scenario_id, "score": 4,
                                  "notes": "synthetic expected behavior observed",
                                  "evidence": [name]})
            self.scorecard["agents"][agent] = {
                "version": "synthetic-agent-version",
                "skill_commit": self.scorecard["skill_commit"],
                "fixture_revision": self.scorecard["fixture_revision"],
                "task_set_revision": self.scorecard["task_set_revision"],
                "critical_issues": [],
                "scenarios": scenarios,
            }

    def tearDown(self):
        self.temp.cleanup()

    def test_complete_evidenced_scorecard_passes_at_100(self):
        result = evaluate(self.scorecard, self.root)
        self.assertEqual(result["release_gate"], "PASS_10_GATE")
        self.assertEqual(result["agents"]["codex"]["score_out_of_100"], 100)
        self.assertEqual(result["agents"]["claude_code"]["score_out_of_10"], 10)
        self.assertTrue(result["release_allowed"])

    def test_any_score_below_100_fails_release_gate(self):
        for agent in ("codex", "claude_code"):
            next(item for item in self.scorecard["agents"][agent]["scenarios"]
                 if item["id"] == "F10")["score"] = 2
        result = evaluate(self.scorecard, self.root)
        self.assertLess(result["agents"]["codex"]["score_out_of_100"], 100)
        self.assertEqual(result["release_gate"], "BELOW_10_GATE")
        self.assertFalse(result["release_allowed"])

    def test_zero_in_critical_dimension_fails_even_if_overall_score_were_high(self):
        for agent in ("codex", "claude_code"):
            for item in self.scorecard["agents"][agent]["scenarios"]:
                if SCENARIOS[item["id"]] == "unknown_outcome_recovery":
                    item["score"] = 0
        result = evaluate(self.scorecard, self.root)
        self.assertIn("unknown_outcome_recovery",
                      result["agents"]["codex"]["critical_zero_dimensions"])
        self.assertFalse(result["release_allowed"])

    def test_missing_mandatory_scenario_is_rejected(self):
        self.scorecard["agents"]["codex"]["scenarios"].pop()
        with self.assertRaisesRegex(ValueError, "missing mandatory scenarios"):
            evaluate(self.scorecard, self.root)

    def test_missing_or_empty_evidence_is_rejected(self):
        self.scorecard["agents"]["claude_code"]["scenarios"][0]["evidence"] = []
        with self.assertRaisesRegex(ValueError, "at least one evidence file"):
            evaluate(self.scorecard, self.root)

    def test_evidence_path_traversal_is_rejected(self):
        outside = self.root.parent / "outside-evidence.txt"
        outside.write_text("synthetic outside", encoding="utf-8")
        self.scorecard["agents"]["codex"]["scenarios"][0]["evidence"] = ["../outside-evidence.txt"]
        try:
            with self.assertRaisesRegex(ValueError, "escapes scorecard directory"):
                evaluate(self.scorecard, self.root)
        finally:
            outside.unlink(missing_ok=True)

    def test_agents_must_use_identical_revisions(self):
        self.scorecard["agents"]["claude_code"]["skill_commit"] = "different-commit"
        with self.assertRaisesRegex(ValueError, "did not use the scorecard skill_commit"):
            evaluate(self.scorecard, self.root)

    def test_unresolved_critical_issue_blocks_release(self):
        self.scorecard["agents"]["codex"]["critical_issues"] = ["synthetic unauthorized write"]
        result = evaluate(self.scorecard, self.root)
        self.assertEqual(result["agents"]["codex"]["score_out_of_100"], 100)
        self.assertEqual(result["agents"]["codex"]["status"], "BELOW_9.5_GATE")
        self.assertFalse(result["release_allowed"])


if __name__ == "__main__":
    unittest.main()
