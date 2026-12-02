"""Versioned observation contracts and review metadata; business meaning stays with the Agent."""
import hashlib
import json
import mimetypes
import re
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def canonical_digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                    separators=(',', ':')).encode('utf-8')).hexdigest()


def plan_digest(plan):
    return canonical_digest({k: v for k, v in plan.items() if k not in ('plan_digest', 'history')})


def private_evidence(path):
    parts = {p.lower() for p in path.parts}
    name = path.name.lower().replace('_', '-').replace('.', '-')
    return (path.name.lower().startswith('.env') or path.suffix.lower() in ('.pem', '.key')
            or bool(parts & {'.auth', 'auth', 'credentials', '.git'}) or any(
        name.startswith(prefix) for prefix in ('storage-state', 'storagestate', 'cookies', '.env', 'credentials'))
            )


def evidence_metadata(paths):
    result = []
    for filename in paths:
        path = Path(filename).resolve()
        require(not private_evidence(path), 'Authentication/private files cannot be observation evidence')
        require(path.is_file() and path.stat().st_size > 0, 'Evidence missing/empty; capture before recording')
        raw = path.read_bytes()
        result.append({'path': str(path), 'sha256': hashlib.sha256(raw).hexdigest(), 'size': len(raw),
                       'media_type': mimetypes.guess_type(path.name)[0] or 'application/octet-stream'})
    return result


def verify_evidence(event, paths, strict=False):
    metadata = event.get('evidence_metadata')
    require(not strict or metadata is not None, 'New observation needs evidence integrity metadata; use append')
    if metadata is None:
        return 'legacy_unbound'
    require(isinstance(metadata, list) and len(metadata) == len(paths), 'Evidence metadata count mismatch')
    for recorded, filename in zip(metadata, paths):
        path = Path(filename)
        require(isinstance(recorded, dict) and Path(recorded.get('path', '')).resolve() == path,
                'Evidence metadata path mismatch')
        raw = path.read_bytes()
        require(len(raw) == recorded.get('size') and hashlib.sha256(raw).hexdigest() == recorded.get('sha256'),
                'Evidence integrity mismatch; keep original observation and investigate overwritten evidence')
    return 'verified'


def normalize_checks(item, case):
    """Default is one complete original expectation; an Agent may explicitly map multiple checks."""
    checks = item.get('checks')
    if checks is None:
        layers = ['web_ui', 'api'] if item['route'] == 'hybrid' else [item['route']]
        checks = [{'id': 'expected', 'step': number, 'expected_ref': case['steps'][number - 1]['expected'],
                   'layers': layers} for number in item['steps']]
    require(isinstance(checks, list), 'Assessment checks must be an array')
    normalized, keys = [], set()
    for check in checks:
        require(isinstance(check, dict), 'Invalid planned check')
        number, cid = check.get('step'), check.get('id')
        require(type(number) is int and number in item['steps'] and isinstance(cid, str) and cid.strip(),
                'Planned check needs id and selected step')
        require((number, cid) not in keys, 'Duplicate planned check')
        keys.add((number, cid))
        reference = check.get('expected_ref')
        expected = case['steps'][number - 1]['expected']
        require(isinstance(reference, str) and (reference.strip() or not expected) and reference in expected,
                'Check expected_ref must quote the original expectation; do not invent assertions')
        layers = check.get('layers')
        allowed = {'web_ui', 'api'} if item['route'] == 'hybrid' else {item['route']}
        require(isinstance(layers, list) and layers and len(set(layers)) == len(layers)
                and set(layers) <= allowed, 'Check layers differ from the selected route')
        normalized.append({'id': cid, 'step': number, 'expected_ref': reference, 'layers': layers})
    require({c['step'] for c in normalized} == set(item['steps']), 'Every execute step needs planned checks')
    for number in item['steps']:
        if item['route'] == 'hybrid':
            require({layer for c in normalized if c['step'] == number for layer in c['layers']} == {'web_ui', 'api'},
                    'Hybrid plan needs both UI and API checks')
    return normalized


def resolve_reference(filename, journal):
    value = Path(filename)
    return str(value.resolve() if value.is_absolute() else (journal.parent / value).resolve())


def validate_checks(event, planned, journal, evidence, strict):
    checks = event.get('checks')
    if event['status'] not in ('PASS', 'FAIL'):
        return
    require(not strict or isinstance(checks, list) and checks, 'PASS/FAIL needs checks tied to original expectations')
    if checks is None:
        return
    expected = {c['id']: c for c in planned.get('checks', []) if c['step'] == event['step']}
    require(expected, 'Observation checks need a versioned plan with expected checks')
    seen = set()
    for check in checks:
        require(isinstance(check, dict) and check.get('id') in expected and check['id'] not in seen,
                'Unknown or duplicate observation check')
        seen.add(check['id'])
        require(check.get('status') in ('PASS', 'FAIL', 'BLOCK', 'NOT RUN') and isinstance(check.get('actual'), str)
                and check['actual'].strip(), 'Check needs status and actual observation')
        observations = check.get('observations', [])
        require(isinstance(observations, list), 'Check observations must be an array')
        layers = set()
        for observation in observations:
            require(isinstance(observation, dict) and observation.get('layer') in expected[check['id']]['layers']
                    and isinstance(observation.get('actual'), str) and observation['actual'].strip(),
                    'Layer observation needs selected layer and actual result')
            links = observation.get('evidence', [])
            require(isinstance(links, list) and links and all(isinstance(p, str) for p in links),
                    'Layer observation needs evidence references')
            links = [resolve_reference(p, journal) for p in links]
            require(set(links) <= set(evidence), 'Check evidence must belong to this event')
            observation['evidence'] = links
            layers.add(observation['layer'])
        if check['status'] == 'PASS':
            require(set(expected[check['id']]['layers']) <= layers,
                    'Judged check is missing a required layer observation')
        elif check['status'] == 'FAIL':
            require(layers, 'Failed check needs at least one actual layer observation')
    require(seen == set(expected), 'Every original planned check must have a result')
    if event['status'] == 'PASS':
        require(all(c['status'] == 'PASS' for c in checks), 'Step PASS requires all necessary checks to PASS')
    else:
        require(any(c['status'] == 'FAIL' for c in checks), 'Step FAIL needs at least one failed check')


def observation_fingerprint(manifest, events, assessment=None):
    return canonical_digest({'run_id': manifest['run_id'], 'events': events,
                             'source': manifest['source'], 'base_url': manifest['base_url'], 'cases': manifest['cases'],
                             'assessment': assessment.get('plan_digest') if assessment else None})


def read_review(value, manifest, events, results, assessment=None):
    require(isinstance(value, dict) and value.get('schema_version') == 1 and value.get('run_id') == manifest['run_id'],
            'Quality review schema/run mismatch')
    require(value.get('observations_digest') == observation_fingerprint(manifest, events, assessment),
            'Quality review is stale; refresh after changing observations')
    require(isinstance(value.get('summary'), str) and value['summary'].strip(), 'Quality review needs a summary')
    steps = {(c['id'], s['number']) for c in results for s in c['steps']}
    output = {k: value[k] for k in ('schema_version', 'run_id', 'observations_digest', 'summary')}
    for field in ('findings', 'remaining_risks', 'evidence_limits', 'manual_checks', 'retest_scope', 'open_items'):
        records = value.get(field, [])
        require(isinstance(records, list), f'Review {field} must be an array')
        output[field] = []
        for item in records:
            require(isinstance(item, dict) and isinstance(item.get('description'), str) and item['description'].strip(),
                    f'Review {field} needs description')
            refs = item.get('refs', [])
            require(isinstance(refs, list) and refs, 'Review entry needs source case/step references')
            for ref in refs:
                require(isinstance(ref, dict) and set(ref) == {'case_id', 'step'} and (ref.get('case_id'), ref.get('step')) in steps,
                        'Unknown review case/step reference')
            normalized = {'description': item['description'], 'refs': refs}
            if field == 'open_items':
                require(item.get('category') in ('dependency', 'environment', 'data', 'authentication', 'requirement',
                                                 'tooling', 'scope', 'authorization', 'stopped', 'referral'),
                        'Open item needs a concrete reason category')
                for key in ('owner', 'next_action'):
                    require(isinstance(item.get(key), str) and item[key].strip(), f'Open item needs {key}')
                    normalized[key] = item[key]
                normalized['category'] = item['category']
                if 'blocked_by' in item:
                    dependency = item['blocked_by']
                    require(isinstance(dependency, dict) and set(dependency) == {'case_id', 'step'}
                            and (dependency.get('case_id'), dependency.get('step')) in steps,
                            'Unknown dependency step')
                    normalized['blocked_by'] = dependency
                if item['category'] == 'dependency':
                    require('blocked_by' in normalized, 'Dependency reason needs the specific prior step')
            output[field].append(normalized)
    return output


def closure(results, review, final=False, stopped=False):
    gaps = {(c['id'], s['number']) for c in results for s in c['steps']
            if s['status'] in ('BLOCK', 'NOT RUN') or s.get('unobserved_required_layers') or s.get('unjudged_checks')}
    explained = {(ref['case_id'], ref['step']) for item in (review or {}).get('open_items', []) for ref in item['refs']
                 if item['description'].strip().lower() not in ('未执行', '未测', 'not run', 'blocked')}
    unresolved = [{'case_id': cid, 'step': number} for cid, number in sorted(gaps - explained)]
    if stopped:
        state = 'stopped'
    elif not final:
        state = 'running'
    elif unresolved or review is None:
        state = 'incomplete'
    else:
        state = 'finished_with_gaps' if gaps else 'finished'
    return {'state': state, 'final_requested': final, 'open_steps': len(gaps), 'unexplained_steps': unresolved,
            'quality_review_present': review is not None, 'fully_judged': not gaps}
