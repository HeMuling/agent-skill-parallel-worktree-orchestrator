---
name: parallel-worktree-orchestrator
description: Supervisor-first orchestration for large multi-task builds that need one worktree per parent task, Ralph-task decomposition, automatic repair, semantic replay, merge conflict reduction, and continuous status monitoring.
---

# Parallel Worktree Orchestrator

Use this skill to run a supervisor-owned multi-task build with one worktree per parent task. Treat this file as the operating guide: it tells the agent what order to follow, what state to inspect at each phase, what script to run next, and which reference to open for detailed rules.

## Use This Skill When

- the user needs one supervisor process to own scheduling, repair, merge routing, and cleanup;
- the work is large enough to split into parent tasks and serial Ralph tasks;
- the run needs dedicated repair, replay, or resolution handling instead of ad hoc retries;
- the user wants a persistent repo-local runtime under `.orchestrator/`.

Do not use this skill for a simple single-agent iterative coding loop.

## Core Invariants

- Supervisor first. Workers do not make final routing or integration decisions.
- One parent task equals one worktree from start to finish.
- One parent task contains a serial list of Ralph tasks.
- One Ralph task equals one closed loop plus one formal commit.
- Shared docs are supervisor-owned. Workers may propose `supervisor_updates`, but the supervisor applies the final write.
- Repair and semantic replay are isolated from the parent task branch. Resolution reuses the parent task worktree.
- `.orchestrator/` is the only runtime root. After bootstrap, use repo-local runtime files, not the original skill-path scripts.
- Runtime naming is semantic-first. Use `semantic_name` for worktrees, branches, and sessions.
- Human interaction is operator work. `manifest_review`, frozen-spec confirmation, and direction-change confirmation are not parent tasks or Ralph tasks.
- Prompts are rendered artifacts from manifest + runtime state + prior reports. Do not hand-write fresh ad hoc prompts on every loop.

## Actor Ownership

- Top-top operator session:
  - prepares and reviews manifests;
  - explains status to the user;
  - handles `manifest_review` and runtime human gates;
  - does not invent routes that are not represented in manifest, runtime state, or queued control-plane actions.
- Supervisor:
  - owns the heartbeat loop;
  - consumes reports;
  - routes repair, replay, resolution, and merge decisions;
  - applies supervisor-owned shared-doc updates;
  - maintains snapshots, prompts, and cleanup.
- Worker lane:
  - works only on the current Ralph task in the parent task worktree;
  - writes Ralph-task and parent-task reports;
  - does not own shared-doc final writes.
- Validator lane:
  - evaluates the current Ralph task against the frozen spec and review dimensions;
  - emits the next route but does not apply it directly.
- Repair lane:
  - handles shared fixes in the repair worktree.
- Semantic replay lane:
  - handles Class B replay / shared-infra retargeting in the replay worktree.
- Resolution lane:
  - handles unresolved cases in the parent task worktree with a dedicated session and report contract.

## Execution Guide

### Phase 1: Prepare a Seed Manifest

Goal:
- produce a valid input manifest that names the project, repo, runtime root, tasks, file classes, and policies.

Do:
- start from [`assets/manifest.template.json`](assets/manifest.template.json) or an existing manifest;
- if the source is a Markdown implementation plan, derive parent tasks, `ralph_tasks`, dependencies, and `source_ref` fields from executable work only;
- set `base_branch`, `workdir`, `semantic_name`, `file_classes`, `merge_policy`, `repair_policy`, and task risk fields;
- keep behavior-sensitive settings in the manifest, not in prompt prose or one-off shell flags.

Output:
- a seed manifest file suitable for bootstrap.

Refs:
- [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- [`references/template-usage.md`](references/template-usage.md)

### Phase 2: Validate the Seed Manifest

Goal:
- make the seed manifest valid before bootstrap.

Do:
- run [`scripts/validate_manifest.py`](scripts/validate_manifest.py) on the seed manifest before bootstrap;
- resolve missing required values such as `base_branch` before trying to bootstrap;
- if behavior-sensitive defaults are acceptable, write them into the seed manifest explicitly so bootstrap consumes a validated input.

Output:
- a validated seed manifest ready for bootstrap.

Refs:
- [`references/template-usage.md`](references/template-usage.md)

### Phase 3: Bootstrap the Repo-Local Runtime

Goal:
- materialize `.orchestrator/` and switch to repo-local runtime assets.

Do:
- run [`scripts/bootstrap_runtime.py`](scripts/bootstrap_runtime.py) with the validated seed manifest;
- let bootstrap create `.orchestrator/manifest.json`, `.orchestrator/runtime-state.json`, `.orchestrator/supervisor_loop.py`, repo-local scripts, templates, specs, reports, prompts, and the name registry;
- from this point on, use `.orchestrator/scripts/*` and `.orchestrator/supervisor_loop.py`, not the original skill-path scripts, for the long-lived run.

Output:
- a ready repo-local runtime root under `.orchestrator/`.

Refs:
- [`references/template-usage.md`](references/template-usage.md)

### Phase 4: Review the Local Manifest Before Runtime

Goal:
- use the repo-local runtime to review the current manifest before the first real worker launch.

Do:
- use `.orchestrator/scripts/render_manifest_review.py` and `.orchestrator/scripts/confirm_manifest_review.py` when the runtime indicates review is required;
- treat `manifest_review` as the user-facing review-and-override step for the current manifest settings and task setup;
- use the `Decision` block in the rendered packet as the stable operator-facing format: `Description` plus `Plan`;
- if `manifest_review` changes `.orchestrator/manifest.json`, run `.orchestrator/scripts/validate_manifest.py` again before continuing;
- only after the review step is resolved should normal runtime flow begin.

Stop Conditions:
- if `manifest_review_required=true`, do not start the normal runtime flow until the review step has been emitted and resolved according to runtime state;
- if review changes make the local manifest invalid, stop and fix the manifest before starting runtime.

Refs:
- [`references/operator-human-gates.md`](references/operator-human-gates.md)
- [`references/template-usage.md`](references/template-usage.md)

### Phase 5: Start the Supervisor Runtime

Goal:
- launch the long-lived control plane and use the tmux + Codex contract consistently for runtime lanes.

Do:
- run `.orchestrator/supervisor_loop.py`;
- launch supervisor, worker, repair, replay, and resolution sessions with the repo-local tmux contract;
- keep one long-lived supervisor session;
- keep the top-top operator session as the user-facing monitor, but do not make human-gate handling depend on tmux injection.

Output:
- a running supervisor loop that owns scheduling, routing, and snapshots.

Refs:
- [`references/agent-invocation.md`](references/agent-invocation.md)
- [`references/supervisor-first.md`](references/supervisor-first.md)

### Phase 6: Follow the Heartbeat Order

Every supervisor heartbeat should do work in this order:

1. Ensure state defaults, repo-root cleanliness, and the supervisor session.
2. Reconcile `manifest_review` state:
   - if review is required and not yet emitted, render it and stop for this heartbeat;
   - if review is still pending on the next control step, resolve it as `default_continue`;
3. For each task:
   - sync frozen-spec confirmation state and task artifacts;
   - refresh dependency-driven status;
   - refresh confirmation packets and direction-change packets;
   - enforce human gates;
   - apply queued direction changes that were already confirmed;
   - consume the stage report implied by the task's current state.
4. Apply supervisor-owned shared-doc updates.
5. Render prompts for the lanes that are dispatchable now.
6. Route merges and repair/replay follow-up.
7. Render status snapshots.
8. Run cleanup.

Refs:
- [`references/supervisor-first.md`](references/supervisor-first.md)
- [`references/template-usage.md`](references/template-usage.md)

### Phase 7: Dispatch the Correct Lane From State

Use this mapping before dispatching any prompt:

- if `manifest_review_required=true`:
  - treat `manifest_review` as the current pre-runtime review window;
  - while `manifest_review.resolution=pending`, do not expose downstream task gates as the primary operator action;
  - ref: [`references/operator-human-gates.md`](references/operator-human-gates.md)
- if `confirmation_required=true`:
  - stop the blocked task and handle frozen-spec confirmation;
  - ref: [`references/operator-human-gates.md`](references/operator-human-gates.md)
- if `direction_change_confirmation_required=true`:
  - stop the blocked task and handle the queued direction change;
  - ref: [`references/operator-human-gates.md`](references/operator-human-gates.md)
- if `spec_status=draft`:
  - dispatch `plan_review`;
  - ref: [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- if `spec_status=alignment_pending` and `planning_stage=''`:
  - dispatch `criteria_alignment`;
  - ref: [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- if `spec_status=alignment_pending` and `planning_stage=taskization_draft`:
  - dispatch `taskization_draft`;
  - ref: [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- if `spec_status=alignment_pending` and `planning_stage=taskization_commit`:
  - dispatch `taskization_commit`;
  - ref: [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- if `validator_pending=true`:
  - dispatch `validator`;
  - ref: [`references/supervisor-first.md`](references/supervisor-first.md)
- if `status=running`:
  - dispatch `worker`;
  - ref: [`references/template-usage.md`](references/template-usage.md)
- if `status=blocked` and the task is still in execution mode:
  - dispatch `worker` only when the block is a local remediation path, not a human gate or spec-stage stop;
  - ref: [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- if `status=repair_in_progress`:
  - dispatch `repair`;
  - ref: [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- if `status=semantic_replay_required`:
  - dispatch `semantic_replay`;
  - ref: [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- if `status=resolution_in_progress`:
  - dispatch `resolution`;
  - ref: [`references/supervisor-first.md`](references/supervisor-first.md)
- if `status=ready_to_merge`:
  - run merge preflight before any merge attempt;
  - ref: [`references/merge-repair-policy.md`](references/merge-repair-policy.md)

### Phase 8: Consume Reports and Route the Next Action

Use these rules when a new report appears:

- Worker report:
  - record `summary`, `pending_commit`, `needs_shared_fix`, and `supervisor_updates_pending`;
  - set `validator_pending=true`;
  - next step is the validator lane.
- Validator report:
  - `passed`:
    - mark the current Ralph task complete;
    - clear local remediation artifacts;
    - advance to the next Ralph task or `ready_to_merge`.
  - `inconclusive`:
    - use `.orchestrator/scripts/route_repair.py`;
    - prefer `gather_evidence` before implementation changes;
    - record first-class local remediation artifacts when the route is local.
  - `review_failed`:
    - use `.orchestrator/scripts/route_repair.py`;
    - local routes become first-class local remediation artifacts;
    - shared blockers route to repair or semantic replay.
  - `invalidated`:
    - move into spec-resolution or fresh-worktree handling depending on route and failure scope.
- Repair report:
  - `ready_to_retry` resumes the parent task after shared fix consumption;
  - `needs_semantic_replay` escalates to replay;
  - `failed` blocks the task.
- Semantic replay report:
  - `ready_to_retry` resumes the parent task after replay consumption;
  - `failed` blocks the task.
- Resolution report:
  - may reopen draft/alignment/taskization, freeze a new spec, request fresh worktree, or resume execution;
  - resolution retries are budgeted by `resolution_case_fingerprint`.

Routing Helpers:
- use `.orchestrator/scripts/route_repair.py` for validator-driven routing;
- use `.orchestrator/scripts/classify_merge_conflicts.py` for file-class routing;
- use `.orchestrator/scripts/merge_surface.py` to distinguish aligned overlap from real merge conflict on Class A surfaces.

Refs:
- [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- [`references/supervisor-first.md`](references/supervisor-first.md)

### Phase 9: Handle Human Gates Before Continuing

Human gates always short-circuit normal task flow.

- `manifest_review`:
  - inputs:
    - `.orchestrator/prompts/operator/manifest_review.md`
    - `.orchestrator/reports/operator/manifest_review.json`
  - apply with:
    - `.orchestrator/scripts/confirm_manifest_review.py --resolution explicit_continue`
    - `.orchestrator/scripts/confirm_manifest_review.py --resolution default_continue`
  - ref:
    - [`references/operator-human-gates.md`](references/operator-human-gates.md)
- frozen-spec confirmation:
  - inputs:
    - `.orchestrator/prompts/<task-id>/confirmation_request.md`
    - `.orchestrator/reports/<task-id>/confirmation_request.json`
  - apply with:
    - `.orchestrator/scripts/confirm_task_spec.py`
  - ref:
    - [`references/operator-human-gates.md`](references/operator-human-gates.md)
- direction-change confirmation:
  - inputs:
    - `.orchestrator/prompts/<task-id>/direction_change_request.md`
    - `.orchestrator/reports/<task-id>/direction_change_request.json`
  - apply with:
    - `.orchestrator/scripts/confirm_direction_change.py`
  - ref:
    - [`references/operator-human-gates.md`](references/operator-human-gates.md)

When the user has not given a clear answer:
- `manifest_review` falls back to `default_continue`
- runtime gates still keep the task blocked

### Phase 10: Merge and Cleanup

Goal:
- integrate only on a clean repo root and preserve supervisor ownership of shared surfaces.

Do:
- merge only when the repo root is clean;
- run merge preflight first;
- apply Class A `supervisor_updates` before retrying doc merges;
- treat aligned Class A overlap as mergeable after the integration surface matches the task branch;
- route Class B shared infra/test conflicts to semantic replay;
- let Class C task-owned code follow normal merge flow;
- run `.orchestrator/scripts/cleanup_runtime.py` after snapshots.

Refs:
- [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- [`references/supervisor-first.md`](references/supervisor-first.md)

## State Cheat Sheet

Interpret runtime state on these axes:

- Operator gates:
  - `manifest_review_required`
  - `manifest_review.resolution`
  - `manifest_review.window_closed`
  - `confirmation_required`
  - `direction_change_confirmation_required`
- Spec axis:
  - `draft`
  - `alignment_pending`
  - `frozen`
  - `invalidated`
- Planning axis:
  - `planning_stage=''`
  - `planning_stage=taskization_draft`
  - `planning_stage=taskization_commit`
- Execution axis:
  - `pending`
  - `running`
  - `blocked`
  - `repair_in_progress`
  - `semantic_replay_required`
  - `resolution_in_progress`
  - `ready_to_merge`
  - `merged`
  - `complete`
  - `failed`
- Remediation / merge helpers:
  - `active_local_remediation.mode`
  - `shared_conflict_class`
  - `resolution_scope`
  - `resolution_case_id`
  - `resolution_case_fingerprint`
  - `aligned_overlapping_paths`

Do not flatten these into one mental status. Read them as separate state axes.

## Primary Runtime Artifacts

Inspect these first when you need ground truth:

- `.orchestrator/manifest.json`
- `.orchestrator/runtime-state.json`
- `.orchestrator/status_snapshot.json`
- `.orchestrator/status_snapshot.md`
- `.orchestrator/specs/<task-id>/task_spec.json`
- `.orchestrator/reports/<task-id>/criteria_packet.json`
- `.orchestrator/reports/<task-id>/validation_report.json`
- `.orchestrator/reports/<task-id>/decision_log.md`
- `.orchestrator/reports/<task-id>/local_remediation.json`
- `.orchestrator/prompts/<task-id>/*.md`

Prompt artifacts tell the lane what to do next. JSON reports and runtime state remain authoritative.

## If Blocked, Check in This Order

1. `manifest_review_required` and `manifest_review.resolution`
2. `confirmation_required`
3. `direction_change_confirmation_required`
4. `repo_root_dirty`
5. report validation errors
6. `resolution_case_fingerprint` and retry budget
7. `shared_conflict_class`, `conflicted_paths`, and `aligned_overlapping_paths`
8. `active_local_remediation`

If the issue is still unclear after those checks, open the relevant ref before inventing a new route.

## Reference Map

- plan decomposition and manifest shape:
  - [`references/plan-to-manifest.md`](references/plan-to-manifest.md)
- local bootstrap and command order:
  - [`references/template-usage.md`](references/template-usage.md)
- tmux + Codex session launch and prompt delivery:
  - [`references/agent-invocation.md`](references/agent-invocation.md)
- supervisor ownership, heartbeat, and integration rules:
  - [`references/supervisor-first.md`](references/supervisor-first.md)
- repair, replay, file classes, and merge behavior:
  - [`references/merge-repair-policy.md`](references/merge-repair-policy.md)
- top-top operator flow, manifest review, and runtime human gates:
  - [`references/operator-human-gates.md`](references/operator-human-gates.md)
