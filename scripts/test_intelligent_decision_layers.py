"""Regression tests for layer boundaries and recovery guidance."""
import unittest
from unittest.mock import patch
from intelligent_decision import evaluate
from intelligent_decision_layers import analyze, decide, perceive
from intelligent_decision_layers.recovery import build_recovery_plan

def sample(**overrides):
    value={"run_id":"run-layer-test","case_id":"TC-LAYER-001","step":1,"attempt":1,
      "lifecycle_state":"OBSERVATION_RECORDED","event_status":"FAIL",
      "signals":[{"category":"network","severity":"high","source":"request-log",
        "detail":"请求失败且服务端确认未提交","evidence":["evidence/request.log"]}],
      "evidence":["evidence/request.log"],"operation_effect":"not_applied","retry_count":0,
      "authorization_valid":True,"dependencies_ready":True,"original_case_unchanged":True}
    value.update(overrides); return value

class DecisionLayerTests(unittest.TestCase):
    def test_layers_are_independently_callable(self):
        observation=perceive(sample()); analysis=analyze(observation)
        self.assertEqual(decide(observation,analysis)["action"],"RETRY_ONCE")
    def test_legacy_facade_remains_compatible(self):
        self.assertEqual(evaluate(sample())["decision"]["action"],"RETRY_ONCE")
    def test_pipeline_runs_each_decision_stage_once(self):
        # Structural performance guard: the trusted pipeline must not repeat
        # perception or analysis inside the policy stage.
        import intelligent_decision_layers.pipeline as pipeline
        with patch.object(pipeline, "perceive", wraps=pipeline.perceive) as perception:
            with patch.object(pipeline, "analyze", wraps=pipeline.analyze) as analysis:
                result = pipeline.evaluate(sample())
        self.assertEqual(result["decision"]["action"], "RETRY_ONCE")
        self.assertEqual(perception.call_count, 1)
        self.assertEqual(analysis.call_count, 1)

    def test_clean_pass_skips_unneeded_analysis_but_keeps_perception(self):
        import intelligent_decision_layers.pipeline as pipeline
        snapshot = sample(
            event_status="PASS",
            lifecycle_state="OBSERVATION_RECORDED",
            signals=[],
            evidence=[],
            operation_effect="not_applicable",
        )
        with patch.object(pipeline, "analyze", wraps=pipeline.analyze) as analysis:
            result = pipeline.evaluate(snapshot)
        self.assertEqual(analysis.call_count, 0)
        self.assertTrue(result["analysis"]["skipped"])
        self.assertEqual(result["decision"]["action"], "CONTINUE")

    def test_pass_with_diagnostic_signal_still_runs_full_analysis(self):
        import intelligent_decision_layers.pipeline as pipeline
        snapshot = sample(
            event_status="PASS",
            lifecycle_state="OBSERVATION_RECORDED",
            signals=[{"category":"authorization","severity":"high","source":"auth-log",
                      "detail":"授权异常信号","evidence":["evidence/request.log"]}],
            evidence=["evidence/request.log"],
            operation_effect="not_applicable",
        )
        with patch.object(pipeline, "analyze", wraps=pipeline.analyze) as analysis:
            result = pipeline.evaluate(snapshot)
        self.assertEqual(analysis.call_count, 1)
        self.assertEqual(result["decision"]["action"], "STOP")

    def test_recovery_guidance_never_executes(self):
        plan=build_recovery_plan(evaluate(sample()))
        self.assertFalse(plan["execute_automatically"]); self.assertTrue(plan["preserve_business_verdict"])
        self.assertTrue(plan["prohibited_actions"])
    def test_recovery_rejects_automatic_execution(self):
        result=evaluate(sample()); result["decision"]["execute_automatically"]=True
        with self.assertRaisesRegex(ValueError,"automatic execution"): build_recovery_plan(result)
    def test_product_defect_is_handed_to_human(self):
        result=evaluate(sample(signals=[{"category":"product_defect","severity":"high",
          "source":"assertion","detail":"业务结果偏离原始预期","evidence":["evidence/request.log"]}]))
        self.assertEqual(build_recovery_plan(result)["action"],"HUMAN_REVIEW")
    def test_competing_root_causes_require_human_review_before_retry(self):
        signals=[
          {"category":"network","severity":"high","source":"request-log",
           "detail":"连接中断","evidence":["evidence/shared.log"]},
          {"category":"ui_locator","severity":"high","source":"browser-log",
           "detail":"元素定位失败","evidence":["evidence/shared.log"]},
        ]
        result=evaluate(sample(signals=signals,evidence=["evidence/shared.log"],
                               operation_effect="not_applied"))
        self.assertEqual(result["analysis"]["diagnosis"],"multiple_competing_hypotheses")
        self.assertEqual(result["decision"]["action"],"HUMAN_REVIEW")
        self.assertFalse(result["decision"]["execute_automatically"])

    def test_shared_artifact_does_not_create_independent_sources(self):
        signals=[
          {"category":"network","severity":"high","source":"source-a",
           "detail":"signal A","evidence":["evidence/shared.log"]},
          {"category":"network","severity":"high","source":"source-b",
           "detail":"signal B","evidence":["evidence/shared.log"]},
        ]
        result=evaluate(sample(signals=signals,evidence=["evidence/shared.log"]))
        hypothesis=result["analysis"]["hypotheses"][0]
        self.assertEqual(hypothesis["independent_evidence_sources"],[])

if __name__=="__main__": unittest.main()
