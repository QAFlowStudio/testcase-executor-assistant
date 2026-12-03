"""Durable execution lifecycle ledger, separate from business PASS/FAIL observations."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from reliability import atomic_write_text

TERMINAL = {"OBSERVATION_RECORDED", "BLOCKED", "NOT RUN"}
TRANSITIONS = {
    "PENDING": {"RUNNING", "BLOCKED", "NOT RUN", "OBSERVATION_RECORDED"},
    "RUNNING": {"OUTCOME_UNKNOWN", "OBSERVATION_RECORDED", "BLOCKED", "NOT RUN"},
    "OUTCOME_UNKNOWN": {"RECONCILING"},
    "RECONCILING": {"OBSERVATION_RECORDED", "OUTCOME_UNKNOWN", "RUNNING"},
    "OBSERVATION_RECORDED": set(),
    "BLOCKED": set(),
    "NOT RUN": set(),
}
STATES = set(TRANSITIONS)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _now():
    return datetime.now(timezone.utc).isoformat()


def _load(path, run_id):
    if not path.exists():
        return {"schema_version": 1, "run_id": run_id, "transitions": []}
    value = json.loads(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict) and value.get("schema_version") == 1
            and value.get("run_id") == run_id and isinstance(value.get("transitions"), list),
            "Execution state ledger schema/run_id mismatch")
    # Replay the full journal; a damaged or manually edited history is never silently repaired.
    current = {}
    current_digests = {}
    for item in value["transitions"]:
        require(isinstance(item, dict), "Invalid execution state transition")
        key = (item.get("case_id"), item.get("step"), item.get("attempt"))
        require(isinstance(key[0], str) and key[0].strip() and type(key[1]) is int and key[1] > 0
                and type(key[2]) is int and key[2] > 0, "Invalid execution state identity")
        state, reason, stamp = item.get("state"), item.get("reason"), item.get("changed_at")
        plan_digest = item.get("plan_digest")
        require(state in STATES and isinstance(reason, str) and reason.strip()
                and isinstance(stamp, str)
                and (plan_digest is None or isinstance(plan_digest, str) and plan_digest.strip()),
                "Invalid execution state transition fields")
        try:
            parsed = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            require(parsed.utcoffset() is not None, "Execution state timestamp needs timezone")
        except ValueError as exc:
            raise ValueError("Invalid execution state timestamp") from exc
        prior = current.get(key)
        if prior is None:
            previous_attempts = [a for cid, step, a in current if (cid, step) == key[:2]]
            expected_attempt = max(previous_attempts, default=0) + 1
            if previous_attempts:
                prior_key = (key[0], key[1], expected_attempt - 1)
                require(current.get(prior_key) in TERMINAL,
                        "Cannot start a new attempt until the previous attempt is terminal")
            require(key[2] == expected_attempt and state == "PENDING",
                    "A new attempt must be the next sequential attempt and start PENDING")
            current[key] = state
            current_digests[key] = plan_digest
        else:
            require(plan_digest == current_digests.get(key),
                    "Assessment plan_digest cannot change within an attempt")
            require(state in TRANSITIONS[prior], f"Illegal execution state transition: {prior} -> {state}")
            if prior == "RECONCILING" and state == "RUNNING":
                require(reason.startswith(("confirmed_not_committed:", "idempotent_retry:")),
                        "Reconciliation may resume execution only with confirmed_not_committed: or idempotent_retry: evidence")
            if state == "OBSERVATION_RECORDED":
                required_prefix = "verified_and_recorded:" if prior == "RECONCILING" else "event_recorded:"
                require(reason.startswith(required_prefix),
                        f"OBSERVATION_RECORDED requires reason prefix {required_prefix}")
            current[key] = state
    return value


def transition(path, *, run_id, case_id, step, attempt, state, reason, plan_digest=None):
    """Append one legal state transition under an exclusive writer lock."""
    path = Path(path).resolve()
    require(isinstance(run_id, str) and run_id.strip() and isinstance(case_id, str) and case_id.strip(),
            "run_id and case_id are required")
    require(type(step) is int and step > 0 and type(attempt) is int and attempt > 0,
            "step and attempt must be positive integers")
    require(state in STATES and isinstance(reason, str) and reason.strip(),
            "state and nonempty reason are required")
    require(plan_digest is None or isinstance(plan_digest, str) and plan_digest.strip(),
            "plan_digest must be a nonempty string when supplied")
    path.parent.mkdir(parents=True, exist_ok=True)
    lock = path.with_name(path.name + ".lock")
    descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    try:
        info = json.dumps({"pid": os.getpid(), "created_at": _now(), "run_id": run_id},
                          ensure_ascii=False).encode("utf-8")
        os.write(descriptor, info)
        os.fsync(descriptor)
        os.close(descriptor)
        descriptor = None
        ledger = _load(path, run_id)
        key = (case_id, step, attempt)
        current = {}
        current_digests = {}
        for item in ledger["transitions"]:
            item_key = (item["case_id"], item["step"], item["attempt"])
            current[item_key] = item["state"]
            current_digests[item_key] = item.get("plan_digest")
        prior = current.get(key)
        if prior is None:
            previous = [a for cid, number, a in current if (cid, number) == (case_id, step)]
            previous_attempt = max(previous, default=0)
            require(attempt == previous_attempt + 1,
                    "A new attempt must be the next sequential attempt")
            if previous_attempt:
                require(current.get((case_id, step, previous_attempt)) in TERMINAL,
                        "Cannot start a new attempt until the previous attempt is terminal")
            require(state == "PENDING", "A new attempt must start PENDING")
        else:
            require(plan_digest == current_digests.get(key),
                    "Assessment plan_digest cannot change within an attempt")
            require(state in TRANSITIONS[prior],
                    f"Illegal execution state transition: {prior} -> {state}")
            if prior == "RECONCILING" and state == "RUNNING":
                require(reason.strip().startswith(("confirmed_not_committed:", "idempotent_retry:")),
                        "Reconciliation may resume execution only with confirmed_not_committed: or idempotent_retry: evidence")
            if state == "OBSERVATION_RECORDED":
                required_prefix = "verified_and_recorded:" if prior == "RECONCILING" else "event_recorded:"
                require(reason.strip().startswith(required_prefix),
                        f"OBSERVATION_RECORDED requires reason prefix {required_prefix}")
        entry = {
            "case_id": case_id, "step": step, "attempt": attempt,
            "state": state, "reason": reason.strip(), "changed_at": _now(),
        }
        if plan_digest is not None:
            entry["plan_digest"] = plan_digest
        ledger["transitions"].append(entry)
        atomic_write_text(path, json.dumps(ledger, ensure_ascii=False, indent=2) + "\n")
        return {"ledger": str(path), "case_id": case_id, "step": step,
                "attempt": attempt, "previous": prior, "state": state}
    finally:
        if descriptor is not None:
            os.close(descriptor)
        lock.unlink(missing_ok=True)



def reconcile_event_journal(path, run_id, events):
    """Reconcile lifecycle states against an already validated observation journal.

    A matching durable event closes RUNNING/RECONCILING. Missing events after an
    interrupted RUNNING/RECONCILING attempt become OUTCOME_UNKNOWN, never a retry.
    """
    require(isinstance(events, list), "Validated events must be a list")
    ledger = _load(Path(path), run_id)
    event_keys = set()
    for event in events:
        require(isinstance(event, dict) and event.get("run_id") == run_id,
                "Reconciliation received an event for another run")
        key = (event.get("case_id"), event.get("step"), event.get("attempt"))
        require(isinstance(key[0], str) and type(key[1]) is int and type(key[2]) is int,
                "Reconciliation received an invalid event identity")
        event_keys.add(key)
    latest = {}
    latest_digests = {}
    known = set()
    for item in ledger["transitions"]:
        key = (item["case_id"], item["step"], item["attempt"])
        known.add(key)
        latest[(key[0], key[1])] = (key, item["state"])
        latest_digests[key] = item.get("plan_digest")
    changes, warnings = [], []
    for (case_id, step), (key, state) in sorted(latest.items()):
        has_event = key in event_keys
        matching_event = next((event for event in events
                               if (event["case_id"], event["step"], event["attempt"]) == key), None)
        if has_event:
            recorded_digest = latest_digests.get(key)
            if recorded_digest is not None:
                require(matching_event.get("plan_digest") == recorded_digest,
                        f"Lifecycle/event plan_digest conflict for {case_id} step {step} attempt {key[2]}")
            if state == "PENDING" and matching_event.get('status') in ('BLOCK', 'NOT RUN'):
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="OBSERVATION_RECORDED",
                    reason="event_recorded: validated nonexecution event recovered from durable journal",
                    plan_digest=latest_digests.get(key)))
            elif state == "RUNNING":
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="OBSERVATION_RECORDED",
                    reason="event_recorded: validated matching event recovered from durable journal",
                    plan_digest=latest_digests.get(key)))
            elif state == "RECONCILING":
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="OBSERVATION_RECORDED",
                    reason="verified_and_recorded: validated matching event recovered from durable journal",
                    plan_digest=latest_digests.get(key)))
            elif state == "OUTCOME_UNKNOWN":
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="RECONCILING",
                    reason="reconciliation_started: matching durable event found during crash recovery",
                    plan_digest=latest_digests.get(key)))
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="OBSERVATION_RECORDED",
                    reason="verified_and_recorded: validated matching event recovered from durable journal",
                    plan_digest=latest_digests.get(key)))
            elif state == "OBSERVATION_RECORDED":
                pass
            else:
                raise ValueError(
                    f"Lifecycle/event conflict for {case_id} step {step} attempt {key[2]}: "
                    f"state {state} already terminal or not started but event exists")
        else:
            if state in ("RUNNING", "RECONCILING"):
                changes.append(transition(
                    path, run_id=run_id, case_id=case_id, step=step, attempt=key[2],
                    state="OUTCOME_UNKNOWN",
                    reason="crash_recovery: no matching durable observation; side-effect outcome must be reconciled",
                    plan_digest=latest_digests.get(key)))
            elif state == "OBSERVATION_RECORDED":
                raise ValueError(
                    f"Lifecycle/event conflict: OBSERVATION_RECORDED has no event for "
                    f"{case_id} step {step} attempt {key[2]}")
    orphan_events = sorted(event_keys - known)
    if orphan_events:
        warnings.append({"untracked_events": [
            {"case_id": cid, "step": step, "attempt": attempt}
            for cid, step, attempt in orphan_events]})
    return {"changes": changes, "warnings": warnings,
            "current": current_states(path, run_id)}

def current_states(path, run_id):
    """Return only the latest attempt for each case/step; full history remains in the ledger."""
    ledger = _load(Path(path), run_id)
    current = {}
    for item in ledger["transitions"]:
        key = (item["case_id"], item["step"])
        prior = current.get(key)
        if prior is None or item["attempt"] >= prior["attempt"]:
            current[key] = {"case_id": key[0], "step": key[1],
                            "attempt": item["attempt"], "state": item["state"],
                            "reason": item["reason"], "changed_at": item["changed_at"],
                            **({"plan_digest": item["plan_digest"]} if item.get("plan_digest") else {})}
    return [current[key] for key in sorted(current)]
