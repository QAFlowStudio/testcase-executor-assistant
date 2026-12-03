"""Synthetic regressions for locally reviewed upstream changes; no product access."""
import copy
import io
import json
import sys
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from unittest.mock import patch

import execution_records as records
import test_execution_records as record_fixtures
import test_record_protocol as protocol_fixtures
import test_evaluate_agent_behavior as gate_fixtures
from evaluate_agent_behavior import evaluate


@contextmanager
def fixture(cls):
    value = cls()
    value.setUp()
    try:
        yield value
    finally:
        value.tearDown()


def cli(arguments):
    output = io.StringIO()
    with patch.object(sys, 'argv', ['execution_records.py', *arguments]):
        with redirect_stdout(output), redirect_stderr(output):
            code = records.main()
    return code, output.getvalue()


class ReviewRegressions(unittest.TestCase):
    def test_blocked_and_referred_steps_can_be_tracked_without_running(self):
        with fixture(record_fixtures.ExecutionRecordsTests) as f:
            for decision, route, state in (('blocked', 'undetermined', 'BLOCKED'),
                                           ('refer', 'manual', 'NOT RUN')):
                with self.subTest(decision=decision):
                    items = copy.deepcopy(f.assessment['items'])
                    items[0].update(decision=decision, route=route, recommended_owner='synthetic QA',
                                    next_action='provide the missing synthetic prerequisite')
                    f.make_assessment(items)
                    ledger = f.root / f'{decision}-ledger.json'
                    args = ['transition', '--ledger', str(ledger), '--manifest', str(f.manifest_path),
                            '--assessment', str(f.assessment_path), '--run-id', 'fixture-run',
                            '--case-id', 'TC-001', '--step', '1', '--attempt', '1']
                    for target in ('PENDING', state):
                        code, output = cli([*args, '--state', target, '--reason', 'synthetic nonexecution'])
                        self.assertEqual(code, 0, output)
                    self.assertEqual(records.current_states(ledger, 'fixture-run')[0]['state'], state)

    def test_append_preserves_evidence_named_like_old_validation_file(self):
        with fixture(record_fixtures.ExecutionRecordsTests) as f:
            collision = f.events.with_name(f.events.name + '.validation.tmp')
            original = b'SYNTHETIC original assertion evidence'
            collision.write_bytes(original)
            f.append(f.event(evidence=[str(collision)]))
            self.assertEqual(collision.read_bytes(), original)
            self.assertEqual(len(f.load_events()), 1)

    def test_single_zero_scenario_cannot_pass_by_averaging(self):
        with fixture(gate_fixtures.AgentBehaviorGateTests) as f:
            f.scorecard['agents']['codex']['scenarios'][0]['score'] = 0
            result = evaluate(f.scorecard, f.root)
            self.assertFalse(result['release_allowed'])
            self.assertEqual(result['agents']['codex']['critical_zero_scenarios'], ['F01'])

    def nonexecution_run(self, recover):
        with fixture(protocol_fixtures.ProtocolTests) as f:
            ledger = f.root / 'execution-state.json'
            def move(step, state):
                return cli(['transition', '--ledger', str(ledger), '--manifest', str(f.manifest_path),
                            '--assessment', str(f.plan_path), '--events', str(f.events),
                            '--run-id', 'synthetic-run', '--case-id', 'TC-SYN-1', '--step', str(step),
                            '--attempt', '1', '--state', state, '--reason', 'event_recorded: synthetic observation'])
            self.assertEqual(move(1, 'PENDING')[0], 0)
            self.assertEqual(move(1, 'RUNNING')[0], 0)
            f.append(f.event())
            self.assertEqual(move(1, 'OBSERVATION_RECORDED')[0], 0)
            self.assertEqual(move(2, 'PENDING')[0], 0)
            f.append({'run_id': 'synthetic-run', 'case_id': 'TC-SYN-1', 'step': 2, 'attempt': 1,
                      'status': 'BLOCK', 'method': 'none', 'actual': 'synthetic prerequisite missing',
                      'reason': 'synthetic environment unavailable', 'evidence': [],
                      'observed_at': '2026-12-03T09:00:00+08:00'})
            if recover:
                code, output = cli(['resume', '--ledger', str(ledger), '--manifest', str(f.manifest_path),
                                    '--assessment', str(f.plan_path), '--events', str(f.events)])
                self.assertEqual(code, 0, output)
                self.assertEqual(json.loads(output)['automatic_business_retries'], 0)
            else:
                code, output = move(2, 'OBSERVATION_RECORDED')
                self.assertEqual(code, 0, output)
            review = f.review([{'description': 'synthetic environment is unavailable',
                               'refs': [{'case_id': 'TC-SYN-1', 'step': 2}],
                               'category': 'environment', 'owner': 'synthetic QA',
                               'next_action': 'restore the synthetic environment'}])
            result = records.report(f.args(lifecycle=str(ledger), final=True, review=str(review)))
            self.assertEqual(result['closure']['state'], 'finished_with_gaps')

    def test_nonexecution_event_can_close_plan_bound_pending_and_finalize(self):
        self.nonexecution_run(recover=False)

    def test_resume_recovers_nonexecution_event_without_business_replay(self):
        self.nonexecution_run(recover=True)

    def test_pending_cannot_close_a_pass_event_without_running(self):
        with fixture(protocol_fixtures.ProtocolTests) as f:
            ledger = f.root / 'execution-state.json'
            common = ['transition', '--ledger', str(ledger), '--manifest', str(f.manifest_path),
                      '--assessment', str(f.plan_path), '--events', str(f.events),
                      '--run-id', 'synthetic-run', '--case-id', 'TC-SYN-1', '--step', '1', '--attempt', '1']
            self.assertEqual(cli([*common, '--state', 'PENDING', '--reason', 'synthetic registered'])[0], 0)
            f.append(f.event())
            code, output = cli([*common, '--state', 'OBSERVATION_RECORDED',
                                '--reason', 'event_recorded: synthetic PASS'])
            self.assertEqual(code, 2, output)
            self.assertIn('judged observations require RUNNING', output)
            self.assertEqual(records.current_states(ledger, 'synthetic-run')[0]['state'], 'PENDING')


if __name__ == '__main__':
    unittest.main()
