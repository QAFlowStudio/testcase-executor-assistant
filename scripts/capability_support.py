"""Optional preparation primitive; projects may reuse an equivalent existing implementation."""
from record_contracts import require


def validate_capability(value):
    require(isinstance(value, dict) and value.get('schema_version') == 1, 'Capability schema must be 1')
    for key in ('id', 'purpose', 'entrypoint', 'source_ref', 'verified_version', 'verification_ref', 'retention_policy'):
        require(isinstance(value.get(key), str) and value[key].strip(), f'Capability needs {key}')
    for key in ('required_roles', 'dependencies', 'inputs', 'outputs'):
        require(isinstance(value.get(key), list), f'Capability {key} must be an array')
    require(value.get('verification_status') in ('source_only', 'sandbox_verified', 'target_verified'),
            'Capability needs an explicit verification status')
    return value


def ensure_object(*, capability, alias, case_ids, find, create, verify, context, persist, allow_create=False):
    """Query once, create at most once, verify, persist ledger. Never emits a test PASS or cleans data."""
    validate_capability(capability)
    require(capability['verification_status'] != 'source_only', 'Source-only capability needs sandbox/target verification first')
    require(alias and case_ids, 'Preparation needs a scoped alias and affected cases')
    previous = next((d for d in context.get('data', []) if d['alias'] == alias), None)
    record, created = None, False
    try:
        record = find(previous.get('id') if previous else None)
        if record is None:
            require(not previous, 'Known scenario object disappeared; investigate instead of silently remapping')
            require(allow_create, 'Missing data: creation is not enabled for this authorized scope')
            record = create()  # A timeout propagates; no blind retry.
            created = True
        require(isinstance(record, dict) and record.get('id'), 'Preparation must return an actual object ID')
        require(not previous or str(previous['id']) == str(record['id']), 'Scenario alias cannot silently change object')
        require(verify(record) is True, 'Prepared object state/relationships do not satisfy the scenario')
        ledger = {'alias': alias, 'id': str(record['id']), 'name': record.get('name', ''),
                  'case_ids': sorted(set(case_ids) | set((previous or {}).get('case_ids', []))),
                  'created_by_run': created or bool((previous or {}).get('created_by_run')),
                  'creation_entry': capability['entrypoint'], 'final_state': record.get('state', 'verified'), 'retained': True}
        context['data'] = [d for d in context.get('data', []) if d['alias'] != alias] + [ledger]
        persist(context)
        return record
    except Exception:
        if created and isinstance(record, dict) and record.get('id') and not previous:
            context.setdefault('data', []).append({'alias': alias, 'id': str(record['id']), 'case_ids': case_ids,
                'created_by_run': True, 'creation_entry': capability['entrypoint'],
                'final_state': 'created but verification incomplete; inspect before reuse', 'retained': True})
        context.setdefault('limitations', []).append('Preparation incomplete: ' + capability['id'] + '; affected: ' + ', '.join(case_ids))
        persist(context)
        raise
