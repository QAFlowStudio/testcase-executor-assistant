"""Synthetic regression tests for perception -> analysis -> decision."""
import unittest

from intelligent_decision import analyze, decide, evaluate, perceive


def snapshot(**overrides):
    value = {
        "run_id": "synthetic-run", "case_id": "TC-001", "step": 1, "attempt": 1,
        "lifecycle_state": "OBSERVATION_RECORDED", "event_status": "FAIL",
        "signals": [{"category": "network", "severity": "high",
                     "source": "synthetic-http-log", "detail": "request timed out",
                     "evidence": ["evidence/request.log"]}],
        "evidence": ["evidence/request.log"], "operation_effect": "not_applied",
        "retry_count": 0, "authorization_valid": True, "dependencies_ready": True,
        "original_case_unchanged": True,
    }
    value.update(overrides)
    return value


class IntelligentDecisionTests(unittest.TestCase):
    def test_transient_failure_recommends_one_safe_retry(self):
        result = evaluate(snapshot())
        self.assertEqual(result["decision"]["action"], "RETRY_ONCE")
        self.assertFalse(result["decision"]["execute_automatically"])
        self.assertTrue(result["decision"]["preserve_business_verdict"])

    def test_unknown_write_must_reconcile_before_retry(self):
        result = evaluate(snapshot(
            event_status=None, operation_effect="unknown",
            lifecycle_state="OUTCOME_UNKNOWN"))
        self.assertEqual(result["decision"]["action"], "RECONCILE")

    def test_unknown_write_takes_priority_over_network_signal(self):
        result = evaluate(snapshot(operation_effect="unknown"))
        self.assertNotEqual(result["decision"]["action"], "RETRY_ONCE")

    def test_authorization_issue_stops(self):
        result = evaluate(snapshot(authorization_valid=False))
        self.assertEqual(result["decision"]["action"], "STOP")

    def test_unmet_data_dependency_blocks(self):
        result = evaluate(snapshot(dependencies_ready=False))
        self.assertEqual(result["decision"]["action"], "BLOCK")

    def test_product_failure_is_not_healed_or_relabelled(self):
        result = evaluate(snapshot(signals=[{
            "category": "product_defect", "severity": "high",
            "source": "synthetic-ui-observation", "detail": "saved status differs from expected",
        }]))
        self.assertEqual(result["decision"]["action"], "HUMAN_REVIEW")
        self.assertTrue(result["decision"]["preserve_business_verdict"])
        self.assertEqual(result["observation"]["event_status"], "FAIL")

    def test_network_signal_without_linked_evidence_cannot_retry(self):
        result = evaluate(snapshot(signals=[{
            "category": "network", "severity": "high",
            "source": "synthetic-http-log", "detail": "request timed out",
        }]))
        self.assertEqual(result["decision"]["action"], "INVESTIGATE")

    def test_non_failure_network_signal_cannot_retry(self):
        result = evaluate(snapshot(event_status=None, lifecycle_state="RUNNING"))
        self.assertEqual(result["decision"]["action"], "INVESTIGATE")

    def test_retry_limit_is_one(self):
        result = evaluate(snapshot(retry_count=1))
        self.assertEqual(result["decision"]["action"], "INVESTIGATE")

    def test_ambiguous_hypotheses_require_review(self):
        result = evaluate(snapshot(signals=[
            {"category": "network", "severity": "medium", "source": "s1", "detail": "timeout"},
            {"category": "environment", "severity": "medium", "source": "s2", "detail": "service unavailable"},
        ]))
        self.assertEqual(result["analysis"]["diagnosis"], "multiple_competing_hypotheses")
        self.assertEqual(result["decision"]["action"], "BLOCK")

    def test_missing_evidence_does_not_claim_root_cause(self):
        obs = perceive(snapshot(evidence=[], signals=[]))
        result = analyze(obs)
        self.assertEqual(result["diagnosis"], "insufficient_evidence")
        self.assertTrue(result["evidence_gaps"])

    def test_original_case_mutation_stops_pipeline(self):
        result = evaluate(snapshot(original_case_unchanged=False))
        self.assertEqual(result["decision"]["action"], "STOP")

    def test_missing_dependency_confirmation_fails_closed(self):
        value = snapshot()
        value.pop("dependencies_ready")
        result = evaluate(value)
        self.assertFalse(result["observation"]["dependencies_ready"])
        self.assertEqual(result["decision"]["action"], "BLOCK")

    def test_failed_event_without_effect_classification_reconciles(self):
        result = evaluate(snapshot(operation_effect=None))
        self.assertEqual(result["observation"]["operation_effect"], "unknown")
        self.assertEqual(result["decision"]["action"], "RECONCILE")

    def test_pass_requires_terminal_observation_lifecycle(self):
        with self.assertRaisesRegex(ValueError, "PASS/FAIL requires OBSERVATION_RECORDED"):
            evaluate(snapshot(event_status="PASS", lifecycle_state="RUNNING"))

    def test_blocked_lifecycle_cannot_continue(self):
        result = evaluate(snapshot(
            event_status=None, lifecycle_state="BLOCKED", dependencies_ready=True,
            signals=[], operation_effect="not_applicable"))
        self.assertEqual(result["decision"]["action"], "BLOCK")

    def test_invalid_event_status_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsupported event_status"):
            perceive(snapshot(event_status="SUCCESS"))

    def test_signal_evidence_must_belong_to_observation(self):
        with self.assertRaisesRegex(ValueError, "not present in the observation"):
            perceive(snapshot(signals=[{
                "category": "network", "severity": "high", "source": "s1",
                "detail": "timeout", "evidence": ["evidence/not-in-run.log"],
            }]))

    def test_evidence_is_scoped_to_each_hypothesis(self):
        observation = perceive(snapshot(
            signals=[
                {"category": "network", "severity": "high", "source": "network-log",
                 "detail": "timeout", "evidence": ["evidence/request.log"]},
                {"category": "environment", "severity": "medium", "source": "health-check",
                 "detail": "service unavailable"},
            ],
            evidence=["evidence/request.log"]))
        result = analyze(observation)
        by_category = {item["category"]: item for item in result["hypotheses"]}
        self.assertEqual(by_category["network"]["evidence"], ["evidence/request.log"])
        self.assertEqual(by_category["environment"]["evidence"], [])
        self.assertIn("environment 假设缺少直接关联的证据引用", result["evidence_gaps"])

    def test_invalid_signal_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "unsupported signal category"):
            perceive(snapshot(signals=[{"category": "made_up", "source": "x", "detail": "y"}]))

    def test_unverified_sources_do_not_inflate_confidence(self):
        one = analyze(perceive(snapshot(
            evidence=[], signals=[{
                "category": "network", "severity": "high",
                "source": "same-log", "detail": "timeout",
            }])))
        many = analyze(perceive(snapshot(
            evidence=[], signals=[
                {"category": "network", "severity": "high", "source": "log-a", "detail": "timeout"},
                {"category": "network", "severity": "high", "source": "log-b", "detail": "timeout again"},
            ])))
        self.assertEqual(one["hypotheses"][0]["confidence"], many["hypotheses"][0]["confidence"])
        self.assertEqual(many["hypotheses"][0]["evidence_sources"], [])
        self.assertEqual(many["hypotheses"][0]["unverified_sources"], ["log-a", "log-b"])

    def test_same_artifact_cannot_be_counted_as_independent_sources(self):
        one = analyze(perceive(snapshot(
            evidence=["evidence/shared.log"], signals=[{
                "category": "network", "severity": "high", "source": "source-a",
                "detail": "timeout", "evidence": ["evidence/shared.log"],
            }])))
        duplicated_attribution = analyze(perceive(snapshot(
            evidence=["evidence/shared.log", "evidence/source-a-only.log"], signals=[
                {"category": "network", "severity": "high", "source": "source-a",
                 "detail": "timeout", "evidence": ["evidence/shared.log", "evidence/source-a-only.log"]},
                {"category": "network", "severity": "high", "source": "source-b",
                 "detail": "same timeout copied from same log", "evidence": ["evidence/shared.log"]},
            ])))
        self.assertEqual(one["hypotheses"][0]["confidence"],
                         duplicated_attribution["hypotheses"][0]["confidence"])
        self.assertEqual(duplicated_attribution["hypotheses"][0]["independent_evidence_sources"],
                         ["source-a"])

    def test_distinct_artifacts_can_support_independent_sources(self):
        result = analyze(perceive(snapshot(signals=[
            {"category": "network", "severity": "high", "source": "source-a",
             "detail": "timeout", "evidence": ["evidence/a.log"]},
            {"category": "network", "severity": "high", "source": "source-b",
             "detail": "service health failure", "evidence": ["evidence/b.log"]},
        ], evidence=["evidence/a.log", "evidence/b.log"])))
        self.assertEqual(result["hypotheses"][0]["evidence_sources"], ["source-a", "source-b"])
        self.assertEqual(result["hypotheses"][0]["independent_evidence_sources"],
                         ["source-a", "source-b"])
        self.assertGreater(
            result["hypotheses"][0]["confidence"],
            analyze(perceive(snapshot(signals=[{
                "category": "network", "severity": "high", "source": "source-a",
                "detail": "timeout", "evidence": ["evidence/a.log"],
            }], evidence=["evidence/a.log"])))["hypotheses"][0]["confidence"])

    def test_decision_rejects_analysis_from_a_different_observation(self):
        observation = perceive(snapshot())
        stale_analysis = analyze(perceive(snapshot(
            signals=[{"category": "product_defect", "severity": "high",
                      "source": "ui", "detail": "different failure"}],
            evidence=[])))
        with self.assertRaisesRegex(ValueError, "analysis does not match"):
            decide(observation, stale_analysis)

    def test_decision_rejects_tampered_analysis(self):
        observation = perceive(snapshot())
        altered = analyze(observation)
        altered["hypotheses"][0]["category"] = "product_defect"
        with self.assertRaisesRegex(ValueError, "analysis does not match"):
            decide(observation, altered)

    def test_decision_rejects_noncanonical_observation(self):
        observation = perceive(snapshot())
        observation["authorization_valid"] = "yes"
        with self.assertRaisesRegex(ValueError, "observation is not canonical"):
            decide(observation, analyze(perceive(snapshot())))

    def test_confidence_is_explicitly_not_probability(self):
        result = evaluate(snapshot())
        self.assertFalse(result["analysis"]["confidence_is_probability"])


if __name__ == "__main__":
    unittest.main()
