"""Regression tests for mapping validated execution artifacts into decisions."""
import unittest
from pathlib import Path

from intelligent_decision_adapter import build_snapshot
from intelligent_decision import evaluate


class IntelligentDecisionAdapterTests(unittest.TestCase):
    def setUp(self):
        self.manifest = {
            "run_id": "run-synthetic",
            "cases": [{"id": "TC-001", "steps": [{"number": 1, "expected": "原始预期"}]}],
        }

    def test_product_failure_maps_to_human_review_and_preserves_verdict(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "product", "actual": "实际状态与原预期不符",
            "evidence": ["evidence/actual.txt"], "operation_effect": "not_applicable",
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        result = evaluate(snapshot)
        self.assertEqual(result["decision"]["action"], "HUMAN_REVIEW")
        self.assertEqual(result["observation"]["event_status"], "FAIL")
        self.assertEqual(result["observation"]["evidence"], ["evidence/actual.txt"])

    def test_failed_event_without_side_effect_classification_requires_reconciliation(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "product", "actual": "写入后状态不符", "evidence": [],
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        self.assertEqual(snapshot["operation_effect"], "unknown")
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "RECONCILE")

    def test_network_signal_allows_only_one_verified_safe_retry(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "network", "actual": "工具调用失败", "evidence": ["evidence/tool.log"],
            "operation_effect": "not_applied",
            "diagnostic_signals": [{
                "category": "network", "severity": "high",
                "source": "api-response-log", "detail": "连接中断且服务端确认未提交",
                "evidence": ["evidence/tool.log"],
            }],
        }
        first = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        self.assertEqual(evaluate(first)["decision"]["action"], "RETRY_ONCE")

        second = build_snapshot(
            manifest=self.manifest, events=[{**event, "attempt": 2}], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=2,
            authorization_valid=True, dependencies_ready=True)
        self.assertEqual(evaluate(second)["decision"]["action"], "INVESTIGATE")

    def test_unknown_lifecycle_without_event_requires_reconciliation(self):
        lifecycle = {"case_id": "TC-001", "step": 1, "attempt": 1, "state": "OUTCOME_UNKNOWN"}
        snapshot = build_snapshot(
            manifest=self.manifest, events=[], lifecycle_states=[lifecycle],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        result = evaluate(snapshot)
        self.assertEqual(result["decision"]["action"], "RECONCILE")
        self.assertEqual(result["observation"]["operation_effect"], "unknown")

    def test_missing_authorization_is_fail_closed(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "PASS",
                 "actual": "已观察", "evidence": []}
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=False, dependencies_ready=True)
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "STOP")

    def test_missing_dependencies_blocks(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "PASS",
                 "actual": "已观察", "evidence": []}
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=False)
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "BLOCK")

    def test_rejects_stale_attempt_when_ledger_is_newer(self):
        lifecycle = {"case_id": "TC-001", "step": 1, "attempt": 2, "state": "PENDING"}
        with self.assertRaisesRegex(ValueError, "latest lifecycle attempt"):
            build_snapshot(
                manifest=self.manifest, events=[], lifecycle_states=[lifecycle],
                case_id="TC-001", step=1, attempt=1,
                authorization_valid=True, dependencies_ready=True)

    def test_decision_context_retains_assessment_digest(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "PASS",
                 "actual": "已观察", "evidence": [], "plan_digest": "sealed-plan"}
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        self.assertEqual(snapshot["plan_digest"], "sealed-plan")
        self.assertEqual(evaluate(snapshot)["observation"]["plan_digest"], "sealed-plan")

    def test_observation_kind_is_not_misclassified_as_root_cause(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "actual": "前置数据不存在", "evidence": ["C:/run/evidence/data.txt"],
            "observation": {"id": "OBS-1", "kind": "data", "description": "数据缺失"},
            "operation_effect": "not_applicable",
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True)
        self.assertEqual(snapshot["signals"][0]["category"], "unknown")

    def test_diagnostic_evidence_is_resolved_from_journal_directory(self):
        evidence_path = "/tmp/run/evidence/request.log"
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "network", "actual": "调用失败",
            "evidence": [evidence_path], "operation_effect": "not_applied",
            "diagnostic_signals": [{
                "category": "network", "severity": "high", "source": "api-log",
                "detail": "服务端确认未提交", "evidence": ["evidence/request.log"],
            }],
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True,
            evidence_base=Path("/tmp/run"))
        self.assertEqual(snapshot["signals"][1]["evidence"], [evidence_path])
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "RETRY_ONCE")

    def test_event_and_diagnostic_evidence_share_canonical_paths(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "network", "actual": "调用失败",
            "evidence": ["evidence/request.log"], "operation_effect": "not_applied",
            "diagnostic_signals": [{
                "category": "network", "severity": "high", "source": "api-log",
                "detail": "服务端确认未提交", "evidence": ["evidence/request.log"],
            }],
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True,
            evidence_base=Path("/tmp/run"))
        canonical = "/tmp/run/evidence/request.log"
        self.assertEqual(snapshot["evidence"], [canonical])
        self.assertEqual(snapshot["signals"][0]["evidence"], [canonical])
        self.assertEqual(snapshot["signals"][1]["evidence"], [canonical])
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "RETRY_ONCE")

    def test_duplicate_event_evidence_is_deduplicated_after_resolution(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
            "category": "network", "actual": "调用失败",
            "evidence": ["evidence/request.log", "evidence/request.log"],
            "operation_effect": "not_applied",
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=True,
            evidence_base=Path("/tmp/run"))
        self.assertEqual(snapshot["evidence"], ["/tmp/run/evidence/request.log"])
        self.assertEqual(snapshot["signals"][0]["evidence"], snapshot["evidence"])

    def test_block_event_matches_blocked_lifecycle(self):
        event = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "status": "BLOCK",
            "category": "environment", "actual": "依赖服务不可用", "evidence": [],
        }
        lifecycle = {
            "case_id": "TC-001", "step": 1, "attempt": 1, "state": "BLOCKED",
        }
        snapshot = build_snapshot(
            manifest=self.manifest, events=[event], lifecycle_states=[lifecycle],
            case_id="TC-001", step=1, attempt=1,
            authorization_valid=True, dependencies_ready=False)
        self.assertEqual(snapshot["lifecycle_state"], "BLOCKED")
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "BLOCK")

    def test_rejects_event_not_reconciled_in_lifecycle(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "PASS",
                 "actual": "已观察", "evidence": []}
        lifecycle = {"case_id": "TC-001", "step": 1, "attempt": 1, "state": "RUNNING"}
        with self.assertRaisesRegex(ValueError, "conflicts with the lifecycle terminal state"):
            build_snapshot(
                manifest=self.manifest, events=[event], lifecycle_states=[lifecycle],
                case_id="TC-001", step=1, attempt=1,
                authorization_valid=True, dependencies_ready=True)

    def test_rejects_missing_event_for_recorded_lifecycle(self):
        lifecycle = {"case_id": "TC-001", "step": 1, "attempt": 1,
                     "state": "OBSERVATION_RECORDED"}
        with self.assertRaisesRegex(ValueError, "matching validated event is missing"):
            build_snapshot(
                manifest=self.manifest, events=[], lifecycle_states=[lifecycle],
                case_id="TC-001", step=1, attempt=1,
                authorization_valid=True, dependencies_ready=True)

    def test_rejects_plan_digest_conflict(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "PASS",
                 "actual": "已观察", "evidence": [], "plan_digest": "event-plan"}
        lifecycle = {"case_id": "TC-001", "step": 1, "attempt": 1,
                     "state": "OBSERVATION_RECORDED", "plan_digest": "ledger-plan"}
        with self.assertRaisesRegex(ValueError, "plan_digest mismatch"):
            build_snapshot(
                manifest=self.manifest, events=[event], lifecycle_states=[lifecycle],
                case_id="TC-001", step=1, attempt=1,
                authorization_valid=True, dependencies_ready=True)


    def test_strict_snapshot_requires_lifecycle_proof(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 1, "status": "FAIL",
                 "actual": "observed failure", "evidence": []}
        with self.assertRaisesRegex(ValueError, "lifecycle ledger entry is required"):
            build_snapshot(manifest=self.manifest, events=[event], lifecycle_states=[],
                           case_id="TC-001", step=1, attempt=1,
                           authorization_valid=True, dependencies_ready=True,
                           require_lifecycle=True)

    def test_manual_retest_can_be_distinguished_from_recovery_retry(self):
        event = {"case_id": "TC-001", "step": 1, "attempt": 2, "status": "FAIL",
                 "category": "network", "actual": "工具调用失败",
                 "evidence": ["evidence/tool.log"], "operation_effect": "not_applied",
                 "recovery_retry_count": 0,
                 "diagnostic_signals": [{"category": "network", "severity": "high",
                    "source": "api-response-log", "detail": "服务端确认未提交",
                    "evidence": ["evidence/tool.log"]}]}
        snapshot = build_snapshot(manifest=self.manifest, events=[event], lifecycle_states=[],
                                  case_id="TC-001", step=1, attempt=2,
                                  authorization_valid=True, dependencies_ready=True)
        self.assertEqual(snapshot["retry_count"], 0)
        self.assertEqual(evaluate(snapshot)["decision"]["action"], "RETRY_ONCE")


if __name__ == "__main__":
    unittest.main()
