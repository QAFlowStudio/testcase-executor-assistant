"""Local synthetic execution scenarios. These check workflow mechanics, not autonomous Agent judgment."""
import copy
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen

from capability_support import ensure_object


CAPABILITY = {'schema_version': 1, 'id': 'synthetic-group', 'purpose': 'Synthetic prerequisite object',
              'entrypoint': 'synthetic local server', 'source_ref': 'synthetic contract', 'verified_version': 'fixture-v1',
              'verification_ref': 'test_behavior_scenarios.py', 'retention_policy': 'retain', 'required_roles': ['synthetic'],
              'dependencies': [], 'inputs': ['alias'], 'outputs': ['id'], 'verification_status': 'sandbox_verified'}


class Sandbox(BaseHTTPRequestHandler):
    records = {}
    creates = 0

    def do_GET(self):
        if self.path == '/contract':
            value = {'create': 'POST /groups', 'query': 'GET /groups', 'expected_state': 'ready'}
        else:
            value = {'groups': list(type(self).records.values())}
        self.send_response(200);self.send_header('Content-Type', 'application/json');self.end_headers()
        self.wfile.write(json.dumps(value).encode())

    def do_POST(self):
        value = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        type(self).creates += 1
        record = {'id': 'synthetic-' + str(type(self).creates), 'name': value['name'], 'alias': value['alias'], 'state': 'ready'}
        type(self).records[record['id']] = record
        self.send_response(201);self.send_header('Content-Type', 'application/json');self.end_headers()
        self.wfile.write(json.dumps(record).encode())

    def log_message(self, *args):
        pass


class BehaviorScenarios(unittest.TestCase):
    def setUp(self):
        Sandbox.records, Sandbox.creates = {}, 0
        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Sandbox)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True);self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)
        self.context = {'data': [], 'limitations': []}
        self.snapshots = []

    def tearDown(self):
        self.server.shutdown();self.server.server_close();self.thread.join()

    def get(self, path):
        with urlopen(self.base + path, timeout=3) as response:
            return json.load(response)

    def find(self, *, alias, known_id):
        return next((r for r in self.get('/groups')['groups']
                     if r.get('alias') == alias and (not known_id or r['id'] == known_id)), None)

    def create(self):
        with urlopen(Request(self.base + '/groups', data=json.dumps({'name': 'synthetic scenario', 'alias': 'scenario/group'}).encode(),
                             headers={'Content-Type': 'application/json'}, method='POST'), timeout=3) as response:
            return json.load(response)

    def reconcile(self, *, alias, intent_id, case_ids):
        matches = [r for r in self.get('/groups')['groups'] if r.get('alias') == alias]
        if len(matches) > 1:
            raise ValueError('Ambiguous reconciliation result for alias')
        return matches[0] if matches else None

    def ensure(self, **kw):
        args = dict(capability=CAPABILITY, alias='scenario/group', case_ids=['TC-SYNTHETIC'], find=self.find,
                    create=self.create, verify=lambda obj: obj['state'] == 'ready', context=self.context,
                    persist=lambda obj: self.snapshots.append(copy.deepcopy(obj)), allow_create=True, reconcile=self.reconcile)
        args.update(kw)
        return ensure_object(**args)

    def test_initial_lookup_does_not_reuse_another_scenarios_object(self):
        unrelated = {'id': 'unrelated-1', 'name': 'unrelated', 'alias': 'scenario/unrelated', 'state': 'ready'}
        Sandbox.records[unrelated['id']] = unrelated
        record = self.ensure()
        self.assertNotEqual(record['id'], 'unrelated-1')
        self.assertEqual(record['alias'], 'scenario/group')
        self.assertEqual(Sandbox.creates, 1)

    def test_dependency_discovery_then_authorized_data_creation_and_query(self):
        self.assertEqual(self.get('/contract')['create'], 'POST /groups')
        record = self.ensure()
        self.assertEqual(self.get('/groups')['groups'][0]['id'], record['id'])
        self.assertTrue(self.context['data'][0]['created_by_run'])

    def test_next_requirement_reuses_one_verified_object_without_duplicate_creation(self):
        first = self.ensure()
        second = self.ensure(case_ids=['TC-NEXT-SYNTHETIC'])
        self.assertEqual(first['id'], second['id']);self.assertEqual(Sandbox.creates, 1)
        self.assertEqual(self.context['data'][0]['case_ids'], ['TC-NEXT-SYNTHETIC', 'TC-SYNTHETIC'])

    def test_excluded_creation_dependency_blocks_locally_without_writes(self):
        with self.assertRaisesRegex(ValueError, 'not enabled'):
            self.ensure(allow_create=False)
        self.assertEqual(Sandbox.creates, 0)
        self.assertTrue(self.context['limitations'])

    def test_unknown_write_outcome_is_not_retried_and_query_recovers(self):
        def uncertain():
            self.create()
            raise TimeoutError('SYNTHETIC lost response after server persisted')
        with self.assertRaises(TimeoutError):
            self.ensure(create=uncertain)
        self.ensure()
        self.assertEqual(Sandbox.creates, 1)

    def test_pending_reconciliation_requires_exact_lookup(self):
        self.ensure()
        pending = {'alias': 'scenario/other', 'case_ids': ['TC-OTHER'], 'intent_id': 'intent-other',
                   'preparation_status': 'creation_pending', 'created_by_run': True}
        self.context['data'].append(pending)
        with self.assertRaisesRegex(ValueError, 'exact alias/intent reconciliation'):
            ensure_object(capability=CAPABILITY, alias='scenario/other', case_ids=['TC-OTHER'],
                          find=self.find, create=self.create, verify=lambda obj: True,
                          context=self.context, persist=lambda obj: None, allow_create=True)
        self.assertEqual(Sandbox.creates, 1)

    def test_recovered_object_id_is_retained_when_verification_fails(self):
        record = {'id': 'synthetic-existing', 'name': 'recovered', 'alias': 'scenario/group', 'state': 'wrong'}
        Sandbox.records[record['id']] = record
        self.context['data'].append({'alias': 'scenario/group', 'case_ids': ['TC-SYNTHETIC'],
                                     'intent_id': 'intent-recovered', 'preparation_status': 'creation_pending',
                                     'created_by_run': True})
        with self.assertRaisesRegex(ValueError, 'do not satisfy'):
            self.ensure(verify=lambda _: False)
        ledger = self.context['data'][0]
        self.assertEqual(ledger['id'], 'synthetic-existing')
        self.assertEqual(ledger['preparation_status'], 'verification_pending')

    def test_pending_reconciliation_does_not_pick_another_alias_object(self):
        # Existing unrelated object must never be mistaken for the pending scenario.
        unrelated = {'id': 'unrelated-1', 'name': 'unrelated', 'alias': 'scenario/unrelated', 'state': 'ready'}
        target = {'id': 'target-1', 'name': 'target', 'alias': 'scenario/group', 'state': 'ready'}
        Sandbox.records[unrelated['id']] = unrelated
        Sandbox.records[target['id']] = target
        self.context['data'].append({'alias': 'scenario/group', 'case_ids': ['TC-SYNTHETIC'],
                                     'intent_id': 'intent-target', 'preparation_status': 'creation_pending',
                                     'created_by_run': True})
        recovered = self.ensure()
        self.assertEqual(recovered['alias'], 'scenario/group')
        self.assertNotEqual(recovered['id'], 'unrelated-1')
        self.assertEqual(Sandbox.creates, 0)

    def test_creation_intent_is_persisted_before_business_write(self):
        def inspect_create():
            self.assertEqual(self.context['data'][0]['preparation_status'], 'creation_pending')
            self.assertTrue(self.context['data'][0]['intent_id'])
            self.assertTrue(self.snapshots)
            self.assertEqual(self.snapshots[-1]['data'][0]['preparation_status'], 'creation_pending')
            return self.create()
        self.ensure(create=inspect_create)
        self.assertEqual(self.context['data'][0]['preparation_status'], 'verified')

    def test_timeout_before_server_commit_blocks_blind_second_create(self):
        calls = []
        def uncertain_without_commit():
            calls.append('create')
            raise TimeoutError('SYNTHETIC request timed out before server commit')
        with self.assertRaises(TimeoutError):
            self.ensure(create=uncertain_without_commit)
        self.assertEqual(self.context['data'][0]['preparation_status'], 'creation_pending')
        with self.assertRaisesRegex(ValueError, 'outcome remains unknown'):
            self.ensure()
        self.assertEqual(calls, ['create'])
        self.assertEqual(Sandbox.creates, 0)

    def test_timeout_after_server_commit_reconciles_pending_intent(self):
        def uncertain_after_commit():
            record = self.create()
            raise TimeoutError('SYNTHETIC response lost after server commit')
        with self.assertRaises(TimeoutError):
            self.ensure(create=uncertain_after_commit)
        self.assertEqual(self.context['data'][0]['preparation_status'], 'creation_pending')
        recovered = self.ensure()
        self.assertEqual(recovered['id'], self.get('/groups')['groups'][0]['id'])
        self.assertEqual(self.context['data'][0]['preparation_status'], 'verified')
        self.assertEqual(Sandbox.creates, 1)

    def test_wrong_state_is_not_treated_as_reusable_data(self):
        record = self.ensure();Sandbox.records[record['id']]['state'] = 'wrong'
        with self.assertRaisesRegex(ValueError, 'do not satisfy'):
            self.ensure()
        self.assertEqual(Sandbox.creates, 1)

    def test_returned_object_is_recorded_if_post_create_verification_fails(self):
        with self.assertRaises(ValueError):
            self.ensure(verify=lambda _: False)
        self.assertEqual(len(self.context['data']), 1)
        self.assertTrue(self.context['data'][0]['retained'])

    def test_source_only_capability_does_not_claim_verified_execution(self):
        with self.assertRaisesRegex(ValueError, 'verification first'):
            self.ensure(capability={**CAPABILITY, 'verification_status': 'source_only'})
        self.assertEqual(Sandbox.creates, 0)


if __name__ == '__main__':
    unittest.main()
