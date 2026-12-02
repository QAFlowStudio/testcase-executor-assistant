"""Synthetic execution lifecycle tests; no browser or business service is invoked."""
import json
import multiprocessing
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
import unittest
from pathlib import Path

from execution_state import current_states, transition, reconcile_event_journal


def _process_writer(ledger, start, results):
    start.wait()
    try:
        transition(ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="PENDING", reason="synthetic process writer")
        results.put("success")
    except (FileExistsError, ValueError) as exc:
        results.put(type(exc).__name__)


class ExecutionStateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.ledger = Path(self.temp.name) / "execution-state.json"
        self.kw = dict(run_id="synthetic-run", case_id="TC-SYN-1", step=1, attempt=1)

    def tearDown(self):
        self.temp.cleanup()

    def move(self, state, reason="synthetic test transition"):
        return transition(self.ledger, state=state, reason=reason, **self.kw)

    def test_normal_lifecycle_is_separate_from_business_verdict(self):
        for state in ("PENDING", "RUNNING", "OBSERVATION_RECORDED"):
            self.move(state, "event_recorded: synthetic event appended")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"],
                         "OBSERVATION_RECORDED")

    def test_unknown_write_requires_reconciliation_before_completion(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OUTCOME_UNKNOWN", "synthetic timeout; server outcome unknown")
        with self.assertRaisesRegex(ValueError, "Illegal execution state transition"):
            self.move("OBSERVATION_RECORDED")
        self.move("RECONCILING", "synthetic exact lookup started")
        self.move("OBSERVATION_RECORDED", "verified_and_recorded: synthetic unique object located, verified, and event appended")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"],
                         "OBSERVATION_RECORDED")

    def test_unknown_outcome_cannot_be_bypassed_by_new_attempt(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OUTCOME_UNKNOWN", "synthetic timeout")
        with self.assertRaisesRegex(ValueError, "previous attempt is terminal"):
            transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                       step=1, attempt=2, state="PENDING", reason="synthetic retry")

    def test_new_attempt_requires_terminal_previous_attempt(self):
        self.move("PENDING")
        self.move("RUNNING")
        with self.assertRaisesRegex(ValueError, "previous attempt is terminal"):
            transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                       step=1, attempt=2, state="PENDING", reason="synthetic retry")
        self.move("BLOCKED", "synthetic prerequisite unavailable")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=2, state="PENDING", reason="synthetic prerequisite restored")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[-1]["attempt"], 2)

    def test_terminal_state_cannot_be_rewritten(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OBSERVATION_RECORDED", "event_recorded: synthetic event appended")
        with self.assertRaisesRegex(ValueError, "Illegal execution state transition"):
            self.move("BLOCKED")

    def test_reconciliation_cannot_be_closed_as_blocked_while_outcome_is_unknown(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OUTCOME_UNKNOWN", "synthetic timeout")
        self.move("RECONCILING", "synthetic exact lookup")
        with self.assertRaisesRegex(ValueError, "Illegal execution state transition"):
            self.move("BLOCKED", "could not find object in stale list")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"], "RECONCILING")

    def test_observation_recorded_requires_event_append_reason(self):
        self.move("PENDING")
        self.move("RUNNING")
        with self.assertRaisesRegex(ValueError, "event_recorded"):
            self.move("OBSERVATION_RECORDED", "agent believes it finished")
        self.move("OBSERVATION_RECORDED", "event_recorded: validated event appended")

    def test_retry_after_reconciliation_requires_explicit_safety_basis(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OUTCOME_UNKNOWN", "synthetic timeout")
        self.move("RECONCILING", "synthetic exact lookup")
        with self.assertRaisesRegex(ValueError, "confirmed_not_committed"):
            self.move("RUNNING", "we did not see it in list")
        self.move("RUNNING", "confirmed_not_committed: authoritative transaction lookup shows no commit")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"], "RUNNING")

    def test_state_query_returns_latest_attempt_only(self):
        self.move("PENDING")
        self.move("BLOCKED", "synthetic first attempt blocked")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=2, state="PENDING", reason="synthetic retry after prerequisite restored")
        current = current_states(self.ledger, "synthetic-run")
        self.assertEqual(len(current), 1)
        self.assertEqual((current[0]["attempt"], current[0]["state"]), (2, "PENDING"))
        history = json.loads(self.ledger.read_text(encoding="utf-8"))["transitions"]
        self.assertEqual(len(history), 3)

    def test_crash_reconciliation_marks_missing_event_unknown(self):
        self.move("PENDING")
        self.move("RUNNING")
        result = reconcile_event_journal(self.ledger, "synthetic-run", [])
        self.assertEqual(result["changes"][0]["state"], "OUTCOME_UNKNOWN")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"], "OUTCOME_UNKNOWN")

    def test_crash_reconciliation_recovers_matching_durable_event(self):
        self.move("PENDING")
        self.move("RUNNING")
        events = [{"run_id": "synthetic-run", "case_id": "TC-SYN-1",
                   "step": 1, "attempt": 1, "status": "PASS"}]
        result = reconcile_event_journal(self.ledger, "synthetic-run", events)
        self.assertEqual(result["changes"][0]["state"], "OBSERVATION_RECORDED")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"],
                         "OBSERVATION_RECORDED")

    def test_crash_reconciliation_resolves_unknown_when_matching_event_exists(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OUTCOME_UNKNOWN", "synthetic timeout")
        events = [{"run_id": "synthetic-run", "case_id": "TC-SYN-1",
                   "step": 1, "attempt": 1, "status": "PASS"}]
        result = reconcile_event_journal(self.ledger, "synthetic-run", events)
        self.assertEqual([item["state"] for item in result["changes"]],
                         ["RECONCILING", "OBSERVATION_RECORDED"])
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"],
                         "OBSERVATION_RECORDED")

    def test_reconciliation_rejects_event_from_different_plan_revision(self):
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="PENDING", reason="synthetic plan",
                   plan_digest="sha256:approved-plan")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="RUNNING", reason="synthetic start",
                   plan_digest="sha256:approved-plan")
        events = [{"run_id": "synthetic-run", "case_id": "TC-SYN-1",
                   "step": 1, "attempt": 1, "status": "PASS",
                   "plan_digest": "sha256:other-plan"}]
        with self.assertRaisesRegex(ValueError, "plan_digest conflict"):
            reconcile_event_journal(self.ledger, "synthetic-run", events)
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"], "RUNNING")

    def test_reconciliation_accepts_event_from_bound_plan_revision(self):
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="PENDING", reason="synthetic plan",
                   plan_digest="sha256:approved-plan")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="RUNNING", reason="synthetic start",
                   plan_digest="sha256:approved-plan")
        events = [{"run_id": "synthetic-run", "case_id": "TC-SYN-1",
                   "step": 1, "attempt": 1, "status": "PASS",
                   "plan_digest": "sha256:approved-plan"}]
        reconcile_event_journal(self.ledger, "synthetic-run", events)
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["state"],
                         "OBSERVATION_RECORDED")

    def test_crash_reconciliation_rejects_recorded_state_without_event(self):
        self.move("PENDING")
        self.move("RUNNING")
        self.move("OBSERVATION_RECORDED", "event_recorded: synthetic event appended")
        with self.assertRaisesRegex(ValueError, "has no event"):
            reconcile_event_journal(self.ledger, "synthetic-run", [])

    def test_crash_reconciliation_reports_untracked_legacy_event(self):
        self.move("PENDING")
        events = [{"run_id": "synthetic-run", "case_id": "TC-SYN-1",
                   "step": 1, "attempt": 2, "status": "PASS"}]
        result = reconcile_event_journal(self.ledger, "synthetic-run", events)
        self.assertEqual(result["warnings"][0]["untracked_events"][0]["case_id"], "TC-SYN-1")

    def test_assessment_digest_is_immutable_within_attempt(self):
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="PENDING", reason="synthetic plan",
                   plan_digest="sha256:plan-a")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="RUNNING", reason="synthetic start",
                   plan_digest="sha256:plan-a")
        with self.assertRaisesRegex(ValueError, "plan_digest cannot change"):
            transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                       step=1, attempt=1, state="OUTCOME_UNKNOWN", reason="synthetic timeout",
                       plan_digest="sha256:plan-b")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["plan_digest"],
                         "sha256:plan-a")

    def test_new_attempt_can_bind_a_new_assessment_revision(self):
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="PENDING", reason="synthetic plan",
                   plan_digest="sha256:plan-a")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=1, state="BLOCKED", reason="synthetic prerequisite unavailable",
                   plan_digest="sha256:plan-a")
        transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                   step=1, attempt=2, state="PENDING", reason="new approved revision",
                   plan_digest="sha256:plan-b")
        self.assertEqual(current_states(self.ledger, "synthetic-run")[0]["plan_digest"],
                         "sha256:plan-b")

    def test_two_concurrent_writers_cannot_lose_ledger_updates(self):
        barrier = threading.Barrier(2)
        def writer():
            barrier.wait()
            try:
                transition(self.ledger, run_id="synthetic-run", case_id="TC-SYN-1",
                           step=1, attempt=1, state="PENDING", reason="synthetic concurrent writer")
                return "success"
            except (FileExistsError, ValueError):
                return "rejected"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: writer(), range(2)))
        self.assertEqual(results.count("success"), 1)
        self.assertEqual(results.count("rejected"), 1)
        history = json.loads(self.ledger.read_text(encoding="utf-8"))["transitions"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["state"], "PENDING")

    def test_separate_processes_cannot_lose_lifecycle_updates(self):
        context = multiprocessing.get_context("spawn")
        start = context.Event()
        results = context.Queue()
        workers = [context.Process(target=_process_writer,
                                   args=(str(self.ledger), start, results))
                   for _ in range(2)]
        for worker in workers:
            worker.start()
        start.set()
        outcomes = [results.get(timeout=20) for _ in workers]
        for worker in workers:
            worker.join(timeout=20)
            if worker.is_alive():
                worker.terminate()
                worker.join()
                self.fail("Lifecycle writer process did not terminate")
            self.assertEqual(worker.exitcode, 0)
        self.assertEqual(outcomes.count("success"), 1)
        self.assertEqual(len(outcomes), 2)
        history = json.loads(self.ledger.read_text(encoding="utf-8"))["transitions"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["state"], "PENDING")

    def test_concurrent_writer_lock_is_respected(self):
        lock = self.ledger.with_name(self.ledger.name + ".lock")
        lock.write_text("synthetic active writer", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            self.move("PENDING")
        self.assertEqual(lock.read_text(encoding="utf-8"), "synthetic active writer")
        self.assertFalse(self.ledger.exists())

    def test_tampered_or_wrong_run_ledger_is_rejected(self):
        self.move("PENDING")
        with self.assertRaisesRegex(ValueError, "run_id mismatch"):
            current_states(self.ledger, "different-run")
        value = json.loads(self.ledger.read_text(encoding="utf-8"))
        value["transitions"][0]["state"] = "FAILED"
        self.ledger.write_text(json.dumps(value), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Invalid execution state"):
            current_states(self.ledger, "synthetic-run")


if __name__ == "__main__":
    unittest.main()
