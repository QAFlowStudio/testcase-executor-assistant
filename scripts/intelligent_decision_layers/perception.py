"""Perception: validate and normalize observed execution facts."""
from __future__ import annotations
from typing import Any
from .contracts import SCHEMA_VERSION, CATEGORIES, SEVERITY_WEIGHT, require as _require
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
