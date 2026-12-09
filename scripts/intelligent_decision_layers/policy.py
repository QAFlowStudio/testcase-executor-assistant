"""Decision policy: select the safest supported next action."""
from __future__ import annotations

from typing import Any

from .analysis import analyze
from .contracts import SCHEMA_VERSION, require as _require
from .perception import perceive


def _decide_canonical(observation: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """Apply policy to outputs produced by this package's trusted pipeline."""
    categories = {item["category"] for item in analysis["hypotheses"]}
    hypotheses_by_category = {item["category"]: item for item in analysis["hypotheses"]}
    reasons: list[str] = []
    action = "INVESTIGATE"

    if not observation["authorization_valid"] or "authorization" in categories:
        action = "STOP"
        reasons.append("授权范围缺失或存在授权异常，停止后续操作")
    elif not observation["original_case_unchanged"]:
        action = "STOP"
        reasons.append("原始用例完整性未确认，禁止继续并要求人工核查")
    elif observation["operation_effect"] == "unknown" or observation["lifecycle_state"] in {
        "OUTCOME_UNKNOWN", "RECONCILING",
    }:
        action = "RECONCILE"
        reasons.append("业务副作用尚未核实；先查询权威状态，不得盲目重放写请求")
    elif not observation["dependencies_ready"] or categories.intersection({"test_data", "environment"}):
        action = "BLOCK"
        reasons.append("测试数据或环境依赖未满足；补齐并核实前保持阻塞")
    elif observation["event_status"] == "PASS":
        action = "CONTINUE"
        reasons.append("当前步骤已有有效 PASS 观察，可按原计划进入下一步骤")
    elif observation["lifecycle_state"] in {"BLOCKED", "NOT RUN"} or observation["event_status"] in {"BLOCK", "NOT RUN"}:
        action = "BLOCK"
        reasons.append("当前步骤处于阻塞或未执行状态，不得将其视为已完成")
    elif analysis["diagnosis"] == "multiple_competing_hypotheses":
        action = "HUMAN_REVIEW"
        reasons.append("存在多个证据支持度接近的竞争根因；先由人工区分假设，禁止按单一根因触发恢复")
    elif observation["event_status"] == "FAIL" and "product_defect" in categories:
        action = "HUMAN_REVIEW"
        reasons.append("有产品缺陷迹象；保留 FAIL 与证据，交由人工确认，不改写预期")
    elif categories.intersection({"network", "tooling", "ui_locator"}):
        retry_categories = categories.intersection({"network", "tooling", "ui_locator"})
        has_linked_evidence = any(hypotheses_by_category[item].get("evidence") for item in retry_categories)
        safe_effect = observation["operation_effect"] == "not_applied" or observation["idempotent"]
        if (observation["event_status"] == "FAIL" and has_linked_evidence
                and observation["retry_count"] == 0 and safe_effect):
            action = "RETRY_ONCE"
            reasons.append("存在可恢复的瞬态/定位问题，且已确认未产生副作用或操作幂等；仅建议一次受控重试")
        else:
            action = "INVESTIGATE"
            reasons.append("重试条件不充分或已达到一次重试上限，先补充诊断证据")
    elif "assertion_ambiguity" in categories or analysis["diagnosis"] in {
        "insufficient_evidence", "multiple_competing_hypotheses",
    }:
        action = "HUMAN_REVIEW"
        reasons.append("断言口径或根因证据不足，不能自行修改预期或给出通过结论")
    else:
        action = "INVESTIGATE"
        reasons.append("当前证据不足以支持自动恢复，继续采集证据并定位根因")

    return {
        "schema_version": SCHEMA_VERSION,
        "action": action,
        "execute_automatically": False,
        "preserve_business_verdict": True,
        "reasons": reasons,
        "required_checks": (
            ["查询权威业务状态", "核对对象唯一性与本次操作关联", "记录核实证据"]
            if action == "RECONCILE" else
            ["确认失败证据", "保持原始用例与预期不变"]
            if action in {"HUMAN_REVIEW", "STOP"} else
            ["记录本次决策及依据", "执行后重新观察并核对原始预期"]
            if action == "RETRY_ONCE" else
            ["补齐依赖或证据", "重新感知后再决策"]
            if action in {"BLOCK", "INVESTIGATE"} else
            ["按原计划执行下一步骤并保留观察记录"]
        ),
    }


def decide(observation: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """Validate caller-supplied inputs before applying the decision policy.

    The public entry point deliberately revalidates both objects. The package's
    end-to-end pipeline uses the private canonical path after producing them,
    avoiding duplicate perception and analysis without weakening public checks.
    """
    _require(isinstance(observation, dict), "observation must be an object")
    _require(observation.get("schema_version") == SCHEMA_VERSION,
             "unsupported observation; call perceive first")
    canonical_observation = perceive(observation)
    _require(canonical_observation == observation,
             "observation is not canonical; call perceive first")
    expected_analysis = analyze(canonical_observation)
    _require(isinstance(analysis, dict) and analysis == expected_analysis,
             "analysis does not match the supplied observation; call analyze first")
    return _decide_canonical(canonical_observation, expected_analysis)
