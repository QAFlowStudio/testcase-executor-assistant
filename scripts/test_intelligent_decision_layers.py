"""Regression tests for layer boundaries and recovery guidance."""
import unittest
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
if __name__=="__main__": unittest.main()
