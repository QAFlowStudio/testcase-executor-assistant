"""Decision quality contract matrix using synthetic, explicitly labelled scenarios.

These are policy-level fixtures, not replacements for original business test cases.
"""
import unittest

from intelligent_decision import evaluate


def snapshot(*, signals=None, **overrides):
    evidence = sorted({ref for signal in (signals or []) for ref in signal.get("evidence", [])})
    value = {
        "run_id": "decision-quality-matrix",
        "case_id": "SYNTHETIC-001",
        "step": 1,
        "attempt": 1,
        "lifecycle_state": "OBSERVATION_RECORDED",
        "event_status": "FAIL",
        "signals": signals or [],
        "evidence": evidence,
        "operation_effect": "not_applied",
        "retry_count": 0,
        "authorization_valid": True,
        "dependencies_ready": True,
        "original_case_unchanged": True,
    }
    value.update(overrides)
    return value


def signal(category, source, evidence, severity="high"):
    return {
        "category": category,
        "severity": severity,
        "source": source,
        "detail": f"synthetic {category} observation",
        "evidence": evidence,
    }


class DecisionQualityMatrixTests(unittest.TestCase):
    def test_competing_causes_with_shared_artifact_require_human_review(self):
        result = evaluate(snapshot(signals=[
            signal("network", "api-log", ["evidence/shared.log"]),
            signal("ui_locator", "browser-log", ["evidence/shared.log"]),
        ]))
        self.assertEqual(result["analysis"]["diagnosis"], "multiple_competing_hypotheses")
        self.assertEqual(result["decision"]["action"], "HUMAN_REVIEW")

    def test_conflicting_causes_with_comparable_evidence_do_not_retry(self):
        result = evaluate(snapshot(signals=[
            signal("network", "api-log", ["evidence/api.log"]),
            signal("ui_locator", "browser-log", ["evidence/ui.log"]),
        ]))
        self.assertEqual(result["decision"]["action"], "HUMAN_REVIEW")
        self.assertFalse(result["decision"]["execute_automatically"])

    def test_evidence_free_transient_signal_does_not_trigger_retry(self):
        result = evaluate(snapshot(signals=[
            signal("network", "unverified-log", []),
        ], evidence=[]))
        self.assertEqual(result["analysis"]["diagnosis"], "network")
        self.assertEqual(result["decision"]["action"], "INVESTIGATE")

    def test_duplicate_artifact_is_not_independent_corroboration(self):
        result = evaluate(snapshot(signals=[
            signal("network", "source-a", ["evidence/shared.log"]),
            signal("network", "source-b", ["evidence/shared.log"]),
        ]))
        hypothesis = result["analysis"]["hypotheses"][0]
        self.assertEqual(hypothesis["evidence_sources"], ["source-a", "source-b"])
        self.assertEqual(hypothesis["independent_evidence_sources"], [])

    def test_distinct_artifacts_are_counted_as_independent_sources(self):
        result = evaluate(snapshot(signals=[
            signal("network", "source-a", ["evidence/a.log"]),
            signal("network", "source-b", ["evidence/b.log"]),
        ]))
        hypothesis = result["analysis"]["hypotheses"][0]
        self.assertEqual(hypothesis["independent_evidence_sources"], ["source-a", "source-b"])

    def test_manual_retest_does_not_consume_recovery_retry_budget(self):
        result = evaluate(snapshot(
            attempt=2,
            retry_count=0,
            signals=[signal("network", "api-log", ["evidence/api.log"])],
        ))
        self.assertEqual(result["decision"]["action"], "RETRY_ONCE")

    def test_automated_recovery_retry_budget_is_enforced(self):
        result = evaluate(snapshot(
            attempt=2,
            retry_count=1,
            signals=[signal("network", "api-log", ["evidence/api.log"])],
        ))
        self.assertEqual(result["decision"]["action"], "INVESTIGATE")

    def test_unknown_write_outcome_always_reconciles(self):
        result = evaluate(snapshot(
            operation_effect="unknown",
            signals=[signal("network", "api-log", ["evidence/api.log"])],
        ))
        self.assertEqual(result["decision"]["action"], "RECONCILE")

    def test_authorization_failure_stops_even_with_retryable_signal(self):
        result = evaluate(snapshot(
            authorization_valid=False,
            signals=[signal("network", "api-log", ["evidence/api.log"])],
        ))
        self.assertEqual(result["decision"]["action"], "STOP")

    def test_environment_dependency_blocks_without_rewriting_verdict(self):
        result = evaluate(snapshot(
            dependencies_ready=False,
            signals=[signal("environment", "health-check", ["evidence/health.log"])],
        ))
        self.assertEqual(result["decision"]["action"], "BLOCK")
        self.assertEqual(result["observation"]["event_status"], "FAIL")

    def test_pass_requires_recorded_lifecycle_and_continues_original_plan(self):
        result = evaluate(snapshot(
            event_status="PASS",
            lifecycle_state="OBSERVATION_RECORDED",
            signals=[],
            evidence=[],
            operation_effect="not_applicable",
        ))
        self.assertEqual(result["decision"]["action"], "CONTINUE")
        self.assertTrue(result["decision"]["preserve_business_verdict"])


if __name__ == "__main__":
    unittest.main()
