"""Local helper regression fixtures. Synthetic events are not browser executions."""
import argparse
import copy
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import execution_records as records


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
        self.events = self.root / 'events.jsonl'
        self.batch = self.root / '本批观察.json'
        self.evidence = self.root / '观察证据.txt'
        self.evidence.write_text('SYNTHETIC helper fixture; no browser execution claimed.', encoding='utf-8')

    def tearDown(self):
        self.temp.cleanup()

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
        return value

    def append(self, events):
        records.write_json(self.batch, events)
        return records.append_events(argparse.Namespace(manifest=str(self.manifest_path),
                                    events=str(self.events), input=str(self.batch)))

    def report(self, **kwargs):
        args = dict(manifest=str(self.manifest_path), events=str(self.events) if self.events.exists() else None,
                    out_dir=str(self.root/'report'), context=None, workbook_mode='copy', bundle=False)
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

    def test_utf8_append_and_readback(self):
        self.append([self.event()])
        self.assertIn('合成观察'.encode('utf-8'), self.events.read_bytes())
        loaded=records.load_events(self.events,self.manifest)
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
        with self.assertRaisesRegex(ValueError,'missing expected'):self.append(self.event())

    def test_partial_retest_does_not_inherit_old_pass(self):
        self.append([self.event(),self.event(step=2,status='FAIL'),self.event(attempt=2)])
        current=records.current_results(self.manifest,records.load_events(self.events,self.manifest))[0]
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
        result=self.report(context=str(self.context()))
        report=Path(result['output'])
        body=(report/'execution-report.md').read_text(encoding='utf-8')
        self.assertIn('保留供人工核对',body);self.assertIn('场景A/样本',body);self.assertIn('另一管理系统',body)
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
        self.append(self.event());result=self.report(bundle=True)
        with zipfile.ZipFile(result['bundle']) as archive:
            self.assertTrue(any(n.startswith('evidence/') for n in archive.namelist()))
            self.assertFalse(any('private' in n for n in archive.namelist()))
            data=json.loads(archive.read('execution-results.json'))
            link=data['cases'][0]['steps'][0]['evidence'][0]
            self.assertIn(link,archive.namelist())
            self.assertIn(link,archive.read('execution-report.md').decode('utf-8'))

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
        with self.assertRaisesRegex(ValueError,'formula/merged'):self.report(workbook_mode='plan')
        self.assertFalse((self.root/'report').exists())


if __name__=='__main__':
    unittest.main(verbosity=2)
