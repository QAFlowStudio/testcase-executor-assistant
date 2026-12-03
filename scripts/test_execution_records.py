"""Local helper regression fixtures. Synthetic events are not browser executions."""
import argparse
import base64
import copy
import io
import sys
import json
import tempfile
import unittest
import zipfile
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from contextlib import redirect_stderr, redirect_stdout

from execution_state import (transition as transition_execution_state, current_states,
                             reconcile_event_journal)

import execution_records as records


class CaseStates(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.states = []
        self.hrefs = []
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'details' and values.get('class') == 'case':
            self.states.append(values['data-status'])
        if tag == 'a' and 'href' in values:
            self.hrefs.append(values['href'])


class ExecutionRecordsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.source = self.root / 'cases.json'
        records.write_json(self.source, {'cases': [
            {'id': f'TC-{n:03}', 'title': f'示例{n}', 'preconditions': [],
             'steps': [{'action': f'操作{s}', 'expected': f'结果{s}'} for s in (1, 2)]}
            for n in (1, 2)]})
        self.manifest_path = self.root / 'manifest.json'
        self.prepare(self.source, self.manifest_path)
        self.manifest = records.read_json(self.manifest_path)
        self.assessment_path = self.root / 'assessment.json'
        self.make_assessment()
        self.events = self.root / 'events.jsonl'
        self.batch = self.root / '本批观察.json'
        self.evidence = self.root / '观察证据.txt'
        self.evidence.write_text('SYNTHETIC helper fixture; no browser execution claimed.', encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

    def run_cli(self, arguments):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['execution_records.py', *arguments]):
            with redirect_stdout(output), redirect_stderr(output):
                result = records.main()
        return result, output.getvalue()

    def lifecycle_ledger(self):
        ledger = self.root / 'execution-state.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic plan')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='RUNNING', reason='synthetic action')
        return ledger

    def test_reconcile_cli_handles_absent_event_journal_conservatively(self):
        ledger = self.lifecycle_ledger()
        missing_events = self.root / 'not-created-events.jsonl'
        result, output = self.run_cli([
            'reconcile', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--events', str(missing_events), '--assessment', str(self.assessment_path)
        ])
        self.assertEqual(result, 0, output)
        self.assertEqual(current_states(ledger, 'fixture-run')[0]['state'], 'OUTCOME_UNKNOWN')

    def test_current_results_keep_execution_state_separate_from_business_verdict(self):
        self.append([self.event(case='TC-001', step=1), self.event(case='TC-001', step=2)])
        ledger = self.root / 'report-lifecycle.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic initial attempt')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='RUNNING', reason='synthetic initial run')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='OBSERVATION_RECORDED',
                                   reason='event_recorded: synthetic event appended')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=2, state='PENDING', reason='synthetic partial retest')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=2, attempt=1, state='PENDING', reason='synthetic initial attempt')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=2, attempt=1, state='RUNNING', reason='synthetic initial run')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=2, attempt=1, state='OBSERVATION_RECORDED',
                                   reason='event_recorded: synthetic event appended')
        result = records.current_results(self.manifest, self.load_events(), self.assessment,
                                         current_states(ledger, 'fixture-run'))[0]
        self.assertEqual(result['attempt'], 2)
        self.assertEqual([step['status'] for step in result['steps']], ['NOT RUN', 'NOT RUN'])
        self.assertEqual(result['steps'][0]['execution_state'], 'PENDING')
        self.assertEqual(result['steps'][1]['execution_state'], 'NOT RUN IN CURRENT CASE ATTEMPT')

    def test_html_report_displays_lifecycle_state_separately(self):
        self.append([self.event(case='TC-001', step=1)])
        ledger = self.root / 'html-lifecycle.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic plan')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='RUNNING', reason='synthetic action')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='OBSERVATION_RECORDED',
                                   reason='event_recorded: synthetic event appended')
        self.report(lifecycle=str(ledger))
        body = (self.root / 'report/execution-report.html').read_text(encoding='utf-8')
        self.assertIn('执行过程状态', body)
        self.assertIn('OBSERVATION_RECORDED', body)
        self.assertIn('执行生命周期', body)

    def test_final_validation_rejects_unresolved_lifecycle_attempt(self):
        ledger = self.root / 'final-lifecycle.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic pending work')
        args = argparse.Namespace(manifest=str(self.manifest_path),
                                  events=str(self.events) if self.events.exists() else None,
                                  assessment=str(self.assessment_path), context=None, review=None,
                                  final=True, stopped=False, lifecycle=str(ledger))
        with self.assertRaisesRegex(ValueError, 'Cannot finalize'):
            records.validate(args)

    def test_resume_plan_initializes_only_untracked_execute_steps(self):
        plan = records.build_resume_plan(self.manifest, self.assessment, [], [])
        rows = [row for row in plan['steps'] if row['assessment_decision'] == 'execute']
        self.assertTrue(rows)
        self.assertTrue(all(row['next_action'] == 'INITIALIZE_PENDING' for row in rows))
        self.assertEqual(plan['automatic_business_retries'], 0)

    def test_resume_plan_never_retries_unknown_outcomes(self):
        ledger = self.lifecycle_ledger()
        reconciliation = reconcile_event_journal(ledger, 'fixture-run', [])
        plan = records.build_resume_plan(self.manifest, self.assessment,
                                         current_states(ledger, 'fixture-run'), [])
        row = next(item for item in plan['steps'] if item['case_id'] == 'TC-001' and item['step'] == 1)
        self.assertEqual(row['lifecycle_state'], 'OUTCOME_UNKNOWN')
        self.assertEqual(row['next_action'], 'RECONCILE_AUTHORITATIVE_STATE_NO_RETRY')
        self.assertEqual(plan['automatic_business_retries'], 0)

    def test_resume_plan_reads_business_verdict_only_after_event_recorded(self):
        ledger = self.lifecycle_ledger()
        event = self.event(case='TC-001', step=1, attempt=1, status='PASS')
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='OBSERVATION_RECORDED',
                                   reason='event_recorded: synthetic event appended')
        plan = records.build_resume_plan(self.manifest, self.assessment,
                                         current_states(ledger, 'fixture-run'), [event])
        row = next(item for item in plan['steps'] if item['case_id'] == 'TC-001' and item['step'] == 1)
        self.assertEqual(row['next_action'], 'READ_BUSINESS_VERDICT')
        self.assertEqual(row['business_status'], 'PASS')

    def test_resume_plan_does_not_resume_pending_step_without_current_assessment(self):
        ledger = self.root / 'pending-ledger.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic plan')
        plan = records.build_resume_plan(self.manifest, None,
                                         current_states(ledger, 'fixture-run'), [])
        row = next(item for item in plan['steps'] if item['case_id'] == 'TC-001' and item['step'] == 1)
        self.assertEqual(row['next_action'], 'ASSESS_PLAN_BEFORE_EXECUTION')

    def test_resume_plan_marks_untouched_steps_not_run_in_latest_case_attempt(self):
        states = [
            {'case_id': 'TC-001', 'step': 1, 'attempt': 2, 'state': 'PENDING'},
            {'case_id': 'TC-001', 'step': 2, 'attempt': 1, 'state': 'OBSERVATION_RECORDED'},
        ]
        plan = records.build_resume_plan(self.manifest, self.assessment, states, [])
        row = next(item for item in plan['steps'] if item['case_id'] == 'TC-001' and item['step'] == 2)
        self.assertEqual(row['attempt'], 2)
        self.assertEqual(row['lifecycle_state'], 'NOT RUN IN CURRENT CASE ATTEMPT')
        self.assertEqual(row['next_action'], 'RECORD_NOT_RUN_FOR_CURRENT_CASE_ATTEMPT')

    def test_resume_plan_flags_plan_revision_mismatch(self):
        ledger = self.root / 'bound-ledger.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-001',
                                   step=1, attempt=1, state='PENDING', reason='synthetic plan',
                                   plan_digest='sha256:old-revision')
        plan = records.build_resume_plan(self.manifest, self.assessment,
                                         current_states(ledger, 'fixture-run'), [])
        row = next(item for item in plan['steps'] if item['case_id'] == 'TC-001' and item['step'] == 1)
        self.assertEqual(row['next_action'], 'PLAN_REVISION_MISMATCH_REQUIRES_NEW_ATTEMPT')

    def test_resume_cli_reconciles_crash_and_reports_no_automatic_retry(self):
        ledger = self.lifecycle_ledger()
        missing_events = self.root / 'resume-no-events.jsonl'
        result, output = self.run_cli([
            'resume', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--events', str(missing_events), '--assessment', str(self.assessment_path)
        ])
        self.assertEqual(result, 0, output)
        states = current_states(ledger, 'fixture-run')
        self.assertEqual(states[0]['state'], 'OUTCOME_UNKNOWN')
        payload = json.loads(output)
        self.assertEqual(payload['automatic_business_retries'], 0)
        row = next(item for item in payload['steps']
                   if item['case_id'] == 'TC-001' and item['step'] == 1)
        self.assertEqual(row['next_action'], 'RECONCILE_AUTHORITATIVE_STATE_NO_RETRY')

    def test_cli_rejects_ledger_identity_outside_manifest(self):
        ledger = self.root / 'foreign-execution-state.json'
        transition_execution_state(ledger, run_id='fixture-run', case_id='TC-FOREIGN',
                                   step=1, attempt=1, state='PENDING', reason='synthetic foreign state')
        result, output = self.run_cli([
            'state', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--run-id', 'fixture-run'
        ])
        self.assertEqual(result, 2)
        self.assertIn('outside manifest', output)

    def test_cli_cannot_start_a_step_blocked_by_assessment(self):
        items = [{'case_id': case['id'], 'steps': [step['number'] for step in case['steps']],
                  'decision': 'execute', 'route': 'web_ui',
                  'reason': 'synthetic execution scope', 'basis': 'synthetic approved test contract'}
                 for case in self.manifest['cases']]
        items[0].update(decision='blocked', route='undetermined',
                        recommended_owner='synthetic owner',
                        next_action='resolve synthetic prerequisite')
        self.make_assessment(items)
        ledger = self.root / 'blocked-ledger.json'
        result, output = self.run_cli([
            'transition', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--assessment', str(self.assessment_path), '--run-id', 'fixture-run',
            '--case-id', 'TC-001', '--step', '1', '--attempt', '1',
            '--state', 'RUNNING', '--reason', 'synthetic attempt'
        ])
        self.assertEqual(result, 2)
        self.assertIn('Only an execute-approved', output)
        self.assertEqual(current_states(ledger, 'fixture-run'), [])

    def test_cli_refuses_recorded_state_without_event_journal(self):
        ledger = self.lifecycle_ledger()
        result, output = self.run_cli([
            'transition', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--run-id', 'fixture-run', '--case-id', 'TC-001', '--step', '1', '--attempt', '1',
            '--state', 'OBSERVATION_RECORDED', '--reason', 'event_recorded: claimed event',
            '--assessment', str(self.assessment_path)
        ])
        self.assertEqual(result, 2)
        self.assertIn('--events', output)
        self.assertEqual(current_states(ledger, 'fixture-run')[0]['state'], 'RUNNING')

    def test_cli_requires_exact_matching_event_attempt(self):
        ledger = self.lifecycle_ledger()
        self.append([self.event(case='TC-001', step=1, attempt=2)])
        result, output = self.run_cli([
            'transition', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--run-id', 'fixture-run', '--case-id', 'TC-001', '--step', '1', '--attempt', '1',
            '--state', 'OBSERVATION_RECORDED', '--reason', 'event_recorded: wrong attempt',
            '--events', str(self.events), '--assessment', str(self.assessment_path)
        ])
        self.assertEqual(result, 2)
        self.assertIn('No validated observation event matches', output)
        self.assertEqual(current_states(ledger, 'fixture-run')[0]['state'], 'RUNNING')

    def test_cli_accepts_matching_validated_event(self):
        ledger = self.lifecycle_ledger()
        self.append([self.event(case='TC-001', step=1, attempt=1)])
        result, output = self.run_cli([
            'transition', '--ledger', str(ledger), '--manifest', str(self.manifest_path),
            '--run-id', 'fixture-run', '--case-id', 'TC-001', '--step', '1', '--attempt', '1',
            '--state', 'OBSERVATION_RECORDED', '--reason', 'event_recorded: validated event appended',
            '--events', str(self.events), '--assessment', str(self.assessment_path)
        ])
        self.assertEqual(result, 0, output)
        self.assertEqual(current_states(ledger, 'fixture-run')[0]['state'], 'OBSERVATION_RECORDED')


    def make_assessment(self, items=None):
        if items is None:
            items = [{'case_id': c['id'], 'steps': [s['number'] for s in c['steps']],
                      'decision': 'execute', 'route': 'web_ui',
                      'reason': '合成页面交互验证目标', 'basis': '合成用例及测试页面说明'}
                     for c in self.manifest['cases']]
        else:
            items=copy.deepcopy(items)
            for item in items:
                # These fixtures change only execution route; explicit check mapping has its own tests below.
                item.pop('checks', None)
        self.assessment = records.normalize_assessment({'schema_version': 1, 'run_id': 'fixture-run',
                                                       'items': items}, self.manifest)
        records.write_json(self.assessment_path, self.assessment)

    def load_events(self):
        return records.load_events(self.events, self.manifest, self.assessment)

    def prepare(self, source, output, **kwargs):
        args = dict(source=str(source), out=str(output), base_url='https://test.example.com',
                    run_id='fixture-run', case_id=None, sheet=None, header_row=1,
                    original_source=None, role='测试角色', build=None)
        args.update(kwargs)
        return records.prepare(argparse.Namespace(**args))

    def event(self, case='TC-001', step=1, status='PASS', attempt=1, **kwargs):
        value = dict(run_id='fixture-run', case_id=case, step=step, attempt=attempt, status=status,
                     actual='合成观察：列表已显示对应记录', observed_at='2026-12-02T11:00:00+08:00',
                     ui_observed=status in ('PASS', 'FAIL'), evidence=[self.evidence.name])
        if status in ('BLOCK', 'NOT RUN'):
            value['reason'] = '合成前提不可用'
        value.update(kwargs)
        if status in ('PASS', 'FAIL') and self.manifest.get('record_protocol', 1) >= 2:
            item=next(i for i in self.assessment['items'] if i['case_id']==case and step in i['steps'])
            checks=item.get('checks', [])
            if checks:
                value['checks']=[{'id':c['id'],'status':status,'actual':'合成检查实际结果',
                                 'observations':[{'layer':layer,'actual':'SYNTHETIC layer observation',
                                                  'evidence':value['evidence']} for layer in c['layers']]}
                                for c in checks if c['step']==step]
        return value

    def append(self, events):
        records.write_json(self.batch, events)
        return records.append_events(argparse.Namespace(manifest=str(self.manifest_path),
                                    events=str(self.events), input=str(self.batch),
                                    assessment=str(self.assessment_path) if self.assessment_path else None))

    def report(self, **kwargs):
        args = dict(manifest=str(self.manifest_path), events=str(self.events) if self.events.exists() else None,
                    out_dir=str(self.root/'report'), context=None, workbook_mode='copy', bundle=False,
                    assessment=str(self.assessment_path) if self.assessment_path else None)
        args.update(kwargs)
        return records.report(argparse.Namespace(**args))

    def context(self):
        target = self.root/'context.json'
        records.write_json(target, {'run_id': 'fixture-run', 'allowed_origins': ['https://test.example.com'],
                                   'excluded_systems': ['另一管理系统'], 'data_policy': '保留供人工核对',
                                   'data': [{'alias': '场景A/样本', 'id': 'DATA-1', 'case_ids': ['TC-001'],
                                             'source_ui': '管理 > 新增', 'final_state': '已保存', 'retained': True}]})
        return target

    def workbook(self, name='cases.xlsx'):
        from openpyxl import Workbook
        from openpyxl.worksheet.datavalidation import DataValidation
        path = self.root/name
        wb = Workbook(); ws = wb.active; ws.title='测试用例'
        ws.append(['用例编号', '用例标题', '优先级', '用例类型', '标识', '用例内容', '预期结果', '执行结果', '备注'])
        for n in (1, 2):
            ws.append([f'TC-{n:03}', f'示例{n}', 'P1', '功能用例', '前提条件', '允许的测试账号'])
            for step in (1, 2):
                ws.append([None, None, None, None, '步骤', f'操作{step}', f'结果{step}', 'NOT RUN', '原备注'])
        ws.freeze_panes='A2'; ws.auto_filter.ref='A1:I7'; ws.column_dimensions['I'].width=12
        validation=DataValidation(type='list',formula1='"NOT RUN,PASS,FAIL,BLOCK"')
        ws.add_data_validation(validation);validation.add('H3:H7')
        wb.create_sheet('原辅助页')['A1']='=1+1'
        wb.save(path);wb.close()
        return path

    def use_workbook(self):
        source=self.workbook();manifest=self.root/'xlsx-manifest.json'
        self.prepare(source,manifest)
        self.source=source;self.manifest_path=manifest;self.manifest=records.read_json(manifest)
        self.make_assessment()

    def test_utf8_append_and_readback(self):
        self.append([self.event()])
        self.assertIn('合成观察'.encode('utf-8'), self.events.read_bytes())
        loaded=self.load_events()
        self.assertEqual(loaded[0]['actual'],'合成观察：列表已显示对应记录')
        self.assertEqual(loaded[0]['evidence'],[str(self.evidence)])

    def test_rejected_batch_never_partially_appends(self):
        self.append(self.event());before=self.events.read_bytes()
        with self.assertRaisesRegex(ValueError,'Wrong run'):
            self.append([self.event(step=2),self.event(case='TC-002',run_id='other')])
        self.assertEqual(self.events.read_bytes(),before)
        self.assertFalse(self.events.with_name('events.jsonl.lock').exists())

    def test_duplicate_refused_without_overwriting(self):
        self.append(self.event());before=self.events.read_bytes()
        with self.assertRaisesRegex(ValueError,'Duplicate observation'):
            self.append(self.event())
        self.assertEqual(self.events.read_bytes(),before)

    def test_lock_contains_owner_metadata_while_journal_is_validated(self):
        original = records.load_events
        lock = self.events.with_name('events.jsonl.lock')
        observed = {}

        def inspect_lock(path, manifest, assessment=None):
            observed.update(json.loads(lock.read_text(encoding='utf-8')))
            return original(path, manifest, assessment)

        with patch.object(records, 'load_events', side_effect=inspect_lock):
            self.append(self.event())
        self.assertEqual(observed['run_id'], 'fixture-run')
        self.assertEqual(observed['events'], str(self.events))
        self.assertEqual(observed['pid'], __import__('os').getpid())
        self.assertIn('created_at', observed)
        self.assertFalse(lock.exists())

    def test_other_writer_lock_is_respected(self):
        lock=self.events.with_name('events.jsonl.lock');lock.write_text('another writer')
        with self.assertRaises(FileExistsError):self.append(self.event())
        self.assertEqual(lock.read_text(),'another writer')
        self.assertFalse(self.events.exists())

    def test_no_missing_evidence_or_unobserved_pass(self):
        for event in (self.event(evidence=['missing.txt']), self.event(ui_observed=False)):
            with self.assertRaises(ValueError):self.append(event)
        self.assertFalse(self.events.exists())

    def test_no_judgment_without_expected_result(self):
        changed=copy.deepcopy(self.manifest);changed['cases'][0]['steps'][0]['expected']=''
        records.write_json(self.manifest_path,changed)
        self.manifest=changed;self.make_assessment()
        with self.assertRaisesRegex(ValueError,'missing expected'):self.append(self.event())

    def test_partial_retest_does_not_inherit_old_pass(self):
        self.append([self.event(),self.event(step=2,status='FAIL'),self.event(attempt=2)])
        current=records.current_results(self.manifest,self.load_events(),self.assessment)[0]
        self.assertEqual(current['status'],'NOT RUN')
        self.assertTrue(current['had_prior_failure'])
        self.assertEqual(current['steps'][1]['status'],'NOT RUN')

    def test_all_four_states_and_denominators(self):
        self.append([self.event(status='FAIL'), self.event(step=2,status='BLOCK')])
        result=self.report()
        self.assertEqual(result['cases'],{'PASS':0,'FAIL':1,'BLOCK':0,'NOT RUN':1})
        self.assertEqual(result['steps'],{'PASS':0,'FAIL':1,'BLOCK':1,'NOT RUN':2})
        self.assertEqual(result['pass_rate'],'0.0%')
        self.assertEqual(result['completion_rate'],'50.0%')

    def test_presentation_observation_and_shared_action_are_separate(self):
        observation={'id':'OBS-RANK','kind':'presentation','description':'等价排名表达，展示名称不同'}
        self.append([self.event(step=s,observation=observation,shared_observation_id='ACTION-1',
                                comparison_basis='已核实原预期仅要求第一名语义与顺序') for s in (1,2)])
        result=self.report()
        self.assertEqual((result['observation_groups'],result['failure_groups'],result['shared_observation_groups']),(1,0,1))
        self.assertEqual(result['cases']['PASS'],1)
        body=(self.root/'report/execution-report.md').read_text(encoding='utf-8')
        self.assertIn('等价排名表达',body);self.assertIn('不代表各用例独立',body)

    def test_failures_group_by_known_issue_id(self):
        self.append([self.event(status='FAIL',defect_id='BUG-1'),
                     self.event(case='TC-002',status='FAIL',defect_id='BUG-1')])
        result=self.report()
        self.assertEqual(result['failure_groups'],1);self.assertEqual(result['cases']['FAIL'],2)

    def test_context_data_and_retention_appear_in_report(self):
        context=self.context()
        value=records.read_json(context)
        value['data'][0]['creation_entry']='API：POST /test-records'
        records.write_json(context,value)
        result=self.report(context=str(context))
        report=Path(result['output'])
        body=(report/'execution-report.md').read_text(encoding='utf-8')
        self.assertIn('保留供人工核对',body);self.assertIn('场景A/样本',body);self.assertIn('另一管理系统',body)
        self.assertIn('API：POST /test-records',body)
        self.assertTrue((report/'test-data.json').is_file())

    def test_wrong_run_or_private_context_is_refused(self):
        for data in ({'run_id':'wrong'}, {'run_id':'fixture-run','password':'synthetic-private'}):
            path=self.root/'invalid-context.json';records.write_json(path,data)
            with self.assertRaises(ValueError):self.report(context=str(path))
        self.assertFalse((self.root/'report').exists())

    def test_plan_does_not_claim_generated_excel(self):
        self.use_workbook();self.append(self.event())
        result=self.report(workbook_mode='plan')
        self.assertTrue(result['workbook_pending'])
        output=Path(result['output']);self.assertFalse((output/'executed-cases.xlsx').exists())
        plan=records.read_json(output/'writeback-plan.json')
        self.assertEqual(plan['patches'][0]['result_cell'],'H3')
        self.assertEqual(plan['preserve']['auto_filter'],'A1:I7')
        self.assertEqual(plan['preserve']['sheets'],['测试用例','原辅助页'])

    def test_copy_preserves_native_features_and_wraps_notes(self):
        from openpyxl import load_workbook
        self.use_workbook();before=records.digest(self.source)
        self.append(self.event(actual='合成观察：'+('长说明需要完整可见；'*35)))
        result=self.report();self.assertFalse(result['workbook_pending'])
        a=load_workbook(self.source);b=load_workbook(Path(result['output'])/'executed-cases.xlsx')
        try:
            self.assertEqual(a.sheetnames,b.sheetnames)
            x,y=a['测试用例'],b['测试用例']
            self.assertEqual((x.freeze_panes,x.auto_filter.ref),(y.freeze_panes,y.auto_filter.ref))
            self.assertEqual(len(x.data_validations.dataValidation),len(y.data_validations.dataValidation))
            for row in x:
                for cell in row:
                    if cell.column<8:self.assertEqual(cell.value,y[cell.coordinate].value)
            self.assertEqual(y['H3'].value,'PASS')
            self.assertIn('\n',y['I3'].value);self.assertIn('原备注',y['I3'].value)
            self.assertGreater(y.row_dimensions[3].height,30)
            self.assertGreater(y.column_dimensions['I'].width,12)
            self.assertEqual(b['原辅助页']['A1'].value,'=1+1')
            self.assertTrue(y['I3'].alignment.wrap_text)
        finally:a.close();b.close()
        self.assertEqual(records.digest(self.source),before)

    def test_bundle_collects_only_referenced_evidence_with_portable_links(self):
        (self.root/'unrelated-private.txt').write_text('not evidence')
        self.evidence=self.root/'synthetic-evidence.txt'
        self.evidence.write_text('SYNTHETIC fixture; not a browser execution.',encoding='utf-8')
        self.append(self.event());result=self.report(bundle=True)
        with zipfile.ZipFile(result['bundle']) as archive:
            self.assertTrue(any(n.startswith('evidence/') for n in archive.namelist()))
            self.assertFalse(any('private' in n for n in archive.namelist()))
            data=json.loads(archive.read('execution-results.json'))
            link=data['cases'][0]['steps'][0]['evidence'][0]
            self.assertIn(link,archive.namelist())
            self.assertIn(link,archive.read('execution-report.md').decode('utf-8'))
            html=archive.read('execution-report.html').decode('utf-8')
            self.assertIn(link,CaseStates(html).hrefs)
            self.assertFalse(any(href.startswith('file:') for href in CaseStates(html).hrefs))
            self.assertNotIn(self.evidence.as_uri(),html)

    def test_source_change_blocks_append_and_report(self):
        self.source.write_text('{}',encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'Source changed'):self.append(self.event())
        with self.assertRaisesRegex(ValueError,'Source changed'):self.report()
        self.assertFalse(self.events.exists());self.assertFalse((self.root/'report').exists())

    def test_no_events_and_overwrite_protection(self):
        result=self.report();self.assertEqual(result['pass_rate'],'N/A')
        self.assertEqual(result['cases']['NOT RUN'],2)
        with self.assertRaisesRegex(ValueError,'new or empty'):self.report()

    def test_formula_writeback_destination_rejected(self):
        from openpyxl import load_workbook
        source=self.workbook();wb=load_workbook(source);wb['测试用例']['H3']='=1+1';wb.save(source);wb.close()
        manifest=self.root/'formula-manifest.json';self.prepare(source,manifest)
        self.manifest_path=manifest
        self.manifest=records.read_json(manifest);self.make_assessment()
        with self.assertRaisesRegex(ValueError,'formula/merged'):self.report(workbook_mode='plan')
        self.assertFalse((self.root/'report').exists())

    def test_new_run_requires_assessment_before_events_or_report(self):
        self.assessment_path=None
        with self.assertRaisesRegex(ValueError,'require --assessment'):self.append(self.event())
        with self.assertRaisesRegex(ValueError,'require --assessment'):self.report()
        self.assertFalse(self.events.exists());self.assertFalse((self.root/'report').exists())

    def test_assess_writes_bound_plan_without_events(self):
        draft=self.root/'draft.json';output=self.root/'new-plan.json'
        records.write_json(draft,{'schema_version':1,'run_id':'fixture-run','items':self.assessment['items']})
        result=records.assess(argparse.Namespace(manifest=str(self.manifest_path),input=str(draft),out=str(output)))
        self.assertEqual(result['overall'],'execute')
        self.assertEqual(result['steps'],4)
        self.assertTrue(output.with_suffix('.md').is_file())
        self.assertEqual(records.load_assessment(output,self.manifest),records.read_json(output))
        self.assertFalse(self.events.exists())

    def test_assessment_requires_complete_unique_step_coverage(self):
        items=copy.deepcopy(self.assessment['items'])
        with self.assertRaisesRegex(ValueError,'every selected step'):
            self.make_assessment(items[:1])
        with self.assertRaisesRegex(ValueError,'Duplicate assessment'):
            self.make_assessment([*items,items[0]])

    def test_assessment_rejects_unknown_steps_and_routes(self):
        for change,expected in (({'steps':[9]},'Unknown assessment'),
                                ({'route':'engineering'},'decision/route')):
            items=copy.deepcopy(self.assessment['items']);items[0].update(change)
            with self.assertRaisesRegex(ValueError,expected):self.make_assessment(items)

    def test_referral_needs_owner_reason_and_next_action(self):
        items=copy.deepcopy(self.assessment['items'])
        items[0].update(decision='refer',route='engineering')
        with self.assertRaisesRegex(ValueError,'recommended_owner'):self.make_assessment(items)
        items[0]['recommended_owner']='研发'
        with self.assertRaisesRegex(ValueError,'next_action'):self.make_assessment(items)

    def test_assessment_is_bound_to_manifest(self):
        value=records.read_json(self.manifest_path);value['cases'][0]['title']='另一个验证目标'
        records.write_json(self.manifest_path,value)
        with self.assertRaisesRegex(ValueError,'does not match'):self.append(self.event())

    def test_api_event_requires_api_observation_without_ui_requirement(self):
        items=copy.deepcopy(self.assessment['items']);items[0]['route']='api';self.make_assessment(items)
        self.append(self.event(method='api',api_observed=True,ui_observed=False,
                               actual='合成API断言：status=200，业务码OK，对象ID匹配'))
        result=self.report()
        self.assertEqual(result['executed_methods'],{'api':1})
        output=records.read_json(self.root/'report/execution-results.json')
        self.assertEqual(output['cases'][0]['steps'][0]['method'],'api')

    def test_api_observation_flag_is_not_inferred_from_ui_or_status(self):
        items=copy.deepcopy(self.assessment['items']);items[0]['route']='api';self.make_assessment(items)
        with self.assertRaisesRegex(ValueError,'API observation'):
            self.append(self.event(method='api',api_observed=False,ui_observed=True))

    def test_api_cannot_replace_planned_ui_test(self):
        with self.assertRaisesRegex(ValueError,'does not match assessment'):
            self.append(self.event(method='api',api_observed=True))

    def test_hybrid_event_needs_both_observation_flags(self):
        items=copy.deepcopy(self.assessment['items']);items[0]['route']='hybrid';self.make_assessment(items)
        with self.assertRaisesRegex(ValueError,'API observation'):
            self.append(self.event(method='hybrid',api_observed=False))
        with self.assertRaisesRegex(ValueError,'UI observation'):
            self.append(self.event(method='hybrid',api_observed=True,ui_observed=False))
        self.append(self.event(method='hybrid',api_observed=True,ui_observed=True))
        self.assertEqual(self.load_events()[0]['method'],'hybrid')

    def test_referred_steps_cannot_be_recorded_as_pass_or_fail(self):
        items=copy.deepcopy(self.assessment['items'])
        items[0].update(decision='refer',route='engineering',recommended_owner='研发',next_action='隔离数据集核对事务回滚')
        self.make_assessment(items)
        for status in ('PASS','FAIL','BLOCK'):
            with self.assertRaisesRegex(ValueError,'must remain NOT RUN'):
                self.append(self.event(status=status,method='none'))
        self.append(self.event(status='NOT RUN',method='none'))
        self.assertEqual(self.load_events()[0]['status'],'NOT RUN')

    def test_all_referrals_report_not_recommended_and_no_execution(self):
        items=copy.deepcopy(self.assessment['items'])
        for item in items:
            item.update(decision='refer',route='manual',recommended_owner='人工测试',next_action='真实设备验收并记录结果')
        self.make_assessment(items)
        self.assertEqual(self.assessment['overall'],'not_recommended')
        result=self.report()
        self.assertEqual(result['referred_steps'],4)
        self.assertEqual(result['cases']['NOT RUN'],2)
        self.assertEqual(result['executed_methods'],{})
        self.assertEqual(result['pass_rate'],'N/A')
        self.assertFalse(self.events.exists())

    def test_mixed_scope_continues_api_and_preserves_blocked_and_referred(self):
        def item(case,steps,decision,route,**extra):
            return dict(case_id=case,steps=steps,decision=decision,route=route,
                        reason='合成分析依据对应验证对象',basis='合成用例',**extra)
        self.make_assessment([item('TC-001',[1,2],'execute','api'),
                              item('TC-002',[1],'refer','product',recommended_owner='产品',next_action='明确验收口径'),
                              item('TC-002',[2],'blocked','web_ui',recommended_owner='环境负责人',next_action='提供可用测试账号')])
        self.assertEqual(self.assessment['overall'],'partial')
        self.append([self.event(step=n,method='api',api_observed=True,ui_observed=False) for n in (1,2)])
        result=self.report()
        self.assertEqual(result['cases'],{'PASS':1,'FAIL':0,'BLOCK':1,'NOT RUN':0})
        self.assertEqual(result['steps'],{'PASS':2,'FAIL':0,'BLOCK':1,'NOT RUN':1})
        self.assertEqual((result['referred_steps'],result['assessment_blocked_steps']),(1,1))
        self.assertEqual(result['completion_rate'],'50.0%')
        body=(self.root/'report/execution-report.md').read_text(encoding='utf-8')
        self.assertIn('产品',body);self.assertIn('环境负责人',body);self.assertIn('partial',body)

    def test_blocked_assessment_cannot_be_passed_without_reassessment(self):
        items=copy.deepcopy(self.assessment['items'])
        for item in items:
            item.update(decision='blocked',route='api',recommended_owner='接口负责人',next_action='提供认证条件')
        self.make_assessment(items)
        self.assertEqual(self.assessment['overall'],'blocked')
        with self.assertRaisesRegex(ValueError,'cannot be judged'):
            self.append(self.event(method='api',api_observed=True))
        self.assertEqual(self.report()['cases']['BLOCK'],2)

    def test_legacy_run_remains_readable_without_invented_assessment(self):
        self.manifest.pop('requires_assessment');self.manifest.pop('record_protocol');records.write_json(self.manifest_path,self.manifest)
        self.assessment_path=None
        self.append(self.event())
        result=self.report()
        self.assertEqual(result['executed_methods'],{'web_ui':1})
        output=records.read_json(self.root/'report/execution-results.json')
        self.assertIsNone(output['assessment'])

    def test_html_preserves_original_titles_and_escapes_observed_markup(self):
        hostile='<img src="invalid" onerror="alert(1)">'
        self.append(self.event(actual=hostile));self.report()
        body=(self.root/'report/execution-report.html').read_text(encoding='utf-8')
        self.assertIn('TC-001 示例1',body)
        self.assertIn('TC-002 示例2',body)
        self.assertNotIn(hostile,body)
        self.assertIn('&lt;img',body)
        self.assertEqual(CaseStates(body).states,['NOT RUN','NOT RUN'])

    def test_html_contains_all_cases_and_n_a_when_nothing_was_executed(self):
        self.report()
        body=(self.root/'report/execution-report.html').read_text(encoding='utf-8')
        self.assertEqual(CaseStates(body).states,['NOT RUN','NOT RUN'])
        self.assertIn('N/A',body)
        self.assertFalse(self.events.exists())

    def test_html_embeds_only_referenced_local_png_without_external_asset_dependency(self):
        png=base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aL1sAAAAASUVORK5CYII=')
        image=self.root/'synthetic.png';image.write_bytes(png)
        self.append(self.event(evidence=[image.name]));self.report()
        body=(self.root/'report/execution-report.html').read_text(encoding='utf-8')
        self.assertIn('data:image/png;base64,'+base64.b64encode(png).decode(),body)
        self.assertNotIn('<script src=',body)
        self.assertNotIn('<link ',body)

    def test_html_uses_latest_attempt_and_keeps_prior_failure_observations(self):
        self.append([self.event(status='FAIL',actual='synthetic original failure'),
                     self.event(step=2),self.event(attempt=2,actual='synthetic retest passed')])
        self.report()
        body=(self.root/'report/execution-report.html').read_text(encoding='utf-8')
        self.assertEqual(CaseStates(body).states,['NOT RUN','NOT RUN'])
        self.assertIn('synthetic original failure',body)
        self.assertIn('synthetic retest passed',body)


    def test_lifecycle_ledger_cannot_overwrite_manifest_source_assessment_or_events(self):
        protected = [self.manifest_path, Path(self.manifest['source']['path']),
                     self.assessment_path, self.events]
        for path in protected:
            with self.subTest(path=str(path)):
                with self.assertRaisesRegex(ValueError, "must be distinct"):
                    records.ensure_distinct_lifecycle_paths(
                        path, self.manifest, self.manifest_path,
                        self.assessment_path, self.events)
        # The ledger's own lock file must not alias another protected input.
        colliding_lock = Path(str(self.events) + ".lock")
        with self.assertRaisesRegex(ValueError, "lock paths"):
            records.ensure_distinct_lifecycle_paths(colliding_lock, self.manifest,
                                                    self.manifest_path, self.assessment_path,
                                                    self.events)




if __name__=='__main__':
    unittest.main(verbosity=2)
