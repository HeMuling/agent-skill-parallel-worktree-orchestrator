# Operator Human Gates

Use this reference when the top-top Codex session is acting as the user-facing operator session for an orchestrator run.

This is the minimal rules-only flow. It does not assume a dedicated dashboard, UI, tmux injection bridge, or app-specific integration.

## Scope

This reference covers two operator responsibilities:

- `manifest_review` before the first real run
- `runtime_human_gate` during execution

It does not turn either one into a parent task or Ralph task.

## Core Rule

Before continuing normal orchestrator discussion, the top-top session must first check whether user input is required.

Priority order:

1. unresolved `manifest_review` before bootstrap
2. `confirmation_required = true`
3. `direction_change_confirmation_required = true`

If any of these are active, ask the user first. Do not continue as if the run can proceed normally.

## 1. Manifest Review

### When to do it

Run one `manifest_review` after editing `.orchestrator/manifest.json` and before the first real worker launch.

`validate_manifest.py` is necessary, but it is not enough. Schema validity does not mean the user has approved behavior-sensitive settings.

### What to review

At minimum:

- `base_branch`
- `model`
- `reasoning_effort`
- `supervisor.max_parallel_tasks`
- `supervisor.allow_manual_review`

Also review these when they are ambiguous, default-derived, or likely to change control behavior:

- `file_classes`
- `merge_policy`
- `repair_policy`
- task `risk_level`
- task `tripwire_sensitive`

### How to ask

Use a concise operator format:

- which parameters need a decision
- why they matter to orchestration behavior
- the recommended value
- what happens if the user does not answer

For `manifest_review`, the default fallback is conservative:

- do not start the orchestrator until the ambiguous behavior-sensitive settings are resolved

### What not to do

- Do not silently keep ambiguous values just because the manifest validates.
- Do not re-ask for values that are already explicit and clearly user-chosen.

### Runtime artifacts

The minimal runtime now materializes a repo-local manifest-review packet:

- `.orchestrator/prompts/operator/manifest_review.md`
- `.orchestrator/reports/operator/manifest_review.json`

Apply the user's approval with:

```bash
python3 .orchestrator/scripts/confirm_manifest_review.py \
  --manifest .orchestrator/manifest.json \
  --state .orchestrator/runtime-state.json
```

`status_snapshot` also exposes this under `operator_gates`, so the top-top session has one stable place to look for pending operator review.

## 2. Runtime Human Gates

### Gate A: Frozen Spec Confirmation

When `confirmation_required = true`, the task is blocked until the user confirms the current frozen spec.

Primary inputs:

- `.orchestrator/status_snapshot.json`
- `.orchestrator/status_snapshot.md`
- `.orchestrator/prompts/<task-id>/confirmation_request.md`
- `.orchestrator/reports/<task-id>/confirmation_request.json`

Apply the user's approval with:

```bash
python3 .orchestrator/scripts/confirm_task_spec.py \
  --manifest .orchestrator/manifest.json \
  --state .orchestrator/runtime-state.json \
  --task-id <task-id>
```

### Gate B: Direction-Change Confirmation

When `direction_change_confirmation_required = true`, the task is blocked until the user approves the queued direction change.

Primary inputs:

- `.orchestrator/status_snapshot.json`
- `.orchestrator/status_snapshot.md`
- `.orchestrator/prompts/<task-id>/direction_change_request.md`
- `.orchestrator/reports/<task-id>/direction_change_request.json`

Apply the user's approval with:

```bash
python3 .orchestrator/scripts/confirm_direction_change.py \
  --manifest .orchestrator/manifest.json \
  --state .orchestrator/runtime-state.json \
  --task-id <task-id>
```

### Current decision model

The current runtime human-gate model is binary:

- frozen-spec gate: approve or hold
- direction-change gate: approve the queued action or hold

Do not present multi-route runtime choices as if the current scripts can safely apply them automatically. That would require additional runtime support.

## Minimal Check Sequence

Each time the user returns to the top-top session to continue the run:

1. Determine whether the run is pre-bootstrap or already has runtime state.
2. If pre-bootstrap:
   - validate the manifest
   - complete `manifest_review`
   - if `manifest_review` changes the manifest, validate it again
3. If runtime exists:
   - read the latest status snapshot
   - check for `confirmation_required`
   - check for `direction_change_confirmation_required`
4. If a gate is active:
   - stop normal orchestration narration
   - explain the gate
   - ask the user for approval or hold
5. Only resume normal orchestration after the gate is resolved or the user explicitly chooses to keep discussing while blocked.

## Suggested Prompt Shape

When asking the user, always include:

- what happened
- why user input is required now
- the recommended or queued action
- what happens if the user does nothing

For example:

- `manifest_review`: "These manifest settings will change how aggressively the orchestrator runs. I recommend X. If you do not want to decide yet, I will hold bootstrap."
- `spec_confirmation`: "Task `<task-id>` has a frozen spec waiting for approval. If you do not approve it, execution remains blocked."
- `direction_change`: "Task `<task-id>` is blocked on a queued direction change: `<action>`. If you do not approve it, the task remains blocked."

## Defaults

- No answer means no progress.
- For runtime gates, the task stays blocked.
- For manifest review, bootstrap should not continue through ambiguous behavior-sensitive choices.

## Non-Goals

This reference does not define:

- a push notification mechanism
- a dedicated inbox UI
- a dashboard
- a unified multi-option resolver
- multi-user approval flows
