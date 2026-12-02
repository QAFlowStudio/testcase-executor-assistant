"""Synthetic protocol regression tests. No business service or real credentials are used."""
import argparse
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import execution_records as r
from privacy_export import sanitize


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()
        self.source = self.root / 'cases.json'
        r.write_json(self.source, {'cases': [{'id': 'TC-SYN-1', 'title': '合成原始标题', 'priority': 'P1', 'module': '合成模块',
                    'steps': [{'action': '合成操作A', 'expected': 'UI显示A，API状态B'},
                              {'action': '合成操作B', 'expected': '状态C'}]}]})
        self.manifest_path = self.root / 'manifest.json'
        r.prepare(argparse.Namespace(source=str(self.source), out=str(self.manifest_path), base_url='https://test.example.com',
                  run_id='synthetic-run', original_source=None, case_id=None, sheet=None, header_row=1, role=None, build=None))
        self.manifest = r.read_json(self.manifest_path)
        self.plan_path = self.root / 'assessment.json'
        self.draft = {'schema_version': 2, 'run_id': 'synthetic-run', 'items': [
            {'case_id': 'TC-SYN-1', 'steps': [1], 'decision': 'execute', 'route': 'hybrid', 'reason': '合成理由', 'basis': '合成来源'},
            {'case_id': 'TC-SYN-1', 'steps': [2], 'decision': 'blocked', 'route': 'api', 'reason': '合成必要条件缺失',
             'basis': '合成来源', 'recommended_owner': '环境维护人', 'next_action': '补齐合成条件'}]}
        self.seal(self.draft, self.plan_path)
        self.evidence = self.root / 'safe.txt'
        self.evidence.write_text('SYNTHETIC assertion evidence only.', encoding='utf-8')
        self.events = self.root / 'events.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def seal(self, draft, output, previous=None):
        path = self.root / 'draft.json'
        r.write_json(path, draft)
        return r.assess(argparse.Namespace(manifest=str(self.manifest_path), input=str(path), out=str(output),
                        previous=str(previous) if previous else None, events=str(self.events) if hasattr(self, 'events') and self.events.exists() else None))

    def event(self, step=1, status='PASS', method='hybrid', evidence=None):
        links = [str(evidence or self.evidence)]
        layers = ['web_ui', 'api'] if method == 'hybrid' else [method]
        return {'run_id': 'synthetic-run', 'case_id': 'TC-SYN-1', 'step': step, 'attempt': 1, 'status': status,
                'method': method, 'actual': 'SYNTHETIC actual observation', 'observed_at': '2026-12-02T18:00:00+08:00',
                'ui_observed': 'web_ui' in layers, 'api_observed': 'api' in layers, 'evidence': links,
                'checks': [{'id': 'expected', 'status': status, 'actual': 'SYNTHETIC check',
                            'observations': [{'layer': layer, 'actual': 'SYNTHETIC layer actual', 'evidence': links} for layer in layers]}]}

    def append(self, event, assessment=None):
        batch = self.root / 'batch.json'
        r.write_json(batch, event)
        return r.append_events(argparse.Namespace(manifest=str(self.manifest_path), assessment=str(assessment or self.plan_path),
                               events=str(self.events), input=str(batch)))

    def args(self, **kw):
        value = dict(manifest=str(self.manifest_path), assessment=str(self.plan_path), events=str(self.events) if self.events.exists() else None,
                     context=None, out_dir=str(self.root/'report'), workbook_mode='plan', bundle=True, review=None, final=False, stopped=False)
        value.update(kw)
        return argparse.Namespace(**value)

    def review(self, open_items=None):
        result = r.validate(self.args())
        value = {'schema_version': 1, 'run_id': 'synthetic-run', 'observations_digest': result['observations_digest'],
                 'summary': '合成评审：已核对组合观察，仍需补齐环境依赖。', 'open_items': open_items or []}
        path = self.root / 'review.json'
        r.write_json(path, value)
        return path

    def test_append_binds_plan_and_evidence_digest(self):
        self.append(self.event())
        event = json.loads(self.events.read_text(encoding='utf-8'))
        self.assertEqual(event['plan_digest'], r.read_json(self.plan_path)['plan_digest'])
        self.assertEqual(event['evidence_metadata'][0]['sha256'], r.digest(self.evidence))

    def test_evidence_overwrite_is_detected_before_validate_report_or_append(self):
        self.append(self.event())
        self.evidence.write_text('SYNTHETIC changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'integrity mismatch'):
            r.validate(self.args())
        with self.assertRaises(ValueError):
            r.report(self.args())
        self.assertFalse((self.root/'report').exists())

    def test_flags_alone_cannot_judge_a_hybrid_step(self):
        event = self.event();event.pop('checks')
        with self.assertRaisesRegex(ValueError, 'needs checks'):
            self.append(event)

    def test_hybrid_check_without_api_evidence_cannot_pass(self):
        event = self.event();event['checks'][0]['observations'].pop()
        with self.assertRaisesRegex(ValueError, 'missing a required layer'):
            self.append(event)

    def test_hybrid_ui_failure_is_preserved_without_inventing_api_observation(self):
        event = self.event(status='FAIL');event['api_observed'] = False
        event['checks'][0]['observations'].pop()
        self.append(event)
        result = r.report(self.args())
        data = r.read_json(Path(result['output'])/'execution-results.json')
        self.assertEqual(data['cases'][0]['steps'][0]['unobserved_required_layers'], ['api'])
        self.assertEqual(data['cases'][0]['steps'][0]['status'], 'FAIL')

    def test_shared_comprehensive_evidence_can_support_both_layers(self):
        self.append(self.event())
        self.assertTrue(r.validate(self.args())['valid'])

    def test_check_result_cannot_reference_unrelated_evidence(self):
        event = self.event();event['checks'][0]['observations'][0]['evidence'] = ['unrelated.txt']
        with self.assertRaisesRegex(ValueError, 'belong to this event'):
            self.append(event)

    def test_partial_expected_checks_cannot_make_step_pass(self):
        plan = r.read_json(self.plan_path)
        plan['items'][0]['checks'] = [{'id': 'ui', 'step': 1, 'expected_ref': 'UI显示A', 'layers': ['web_ui']},
                                    {'id': 'api', 'step': 1, 'expected_ref': 'API状态B', 'layers': ['api']}]
        self.plan_path = self.root / 'split-assessment.json'
        self.seal({**plan, 'revision': 1, 'history': [], 'parent_digest': None}, self.plan_path)
        event = self.event();event['checks'] = [{'id': 'ui', 'status': 'PASS', 'actual': '合成A成立',
                                              'observations': [event['checks'][0]['observations'][0]]}]
        with self.assertRaisesRegex(ValueError, 'Every original planned check'):
            self.append(event)

    def test_partial_checks_remain_a_closure_gap_after_one_check_fails(self):
        draft = copy.deepcopy(self.draft)
        draft['items'][0]['checks'] = [{'id': 'ui', 'step': 1, 'expected_ref': 'UI显示A', 'layers': ['web_ui']},
                                     {'id': 'api', 'step': 1, 'expected_ref': 'API状态B', 'layers': ['api']}]
        self.plan_path = self.root/'split-plan.json';self.seal(draft, self.plan_path)
        event = self.event(status='FAIL');event['api_observed'] = False
        event['checks'] = [{'id': 'ui', 'status': 'FAIL', 'actual': '合成页面失败',
                            'observations': [event['checks'][0]['observations'][0]]},
                           {'id': 'api', 'status': 'NOT RUN', 'actual': '前一步失败后依赖检查停止', 'observations': []}]
        self.append(event)
        result = r.report(self.args(final=True))
        data = r.read_json(Path(result['output'])/'execution-results.json')
        self.assertEqual(data['cases'][0]['steps'][0]['unjudged_checks'], ['api'])
        self.assertEqual(result['closure']['state'], 'incomplete')

    def test_plan_cannot_invent_original_expected_text(self):
        draft = copy.deepcopy(self.draft)
        draft['items'][0]['checks'] = [{'id': 'invented', 'step': 1, 'expected_ref': '不存在的预期', 'layers': ['web_ui', 'api']}]
        with self.assertRaisesRegex(ValueError, 'quote the original'):
            self.seal(draft, self.root/'bad.json')

    def test_auth_state_not_accepted_as_evidence(self):
        auth = self.root/'auth';auth.mkdir()
        state = auth/'storage-state.json';state.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'private files'):
            self.append(self.event(evidence=state))

    def test_export_removes_nested_secrets_personal_paths_and_raw_auth_content(self):
        sentinel = 'SYNTHETIC-PRIVATE-VALUE'
        self.evidence.write_text(json.dumps({'password': sentinel, 'payload': {'Authorization': sentinel}, 'count': 1}), encoding='utf-8')
        self.append(self.event())
        context = self.root/'context.json'
        r.write_json(context, {'run_id': 'synthetic-run', 'data': [{'alias': '合成对象', 'case_ids': ['TC-SYN-1'],
                                                               'id': 'synthetic-id', 'password': sentinel}],
                              'limitations': ['token=' + sentinel]})
        result = r.report(self.args(context=str(context)))
        with zipfile.ZipFile(result['bundle']) as bundle:
            text = '\n'.join(bundle.read(name).decode('utf-8') for name in bundle.namelist())
            self.assertNotIn(sentinel, text)
            self.assertNotIn(str(self.root), text)
            self.assertNotIn(self.root.as_uri(), text)
            self.assertIn('synthetic-id', text)

    def test_innocently_named_browser_state_is_excluded_from_export(self):
        self.evidence.write_text(json.dumps({'cookies': [], 'origins': []}), encoding='utf-8')
        self.append(self.event())
        result = r.report(self.args())
        self.assertTrue(r.read_json(Path(result['output'])/'export-check.json')['excluded_evidence'])
        with zipfile.ZipFile(result['bundle']) as bundle:
            self.assertFalse(any(name.startswith('evidence/') for name in bundle.namelist()))

    def test_source_path_export_is_relative_alias(self):
        result = r.report(self.args())
        data = r.read_json(Path(result['output'])/'execution-results.json')
        self.assertFalse(Path(data['source']['path']).is_absolute())

    def test_privacy_path_scrubbing_preserves_http_targets(self):
        value = 'http://127.0.0.1:8123/state https://test.example.com/api'
        self.assertEqual(sanitize(value), value)

    def test_dot_env_cannot_be_used_as_evidence(self):
        path = self.root/'.env';path.write_text('SYNTHETIC=fixture', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'private files'):
            self.append(self.event(evidence=path))

    def test_no_events_is_visibly_a_stage_report(self):
        result = r.report(self.args())
        self.assertEqual(result['closure']['state'], 'running')
        self.assertEqual(len(result['closure']['unexplained_steps']), 2)

    def test_first_failure_has_case_conclusion_but_partial_step_judgment(self):
        self.append(self.event(status='FAIL'))
        value = r.validate(self.args())
        self.assertEqual(value['case_conclusion_rate'], '100.0%')
        self.assertEqual(value['step_judgment_rate'], '50.0%')

    def test_final_without_quality_or_open_reason_remains_incomplete(self):
        self.append(self.event())
        self.assertEqual(r.report(self.args(final=True))['closure']['state'], 'incomplete')

    def test_quality_review_produces_finished_with_gaps_in_all_formats(self):
        self.append(self.event())
        review = self.review([{'description': '合成环境尚未具备第二步前提', 'refs': [{'case_id': 'TC-SYN-1', 'step': 2}],
                               'category': 'environment', 'owner': '环境维护人', 'next_action': '补齐后复测第二步'}])
        result = r.report(self.args(review=str(review), final=True))
        self.assertEqual(result['closure']['state'], 'finished_with_gaps')
        for name in ('execution-report.html', 'execution-report.md', 'execution-results.json'):
            self.assertIn('合成评审', (Path(result['output'])/name).read_text(encoding='utf-8'))

    def test_stale_review_rejected_after_new_observation(self):
        review = self.review()
        self.append(self.event())
        with self.assertRaisesRegex(ValueError, 'stale'):
            r.validate(self.args(review=str(review)))

    def test_quality_references_cannot_point_to_unknown_steps(self):
        review = self.review([{'description': '合成原因', 'refs': [{'case_id': 'UNKNOWN', 'step': 99}],
                              'category': 'scope', 'owner': 'QA', 'next_action': '核对'}])
        with self.assertRaisesRegex(ValueError, 'Unknown review'):
            r.validate(self.args(review=str(review)))

    def test_sealed_plan_reason_cannot_be_edited(self):
        plan = r.read_json(self.plan_path);plan['items'][0]['reason'] = 'edited'
        r.write_json(self.plan_path, plan)
        with self.assertRaisesRegex(ValueError, 'digest mismatch'):
            r.validate(self.args())

    def test_revision_unblocks_unexecuted_step_and_preserves_old_event_binding(self):
        self.append(self.event())
        first = json.loads(self.events.read_text(encoding='utf-8'))['plan_digest']
        draft = copy.deepcopy(self.draft);draft['change_reason'] = '合成条件已补齐'
        draft['items'][1].update(decision='execute', reason='合成前提已具备')
        revised = self.root/'assessment-r2.json'
        self.seal(draft, revised, previous=self.plan_path)
        self.append(self.event(step=2, method='api'), assessment=revised)
        value = r.validate(self.args(assessment=str(revised)))
        self.assertEqual(value['cases']['PASS'], 1)
        events = [json.loads(line) for line in self.events.read_text(encoding='utf-8').splitlines()]
        self.assertEqual(events[0]['plan_digest'], first)
        self.assertNotEqual(events[1]['plan_digest'], first)

    def test_revision_cannot_reinterpret_already_judged_step(self):
        self.append(self.event())
        draft = copy.deepcopy(self.draft);draft['change_reason'] = '合成非法改写'
        draft['items'][0]['reason'] = '事后改写依据'
        with self.assertRaisesRegex(ValueError, 'cannot be reinterpreted'):
            self.seal(draft, self.root/'r2.json', previous=self.plan_path)


if __name__ == '__main__':
    unittest.main()
