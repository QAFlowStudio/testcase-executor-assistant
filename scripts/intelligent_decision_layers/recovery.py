"""Non-executable recovery guidance derived from a decision result."""
from typing import Any
from .contracts import ACTIONS, require
_NEXT = {
 "CONTINUE":"按原执行计划继续下一步骤",
 "RECONCILE":"先查询权威业务状态并完成结果对账",
 "RETRY_ONCE":"重新确认前提后，由执行 Agent 发起一次受控重试",
 "BLOCK":"保持阻塞，补齐并核实依赖后重新感知",
 "INVESTIGATE":"补充与当前根因假设直接关联的证据",
 "HUMAN_REVIEW":"保留当前业务结论并移交人工复核",
 "STOP":"停止后续操作并核查授权或原始用例完整性",
}
def build_recovery_plan(result: dict[str, Any]) -> dict[str, Any]:
    require(isinstance(result, dict), "result must be an object")
    decision = result.get("decision")
    require(isinstance(decision, dict), "result requires a decision object")
    action = decision.get("action")
    require(isinstance(action, str) and action in ACTIONS, "unsupported decision action")
    require(decision.get("execute_automatically") is False, "automatic execution must remain disabled")
    checks = decision.get("required_checks", [])
    require(isinstance(checks, list) and all(isinstance(x, str) for x in checks), "required_checks must be strings")
    return {
      "schema_version":1, "action":action, "next_step":_NEXT[action],
      "required_checks":list(checks), "requires_human":action in {"HUMAN_REVIEW","STOP"},
      "execute_automatically":False, "preserve_business_verdict":True,
      "prohibited_actions":["不得修改原始用例或放宽预期","不得将原始 FAIL 改写为 PASS","不得绕过授权或依赖检查","不得盲目重放结果未知的写请求"],
    }
