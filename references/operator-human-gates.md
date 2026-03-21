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

1. unresolved `manifest_review` review window before the first real worker launch
2. `confirmation_required = true`
3. `direction_change_confirmation_required = true`

If any of these are active, ask the user first. Do not continue as if the run can proceed normally.

## 1. Manifest Review

### When to do it

Run one `manifest_review` after bootstrap and before the first real worker launch.

`validate_manifest.py` is necessary, but it is not enough. Schema validity does not mean the user has seen the current/default manifest settings and task setup.

`manifest_review` is the pre-runtime review-and-override window for the current local plan. It is not a parent task, Ralph task, or runtime repair gate.

### What to review

At minimum:

- `base_branch`
- `model`
- `reasoning_effort`
- `supervisor.max_parallel_tasks`
- `supervisor.allow_manual_review`
- task boundaries and titles
- task `dependsOn`
- Ralph-task counts
- task `risk_level`
- task `tripwire_sensitive`

Also review these when they are ambiguous, default-derived, or likely to change control behavior:

- `file_classes`
- `merge_policy`
- `repair_policy`

### How to ask

Use a concise operator format with a stable `Decision` block:

- `Description`: what the user is confirming right now
- `Plan`: the current/default manifest settings and task setup that will be used

The top-top session may summarize the plan in its own words, but it must not invent a different review structure or timing rule.

For `manifest_review`, the default fallback is:

- if the user explicitly approves, resolve as `explicit_continue`
- if the user says to use the default/current plan, resolve as `default_continue`
- if the user does not reply during the review window, the run continues with the current/default plan and the review resolves as `default_continue`

### What not to do

- Do not silently keep ambiguous values just because the manifest validates.
- Do not re-ask for values that are already explicit and clearly user-chosen.
- Do not treat `default_continue` as if it were the same thing as explicit human approval.
- Do not retroactively reopen `manifest_review` after the review window has already closed. Later changes are new change requests.

### Runtime artifacts

The runtime materializes a repo-local manifest-review packet:

- `.orchestrator/prompts/operator/manifest_review.md`
- `.orchestrator/reports/operator/manifest_review.json`
- `.orchestrator/runtime-state.json`

Runtime state tracks the review window under `manifest_review`:

- `emitted`
- `resolution = pending | explicit_continue | default_continue`
- `window_closed`

Apply an explicit user approval with:

```bash
python3 .orchestrator/scripts/confirm_manifest_review.py \
  --manifest .orchestrator/manifest.json \
  --state .orchestrator/runtime-state.json \
  --resolution explicit_continue
```

Resolve it to the current/default plan with:

```bash
python3 .orchestrator/scripts/confirm_manifest_review.py \
  --manifest .orchestrator/manifest.json \
  --state .orchestrator/runtime-state.json \
  --resolution default_continue
```

`status_snapshot` exposes this under `operator_gates`. While `manifest_review.resolution = pending`, downstream task gates are not the primary operator action.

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
   - bootstrap the repo-local runtime
3. If runtime exists:
   - read the latest status snapshot
   - check whether `manifest_review_required = true`
   - if `manifest_review.resolution = pending`, handle the current review window first
   - if `manifest_review` changes the manifest, validate it again before continuing
   - check for `confirmation_required`
   - check for `direction_change_confirmation_required`
4. If a gate is active:
   - stop normal orchestration narration
   - explain the gate
   - ask the user for approval, default-continue, or hold as appropriate for that gate
5. Only resume normal orchestration after the gate is resolved.

## Suggested Prompt Shape

When asking the user, always include:

- what happened
- why user input is required now
- the recommended or queued action
- what happens if the user does nothing

For example:

- `manifest_review`: "I have prepared the current/default manifest settings and task setup for this run. Review the `Description` and `Plan`. If you want this exact plan, I can continue. If you do not reply during this review window, the run will continue with the current/default plan."
- `spec_confirmation`: "Task `<task-id>` has a frozen spec waiting for approval. If you do not approve it, execution remains blocked."
- `direction_change`: "Task `<task-id>` is blocked on a queued direction change: `<action>`. If you do not approve it, the task remains blocked."

## Defaults

- For `manifest_review`, no answer during the review window resolves as `default_continue`.
- For runtime gates, the task stays blocked.
- After `manifest_review.window_closed = true`, later feedback no longer rewrites that review. Treat later changes as new change requests.

## Non-Goals

This reference does not define:

- a push notification mechanism
- a dedicated inbox UI
- a dashboard
- a unified multi-option resolver
- multi-user approval flows
