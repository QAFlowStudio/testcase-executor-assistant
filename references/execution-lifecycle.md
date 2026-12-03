# Execution lifecycle state ledger

This ledger records what the Agent is doing. It is deliberately separate from the business verdicts in `events.jsonl` (`PASS / FAIL / BLOCK / NOT RUN`). A lifecycle state never proves that a product behavior passed or failed.

## State model

| State | Meaning | Next allowed states |
| --- | --- | --- |
| `PENDING` | This attempt is registered; no business action has started, including blocked/referred work | `RUNNING` for execute-approved work; `BLOCKED`, `NOT RUN`; `OBSERVATION_RECORDED` only with a validated BLOCK/NOT RUN event |
| `RUNNING` | The Agent is performing the planned action/observation | `OUTCOME_UNKNOWN`, `OBSERVATION_RECORDED`, `BLOCKED`, `NOT RUN` |
| `OUTCOME_UNKNOWN` | A side effect may have happened, but its result is not known | `RECONCILING` only |
| `RECONCILING` | The Agent is checking authoritative system state and existing evidence | `OBSERVATION_RECORDED`, `OUTCOME_UNKNOWN`, or a justified `RUNNING` |
| `OBSERVATION_RECORDED` | The corresponding observation has been appended to the event journal | Terminal for this attempt |
| `BLOCKED` | Execution cannot proceed because a required condition is unavailable | Terminal for this attempt |
| `NOT RUN` | The attempt was deliberately not executed | Terminal for this attempt |

`OBSERVATION_RECORDED` means a validated event (which may record PASS, FAIL, BLOCK, or NOT RUN) exists for this exact attempt; it does not mean PASS. Read the matching event for the business result. `BLOCKED`/`NOT RUN` lifecycle states are used when execution stops without a corresponding event. The lifecycle ledger must not be used as a substitute for `events.jsonl`.

## Normal workflow

For each case/step/attempt, persist each transition before proceeding:

```powershell
python scripts/execution_records.py transition --ledger work/execution-state.json --manifest work/manifest.json --assessment work/assessment.json --run-id RUN-001 --case-id TC-001 --step 1 --attempt 1 --state PENDING --reason "scheduled by approved plan"
python scripts/execution_records.py transition --ledger work/execution-state.json --manifest work/manifest.json --assessment work/assessment.json --run-id RUN-001 --case-id TC-001 --step 1 --attempt 1 --state RUNNING --reason "starting planned UI observation"
# Execute and capture actual evidence.
# Append the validated observation to events.jsonl.
python scripts/execution_records.py transition --ledger work/execution-state.json --manifest work/manifest.json --run-id RUN-001 --case-id TC-001 --step 1 --attempt 1 --state OBSERVATION_RECORDED --reason "event_recorded: matching event appended and validated" --events work/events.jsonl --assessment work/assessment.json
python scripts/execution_records.py state --ledger work/execution-state.json --manifest work/manifest.json --run-id RUN-001
# After interruption, reconcile and print safe next actions without executing business operations.
python scripts/execution_records.py resume --ledger work/execution-state.json --manifest work/manifest.json --events work/events.jsonl --assessment work/assessment.json
```

Use `BLOCKED` or `NOT RUN` from `PENDING`/ `RUNNING` only with a concrete reason. The CLI requires `--events` when marking an observation recorded and validates the complete journal plus the exact case/step/attempt match. A reason prefix alone is not accepted as proof. Do not mark an observation recorded until its event has been successfully appended.

Register blocked/referred steps as `PENDING` under their assessment, without performing business actions. They may then end as `BLOCKED`/`NOT RUN` without an event, or transition directly to `OBSERVATION_RECORDED` after a matching BLOCK/NOT RUN event is appended. A PASS/FAIL observation requires the attempt to have entered `RUNNING`; a blocked or referred assessment never authorizes that state.

## Unknown outcomes and recovery

When a create/update/submit request times out or the browser disconnects after a possible side effect:

1. Move `RUNNING -> OUTCOME_UNKNOWN` and stop dependent writes.
2. Move `OUTCOME_UNKNOWN -> RECONCILING`.
3. Query authoritative state using the exact scenario/business key and relevant intent/run identifier. Inspect existing evidence and server state.
4. If the side effect is found, verify its actual state and append the observation; then move to `OBSERVATION_RECORDED` with a reason beginning `verified_and_recorded:`.
5. If the outcome remains ambiguous, return to `OUTCOME_UNKNOWN`. Do not replay the request.
6. Mark `OBSERVATION_RECORDED` from `RUNNING` only after the matching event was appended, using a reason beginning `event_recorded:`. Do not close an unresolved `RECONCILING` state as BLOCKED; keep it `OUTCOME_UNKNOWN` until authoritative evidence resolves it.
7. Resume `RUNNING` only when the reconciliation reason begins with `confirmed_not_committed:` (authoritative evidence that no commit occurred) or `idempotent_retry:` (a documented idempotency guarantee that prevents duplicate side effects).

A missing item in a potentially stale list is not proof that the write did not commit.

## Assessment revision binding

When the assessment has a `plan_digest`, the first lifecycle transition of an attempt records that digest. All later transitions in the same attempt must retain it. A changed plan revision cannot be attached midway through an attempt; close the old attempt safely and start a sequential new attempt under the new approved revision. The event journal's plan digest must match the lifecycle attempt when the latter is bound. Legacy attempts without a digest remain readable and are not silently assigned a new revision.

## Attempts and immutability

- Attempt numbers start at 1 and increase sequentially for each case/step.
- A new attempt must start at `PENDING` and is allowed only after the preceding attempt reaches `OBSERVATION_RECORDED`, `BLOCKED`, or `NOT RUN`.
- `OUTCOME_UNKNOWN` and `RECONCILING` are not terminal. They block a new attempt.
- Terminal states cannot be rewritten. Retests create a new attempt; prior lifecycle history and observation events remain intact.
- The ledger uses an exclusive lock and atomic file replacement. A lock left by a crashed process is not automatically removed; verify that no writer is active before manual cleanup.
- The CLI rejects a lifecycle ledger or its `.lock` path if it aliases the manifest, source/original source, assessment, or event journal (including their lock paths). Keep these artifacts in separate files.
- One writer owns a ledger at a time. Multi-agent coordination across separate machines/processes still requires project-level locking or a shared transactional store.

## Lifecycle-aware reports

Pass `--lifecycle work/execution-state.json` to `validate` and `report` when a run uses the lifecycle ledger. Reports then display execution-process state separately from business PASS/FAIL/BLOCK/NOT RUN, and the case attempt includes the latest lifecycle attempt even when no event has been appended yet. An unknown or pending attempt therefore cannot silently leave an older PASS looking current. A final report is rejected while any current step is pending, running, unknown, reconciling, or untracked; resolve or explicitly record every step in the current case attempt first.

## Partial case retests

Reports use the latest case-level attempt and do not inherit earlier PASS results into a newer partial attempt. When one step starts a newer attempt, the resume planner compares every step against the latest case attempt. A prior step with a terminal result is proposed as NOT RUN in the new attempt until explicitly recorded; an older nonterminal step blocks case-level continuation and must be resolved first. This prevents the resume view from claiming a step is complete when the current case report correctly treats it as untested.

## Crash recovery

The lifecycle ledger and observation journal are separate files, so a crash can occur between their writes. On restart, compare the latest lifecycle state with the matching `events.jsonl` event:
- If a valid event already exists but the state is still `RUNNING`, verify its run/case/step/attempt and evidence, then mark `OBSERVATION_RECORDED`.
- If no event exists and state is `RUNNING`, determine whether the operation had a side effect. If uncertain, mark `OUTCOME_UNKNOWN`; do not assume it is safe to repeat.
- If state is `OBSERVATION_RECORDED` but the event is missing or invalid, treat the ledger/event pair as inconsistent and investigate; do not manufacture a verdict.

The `resume` command first reconciles the validated event journal, then emits a per-step next-action plan. It never performs business actions or automatically starts a new attempt. Untracked steps require initialization, unknown outcomes require authoritative reconciliation, pending steps require a current approved assessment, and completed steps point back to the event verdict.

The ledger is an execution aid, not a distributed transaction. The `reconcile` command compares it with the validated event journal: a matching durable event can complete a state transition, including resolving `OUTCOME_UNKNOWN` through `RECONCILING`; a missing event (including an absent journal file) after interrupted `RUNNING` becomes `OUTCOME_UNKNOWN`; a recorded state without an event is rejected. It does not provide cross-host locking or exactly-once business operations.
