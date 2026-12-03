"""Optional preparation primitive; projects may reuse an equivalent existing implementation."""
from datetime import datetime, timezone
from uuid import uuid4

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


def ensure_object(*, capability, alias, case_ids, find, create, verify, context, persist, allow_create=False, reconcile=None):
    """Query, write-ahead record, create at most once, verify, and persist a scoped ledger.

    A create timeout leaves a durable pending intent. A later call must query and
    reconcile that intent; it will not issue another create while the outcome is unknown.
    """
    validate_capability(capability)
    require(capability['verification_status'] != 'source_only',
            'Source-only capability needs sandbox/target verification first')
    require(isinstance(alias, str) and alias.strip() and isinstance(case_ids, (list, tuple)) and case_ids,
            'Preparation needs a scoped alias and affected cases')
    require(all(callable(fn) for fn in (find, create, verify, persist)),
            'Preparation find/create/verify/persist callbacks must be callable')
    require(isinstance(context, dict), 'Preparation context must be an object')
    data = context.setdefault('data', [])
    require(isinstance(data, list), 'Preparation context data must be an array')
    previous = next((d for d in data if isinstance(d, dict) and d.get('alias') == alias), None)
    record, created = None, False
    try:
        # Query first on every invocation. A pending write may have succeeded even if
        # its response was lost; only a real lookup can reconcile that ambiguity.
        if previous and previous.get('preparation_status') == 'creation_pending':
            require(callable(reconcile),
                    'A prior creation is pending; provide an exact alias/intent reconciliation lookup before continuing')
            record = reconcile(alias=alias, intent_id=previous['intent_id'],
                               case_ids=list(previous.get('case_ids', [])))
            require(record is not None,
                    'Creation outcome remains unknown; keep the pending intent and confirm server-side state before any retry')
        else:
            record = find(alias=alias, known_id=previous.get('id') if previous and previous.get('id') else None)
        if record is None:
            require(not previous, 'A prior creation is pending or its known object disappeared; reconcile actual state before another create')
            require(allow_create, 'Missing data: creation is not enabled for this authorized scope')
            intent = {
                'alias': alias,
                'case_ids': sorted(set(case_ids)),
                'created_by_run': True,
                'creation_entry': capability['entrypoint'],
                'preparation_status': 'creation_pending',
                'intent_id': str(uuid4()),
                'intent_created_at': datetime.now(timezone.utc).isoformat(),
                'retained': True,
            }
            # Write-ahead intent must be durable before any business-side write.
            context['data'] = [d for d in data if not (isinstance(d, dict) and d.get('alias') == alias)] + [intent]
            persist(context)
            previous = intent
            record = create()  # A timeout deliberately leaves the pending intent in place.
            created = True
        require(isinstance(record, dict) and record.get('id'), 'Preparation must return an actual object ID')
        require(not previous or not previous.get('id') or str(previous['id']) == str(record['id']),
                'Scenario alias cannot silently change object')
        require(verify(record) is True, 'Prepared object state/relationships do not satisfy the scenario')
        ledger = {
            'alias': alias,
            'id': str(record['id']),
            'name': record.get('name', ''),
            'case_ids': sorted(set(case_ids) | set((previous or {}).get('case_ids', []))),
            'created_by_run': created or bool((previous or {}).get('created_by_run')),
            'creation_entry': capability['entrypoint'],
            'final_state': record.get('state', 'verified'),
            'preparation_status': 'verified',
            'intent_id': (previous or {}).get('intent_id'),
            'retained': True,
        }
        context['data'] = [d for d in context['data'] if d.get('alias') != alias] + [ledger]
        persist(context)
        return record
    except Exception:
        # Keep the write-ahead intent. If the server committed but the response was
        # lost, the next invocation can discover the object; if not, it must not retry.
        if isinstance(record, dict) and record.get('id') and previous:
            previous.update(
                id=str(record['id']),
                name=record.get('name', ''),
                final_state='created but verification incomplete; inspect before reuse',
                preparation_status='verification_pending',
                retained=True,
            )
            context['data'] = [d for d in context.get('data', []) if d.get('alias') != alias] + [previous]
        elif created and isinstance(record, dict) and record.get('id'):
            context.setdefault('data', []).append({
                'alias': alias, 'id': str(record['id']), 'case_ids': sorted(set(case_ids)),
                'created_by_run': True, 'creation_entry': capability['entrypoint'],
                'final_state': 'created but verification incomplete; inspect before reuse',
                'preparation_status': 'verification_pending', 'retained': True,
            })
        context.setdefault('limitations', []).append(
            'Preparation incomplete: ' + capability['id'] + '; affected: ' + ', '.join(case_ids))
        persist(context)
        raise
