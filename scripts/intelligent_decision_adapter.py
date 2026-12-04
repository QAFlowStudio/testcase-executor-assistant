"""Bridge validated execution records into the perception -> analysis -> decision pipeline.

This module reads existing run artifacts; it never writes events or lifecycle state.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import execution_records
from execution_state import current_states
from intelligent_decision import evaluate

CATEGORY_MAP = {
    "product": "product_defect",
    "product_defect": "product_defect",
    "environment": "environment",
    "data": "test_data",
    "test_data": "test_data",
    "authentication": "authorization",
    "authorization": "authorization",
    "tooling": "tooling",
    "requirement": "assertion_ambiguity",
    "assertion_ambiguity": "assertion_ambiguity",
    "dependency": "environment",
    "network": "network",
    "api_contract": "api_contract",
    "ui_locator": "ui_locator",
    "unknown": "unknown",
    "scope": "unknown",
}


def _resolve_evidence_reference(reference: str, evidence_base: Path) -> str:
    """Resolve evidence paths while preserving POSIX-rooted journal references."""
    windows_path = PureWindowsPath(reference)
    if reference.startswith("/") and not windows_path.drive:
        return PurePosixPath(reference).as_posix()

    path = Path(reference)
    if path.is_absolute():
        return path.resolve().as_posix()

    # A root-only path (for example, /tmp/run in a synthetic fixture) has no
    # Windows drive. Keep its POSIX meaning instead of attaching the runner's
    # current drive, which would make the same journal reference platform-specific.
    if evidence_base.root and not evidence_base.drive:
        base = PurePosixPath(str(evidence_base).replace("\\", "/"))
        return (base / PurePosixPath(reference)).as_posix()

    return (evidence_base / path).resolve().as_posix()


def build_snapshot(*, manifest: dict[str, Any], events: list[dict[str, Any]],
                   lifecycle_states: list[dict[str, Any]], case_id: str,
                   step: int, attempt: int, authorization_valid: bool,
                   dependencies_ready: bool, evidence_base: Path | None = None,
                   require_lifecycle: bool = False) -> dict[str, Any]:
    """Build one decision input from already validated run artifacts."""
    case = next((item for item in manifest.get("cases", []) if item.get("id") == case_id), None)
    if (case is None or type(step) is not int or step < 1
            or type(attempt) is not int or attempt < 1
            or not 1 <= step <= len(case.get("steps", []))):
        raise ValueError("case_id/step/attempt is not valid for the frozen manifest")
    # Select the requested records in one pass without allocating two filtered
    # lists. Duplicate detection remains fail-closed and does not depend on order.
    event = None
    for item in events:
        if (item.get("case_id"), item.get("step"), item.get("attempt")) == (case_id, step, attempt):
            if event is not None:
                raise ValueError("Duplicate matching observation; preserve the journal and investigate")
            event = item

    lifecycle = None
    for item in lifecycle_states:
        if (item.get("case_id"), item.get("step")) == (case_id, step):
            if lifecycle is not None:
                raise ValueError("Duplicate lifecycle state for case/step; validate the ledger")
            lifecycle = item
    if lifecycle and lifecycle.get("attempt") != attempt:
        raise ValueError("Requested attempt is not the latest lifecycle attempt")
    if require_lifecycle and lifecycle is None:
        raise ValueError("A validated lifecycle ledger entry is required; event presence cannot prove OBSERVATION_RECORDED")
    if event is None and lifecycle is None:
        raise ValueError("No validated event or lifecycle record exists for this attempt")
    if event and lifecycle and lifecycle.get("attempt") != event.get("attempt"):
        raise ValueError("Lifecycle/event attempt mismatch")
    if event and lifecycle and lifecycle.get("plan_digest") and event.get("plan_digest") != lifecycle["plan_digest"]:
        raise ValueError("Lifecycle/event plan_digest mismatch")

    state = lifecycle.get("state") if lifecycle else None
    if event and lifecycle:
        allowed_states = {
            "PASS": {"OBSERVATION_RECORDED"},
            "FAIL": {"OBSERVATION_RECORDED"},
            "BLOCK": {"BLOCKED", "OBSERVATION_RECORDED"},
            "NOT RUN": {"NOT RUN", "OBSERVATION_RECORDED"},
        }
        if state not in allowed_states.get(event.get("status"), set()):
            raise ValueError("Event status conflicts with the lifecycle terminal state")
    if not event and lifecycle and state == "OBSERVATION_RECORDED":
        raise ValueError("Lifecycle says OBSERVATION_RECORDED but the matching validated event is missing")
    status = event.get("status") if event else None
    if state is None:
        # Compatibility for direct synthetic callers only; the file-loading path is strict.
        state = "OBSERVATION_RECORDED"
    # Canonicalize event evidence once and reuse exactly the same references
    # in the top-level evidence set and the event-derived signal. This prevents
    # relative/absolute aliases from failing membership checks or being counted
    # as separate artifacts when diagnostic signals refer to the same file.
    raw_event_evidence = (event or {}).get("evidence", [])
    if not isinstance(raw_event_evidence, list) or any(
            not isinstance(ref, str) or not ref.strip() for ref in raw_event_evidence):
        raise ValueError("event evidence must contain non-empty references")
    event_evidence = [
        _resolve_evidence_reference(ref, evidence_base) if evidence_base is not None else ref
        for ref in raw_event_evidence
    ]
    event_evidence = list(dict.fromkeys(event_evidence))

    signals = []
    if event:
        raw_category = event.get("category")
        if raw_category is not None and not isinstance(raw_category, str):
            raise ValueError("event category must be a string")
        category = CATEGORY_MAP.get(raw_category, "unknown")
        # A missing category is deliberately unknown; the adapter does not infer a root cause
        # from free-form error text or from PASS/FAIL alone.
        signals.append({
            "category": category,
            "severity": "high" if status == "FAIL" else "medium",
            "source": "events.jsonl",
            "detail": event.get("actual") or event.get("reason") or f"Recorded status: {status}",
            "evidence": event_evidence,
        })
        diagnostic_signals = event.get("diagnostic_signals", [])
        if not isinstance(diagnostic_signals, list):
            raise ValueError("diagnostic_signals must be an array")
        for index, signal in enumerate(diagnostic_signals):
            if not isinstance(signal, dict):
                raise ValueError(f"diagnostic_signals[{index}] must be an object")
            normalized_signal = dict(signal)
            if "evidence" in normalized_signal:
                refs = normalized_signal["evidence"]
                if not isinstance(refs, list) or any(not isinstance(ref, str) or not ref.strip() for ref in refs):
                    raise ValueError(f"diagnostic_signals[{index}].evidence must contain non-empty references")
                if evidence_base is not None:
                    normalized_signal["evidence"] = [
                        _resolve_evidence_reference(ref, evidence_base)
                        for ref in normalized_signal["evidence"]
                    ]
            signals.append(normalized_signal)

    operation_effect = (event or {}).get("operation_effect")
    if operation_effect is None:
        # A failed step may have performed a write even when its business verdict is FAIL.
        # Require explicit side-effect classification before considering any recovery.
        operation_effect = ("unknown" if status == "FAIL" or state in {"OUTCOME_UNKNOWN", "RECONCILING"}
                            else "not_applicable")
    evidence = event_evidence
    plan_digest = (event or {}).get("plan_digest") or (lifecycle or {}).get("plan_digest")
    return {
        "run_id": manifest["run_id"],
        "case_id": case_id,
        "step": step,
        "attempt": attempt,
        "plan_digest": plan_digest,
        "lifecycle_state": state,
        "event_status": status,
        "signals": signals,
        "evidence": evidence,
        "operation_effect": operation_effect,
        "idempotent": (event or {}).get("idempotent") is True,
        # Explicit metadata distinguishes automated recovery from a manual retest.
        # Legacy records fall back conservatively: every earlier attempt consumes the retry budget.
        "retry_count": (event or {}).get("recovery_retry_count", attempt - 1),
        "authorization_valid": authorization_valid is True,
        "dependencies_ready": dependencies_ready is True,
        # check_sources/load_assessment/load_events below validate the frozen source and plan.
        "original_case_unchanged": True,
    }


def load_run_snapshot(*, manifest_path: str, case_id: str, step: int, attempt: int,
                      events_path: str | None = None, lifecycle_path: str | None = None,
                      assessment_path: str | None = None, authorization_valid: bool = False,
                      dependencies_ready: bool = False) -> dict[str, Any]:
    """Load and validate existing run artifacts before adapting them."""
    manifest_file = Path(manifest_path).resolve()
    manifest = execution_records.read_json(manifest_file)
    execution_records.check_sources(manifest)
    assessment = execution_records.load_assessment(
        Path(assessment_path).resolve() if assessment_path else None, manifest)
    events_file = Path(events_path).resolve() if events_path else None
    events = execution_records.load_events(events_file, manifest, assessment)
    if not lifecycle_path:
        raise ValueError("--lifecycle is required; event records alone cannot establish lifecycle completion")
    lifecycle_states = current_states(Path(lifecycle_path).resolve(), manifest["run_id"])
    return build_snapshot(
        manifest=manifest, events=events, lifecycle_states=lifecycle_states,
        case_id=case_id, step=step, attempt=attempt,
        authorization_valid=authorization_valid, dependencies_ready=dependencies_ready,
        evidence_base=events_file.parent if events_file else None, require_lifecycle=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--step", type=int, required=True)
    parser.add_argument("--attempt", type=int, required=True)
    parser.add_argument("--events")
    parser.add_argument("--lifecycle")
    parser.add_argument("--assessment")
    parser.add_argument("--authorization-valid", action="store_true",
                        help="Explicitly confirm the action remains within the authorized scope")
    parser.add_argument("--dependencies-ready", action="store_true",
                        help="Explicitly confirm required test data/environment dependencies are ready")
    args = parser.parse_args()
    snapshot = load_run_snapshot(
        manifest_path=args.manifest, case_id=args.case_id, step=args.step, attempt=args.attempt,
        events_path=args.events, lifecycle_path=args.lifecycle, assessment_path=args.assessment,
        authorization_valid=args.authorization_valid, dependencies_ready=args.dependencies_ready)
    print(json.dumps(evaluate(snapshot), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
