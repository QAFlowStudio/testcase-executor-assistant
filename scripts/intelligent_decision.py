"""Evidence-grounded perception, analysis and decision policy.

This module recommends the next safe action. It never executes business operations,
changes test expectations, or converts an observed failure into a pass.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

SCHEMA_VERSION = 1
CATEGORIES = {
    "product_defect", "test_data", "environment", "network",
    "api_contract", "ui_locator", "assertion_ambiguity",
    "tooling", "authorization", "unknown",
}
ACTIONS = {
    "CONTINUE", "RECONCILE", "RETRY_ONCE", "BLOCK",
    "INVESTIGATE", "HUMAN_REVIEW", "STOP",
}
SEVERITY_WEIGHT = {"info": 0.25, "low": 0.5, "medium": 0.75, "high": 1.0, "critical": 1.0}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def perceive(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize observable facts without inferring a root cause."""
    _require(isinstance(snapshot, dict), "snapshot must be an object")
    for key in ("run_id", "case_id", "step", "attempt", "lifecycle_state"):
        _require(key in snapshot, f"snapshot requires {key}")
    _require(isinstance(snapshot["run_id"], str) and snapshot["run_id"].strip(), "run_id must be non-empty")
    _require(isinstance(snapshot["case_id"], str) and snapshot["case_id"].strip(), "case_id must be non-empty")
    _require(type(snapshot["step"]) is int and snapshot["step"] > 0, "step must be a positive integer")
    _require(type(snapshot["attempt"]) is int and snapshot["attempt"] > 0, "attempt must be a positive integer")
    _require(isinstance(snapshot["lifecycle_state"], str) and snapshot["lifecycle_state"] in {
        "PENDING", "RUNNING", "OUTCOME_UNKNOWN", "RECONCILING",
        "OBSERVATION_RECORDED", "BLOCKED", "NOT RUN",
    }, "unsupported lifecycle_state")

    raw_signals = snapshot.get("signals", [])
    _require(isinstance(raw_signals, list), "signals must be an array")
    signals = []
    for index, signal in enumerate(raw_signals):
        _require(isinstance(signal, dict), f"signals[{index}] must be an object")
        category = signal.get("category", "unknown")
        severity = signal.get("severity", "medium")
        source = signal.get("source")
        detail = signal.get("detail")
        signal_evidence = signal.get("evidence", [])
        _require(isinstance(category, str) and category in CATEGORIES,
                 f"unsupported signal category: {category}")
        _require(isinstance(severity, str) and severity in SEVERITY_WEIGHT,
                 f"unsupported severity: {severity}")
        _require(isinstance(source, str) and source.strip(), f"signals[{index}] requires source")
        _require(isinstance(detail, str) and detail.strip(), f"signals[{index}] requires detail")
        _require(isinstance(signal_evidence, list)
                 and all(isinstance(ref, str) and ref.strip() for ref in signal_evidence),
                 f"signals[{index}].evidence must be an array of non-empty references")
        signals.append({"category": category, "severity": severity,
                        "source": source.strip(), "detail": detail.strip(),
                        "evidence": list(dict.fromkeys(signal_evidence))})

    evidence = snapshot.get("evidence", [])
    _require(isinstance(evidence, list) and all(isinstance(x, str) and x.strip() for x in evidence),
             "evidence must be an array of non-empty references")
    evidence_set = set(evidence)
    for index, signal in enumerate(signals):
        _require(set(signal["evidence"]).issubset(evidence_set),
                 f"signals[{index}] references evidence not present in the observation")
    event_status = snapshot.get("event_status")
    _require(event_status is None or isinstance(event_status, str)
             and event_status in {"PASS", "FAIL", "BLOCK", "NOT RUN"},
             "unsupported event_status")
    if event_status in {"PASS", "FAIL"}:
        _require(snapshot["lifecycle_state"] == "OBSERVATION_RECORDED",
                 "PASS/FAIL requires OBSERVATION_RECORDED lifecycle state")
    if event_status == "BLOCK":
        _require(snapshot["lifecycle_state"] in {"BLOCKED", "OBSERVATION_RECORDED"},
                 "BLOCK event requires BLOCKED or OBSERVATION_RECORDED lifecycle state")
    if event_status == "NOT RUN":
        _require(snapshot["lifecycle_state"] in {"NOT RUN", "OBSERVATION_RECORDED"},
                 "NOT RUN event requires NOT RUN or OBSERVATION_RECORDED lifecycle state")

    operation_effect = snapshot.get("operation_effect")
    if operation_effect is None:
        operation_effect = "unknown" if event_status == "FAIL" else "not_applicable"
    _require(isinstance(operation_effect, str)
             and operation_effect in {"applied", "not_applied", "unknown", "not_applicable"},
             "unsupported operation_effect")
    plan_digest = snapshot.get("plan_digest")
    _require(plan_digest is None or isinstance(plan_digest, str) and plan_digest.strip(),
             "plan_digest must be a non-empty string when supplied")
    retry_count = snapshot.get("retry_count", 0)
    _require(type(retry_count) is int and retry_count >= 0, "retry_count must be a non-negative integer")

    return {
        "schema_version": SCHEMA_VERSION,
        "run_id": snapshot["run_id"], "case_id": snapshot["case_id"],
        "step": snapshot["step"], "attempt": snapshot["attempt"],
        "plan_digest": plan_digest,
        "lifecycle_state": snapshot["lifecycle_state"],
        "event_status": event_status,
        "signals": signals, "evidence": list(dict.fromkeys(evidence)),
        "operation_effect": operation_effect,
        "idempotent": snapshot.get("idempotent") is True,
        "retry_count": retry_count,
        "authorization_valid": snapshot.get("authorization_valid") is True,
        "dependencies_ready": snapshot.get("dependencies_ready") is True,
        "original_case_unchanged": snapshot.get("original_case_unchanged") is True,
    }


def analyze(observation: dict[str, Any]) -> dict[str, Any]:
    """Rank evidence-backed hypotheses; confidence is a heuristic, not probability."""
    _require(isinstance(observation, dict) and observation.get("schema_version") == SCHEMA_VERSION,
             "unsupported observation; call perceive first")
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for signal in observation["signals"]:
        grouped[signal["category"]].append(signal)

    hypotheses = []
    for category, signals in grouped.items():
        source_evidence: dict[str, set[str]] = defaultdict(set)
        for item in signals:
            source_evidence[item["source"]].update(item["evidence"])
        sources = sorted(source for source, refs in source_evidence.items() if refs)
        unverified_sources = sorted(source for source, refs in source_evidence.items() if not refs)
        severity = max(SEVERITY_WEIGHT[item["severity"]] for item in signals)
        evidence_refs = sorted({ref for item in signals for ref in item["evidence"]})
        # A source is independent only when it contributes at least one artifact
        # not also attributed to another source in this hypothesis. Merely attaching
        # the same log/screenshot to several labels must not inflate confidence.
        evidence_owners: dict[str, set[str]] = defaultdict(set)
        for source, refs in source_evidence.items():
            for ref in refs:
                evidence_owners[ref].add(source)
        independent_sources = {
            source for source, refs in source_evidence.items()
            if any(evidence_owners[ref] == {source} for ref in refs)
        }
        source_factor = min(1.0, 0.45 + 0.2 * max(0, len(independent_sources) - 1))
        evidence_factor = min(1.0, 0.55 + 0.15 * bool(evidence_refs))
        confidence = round(min(0.95, severity * source_factor * evidence_factor), 2)
        hypotheses.append({
            "category": category, "confidence": confidence,
            "evidence_sources": sources,
            "independent_evidence_sources": sorted(independent_sources),
            "unverified_sources": unverified_sources,
            "signals": [item["detail"] for item in signals],
            "evidence": evidence_refs,
        })
    hypotheses.sort(key=lambda item: (-item["confidence"], item["category"]))

    evidence_gaps = [
        f"{category} 假设缺少直接关联的证据引用"
        for category, signals in grouped.items()
        if not any(signal["evidence"] for signal in signals)
    ]
    if not hypotheses:
        diagnosis = "insufficient_evidence"
    elif len(hypotheses) > 1 and hypotheses[0]["confidence"] - hypotheses[1]["confidence"] < 0.15:
        diagnosis = "multiple_competing_hypotheses"
    else:
        diagnosis = hypotheses[0]["category"]

    return {
        "schema_version": SCHEMA_VERSION,
        "diagnosis": diagnosis,
        "confidence_is_probability": False,
        "hypotheses": hypotheses,
        "evidence_gaps": evidence_gaps if hypotheses else
                          ["需要补充可追溯证据，不能仅凭错误描述确定根因"],
    }


def decide(observation: dict[str, Any], analysis: dict[str, Any]) -> dict[str, Any]:
    """Choose a conservative next action; reject stale or caller-altered inputs."""
    _require(isinstance(observation, dict), "observation must be an object")
    _require(observation.get("schema_version") == SCHEMA_VERSION,
             "unsupported observation; call perceive first")
    # Re-run perception against the normalized payload. This catches malformed or
    # hand-edited observations before any policy branch can consume them.
    canonical_observation = perceive(observation)
    _require(canonical_observation == observation,
             "observation is not canonical; call perceive first")
    # Analysis is deterministic and must be derived from this exact observation.
    # Do not let stale, fabricated, or cross-attempt hypotheses steer the action.
    expected_analysis = analyze(canonical_observation)
    _require(isinstance(analysis, dict) and analysis == expected_analysis,
             "analysis does not match the supplied observation; call analyze first")
    observation = canonical_observation
    categories = {item["category"] for item in expected_analysis["hypotheses"]}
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


def evaluate(snapshot: dict[str, Any]) -> dict[str, Any]:
    """End-to-end pure pipeline: perception -> analysis -> decision."""
    observation = perceive(snapshot)
    analysis = analyze(observation)
    decision = decide(observation, analysis)
    return {"observation": observation, "analysis": analysis, "decision": decision}
