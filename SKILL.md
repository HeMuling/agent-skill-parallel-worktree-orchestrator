---
name: parallel-worktree-orchestrator
description: Supervisor-first orchestration for large multi-task builds that need one worktree per parent task, Ralph-task decomposition, automatic repair, semantic replay, merge conflict reduction, and continuous status monitoring.
---

# Parallel Worktree Orchestrator

Supervisor-first orchestration for multi-task builds using tmux + Codex.

This skill is for control-plane work, not just "spawn many workers." Parallel execution only works when a supervisor owns scheduling, repair, integration, and cleanup.

## When to Use

Use this skill when the user needs:

- coordinated execution of many related tasks across multiple worktrees;
- one supervisor process continuously monitoring progress and making decisions;
- parent tasks split into smaller Ralph tasks with explicit gates;
- automatic repair, retry, or semantic replay for shared blockers;
- merge conflict reduction and structured integration instead of ad hoc rebases.

If the job is a single-agent iterative build loop without orchestration, this skill is unnecessary. Use a simpler single-session loop when you do not need supervisor-owned scheduling, repair, replay, and merge routing.

## Non-Negotiable Rules

- **Supervisor first**: the supervisor is the highest control layer. Workers do not make final integration decisions.
- **One parent task = one worktree**: every orchestrator task owns exactly one worktree from start to finish.
- **One parent task = many Ralph tasks**: the parent task is decomposed into a serial list of Ralph tasks inside that worktree.
- **One Ralph task = one closed loop + one commit**: a Ralph task must finish `implement -> validate -> final report -> single commit` before the next Ralph task starts.
- **Preserve Ralph history**: keep the Ralph-task commit chain on the parent task branch; do not squash it into one parent-task commit.
- **Shared docs are supervisor-owned**: workers may propose updates, but the supervisor owns the final write for shared governance documents.
- **Repair and replay are isolated**: shared fixes and semantic replay happen in dedicated repair worktrees, never as extra commits on the parent task branch.
- **Resolution reuses the parent task worktree**: unresolved-case resolution runs in the parent task worktree with its own session and report channel; it does not get a separate resolution worktree or branch.
- **Standard runtime root**: create a repo-local `.orchestrator/` runtime root and keep manifest, state, prompts, reports, logs, scripts, and templates there.
- **Runtime naming is semantic-first**: worktree paths, branch names, and tmux session names should use each task's `semantic_name`, not `task_id`.
- **Keep a local name registry**: store a repo-local semantic-name to task-id mapping under `.orchestrator/name-registry.json`.
- **Local runtime after bootstrap**: once `.orchestrator/` is materialized, run `.orchestrator/scripts/*` and `.orchestrator/supervisor_loop.py`, not the original skill-path scripts for the long-lived workflow.
- **No manual copy workflow**: do not tell the agent to manually `cp` individual Python files and run them. Bootstrap materializes the repo-local runtime.
- **Planning is stage-based**: upstream work must move through `plan_review -> criteria_alignment -> taskization_draft -> taskization_commit` before a new frozen spec is minted.
- **Two human gates are fixed**: execution waits on frozen-spec confirmation, and direction-changing routes wait on a second confirmation packet.
- **Human interaction is operator work, not execution work**: `manifest_review` and runtime human-gate handling belong to the top-top operator session; they are not parent tasks or Ralph tasks.
- **Risk changes control load**: `risk_level` must alter required plan-review coverage and validator review dimensions, not just prompt wording.
- **Roles are repo-stable assets**: prompts should load `professional_role + functional_role` from repo-stable role files, not bury all role behavior in inline prompt prose.
- **Prompts are state-derived artifacts**: render worker / repair / replay / resolution prompts from templates + manifest context + runtime state + prior reports; do not hand-write fresh prompts on every loop.
- **Interactive agent delivery is standardized**: long-lived Codex TUI sessions run in tmux, prompts are injected with `load-buffer + paste-buffer`, and JSON report files under `.orchestrator/reports/` are authoritative.

## Manifest Review Protocol

- Inspect `.orchestrator/manifest.json` before the first real run.
- Run [`scripts/validate_manifest.py`](scripts/validate_manifest.py) before worker launch, but treat schema validity and user review as separate concerns.
- `validate_manifest.py` only validates schema / contract and applies defaults. It does not replace user-facing manifest review.
- The top-top operator session must perform one `manifest_review` before the first real run whenever behavior-sensitive parameters are missing, default-derived, ambiguous, or high-risk.
- Do not re-ask for values that are already explicit and clearly user-chosen in the local manifest.
- At minimum, review these behavior-sensitive parameters before a real run:
  - top-level `base_branch`
  - top-level `model`
  - top-level `reasoning_effort`
  - `supervisor.max_parallel_tasks`
  - `supervisor.allow_manual_review`
- Also review `file_classes`, `merge_policy`, `repair_policy`, and task `risk_level` / `tripwire_sensitive` when they are ambiguous, default-derived, or likely to change control behavior.
- `base_branch` is required before a real run and has no default. If it is missing, ask the user and write the answer into the manifest.
- If the user does not provide a value, write the defaults directly into `.orchestrator/manifest.json`:
  - `model = gpt-5.4`
  - `reasoning_effort = xhigh`
  - `supervisor.max_parallel_tasks = 6`
  - `supervisor.allow_manual_review = false`
- If a behavior-sensitive field is ambiguous rather than missing, do not silently pick a value just because the manifest is schema-valid. Ask the user first.
- `.orchestrator/manifest.json` is the single source of truth for these settings. Do not scatter them across script constants, prompts, or ad hoc launch flags.

## Core Concepts

### 1. Supervisor Control Plane

The supervisor owns:

- task selection, dependency advancement, and concurrency limits;
- heartbeat polling, status snapshots, and notifications;
- repo-root integration cleanliness;
- merge decisions, retry decisions, repair routing, replay routing, and resolution routing;
- runtime cleanup for sessions, worktrees, repair worktrees, and stale state;
- final application of supervisor-owned shared-doc updates.

Read [`references/supervisor-first.md`](references/supervisor-first.md) when designing or auditing supervisor behavior.
Read [`references/operator-human-gates.md`](references/operator-human-gates.md) when the top-top session must handle user-facing review or gate resolution.

### 2. Parent Task Manifest and Runtime Root

Required manifest concepts:

- `parent_task` identity and dependency structure;
- top-level `base_branch`;
- ordered `ralph_tasks[]` inside each parent task;
- task-level `semantic_name` for worktree / branch / session naming;
- optional `plan_source` at the manifest root and optional task / Ralph-task-level `source_ref` when the manifest comes from an existing plan;
- `model`, `reasoning_effort`, `supervisor.max_parallel_tasks`, and `supervisor.allow_manual_review` in `.orchestrator/manifest.json`;
- per-Ralph-task acceptance criteria, validation gates, and completion criteria;
- `task_commit_policy = one_commit_per_ralph_task`;
- `file_classes`, `merge_policy`, `repair_policy`, and `supervisor_updates`;
- repo-wide `background[]` and optional per-task / per-Ralph-task `context[]` when prompt generation needs explicit background information.

Runtime naming contract:

- parent worktree / branch / session use `semantic_name`;
- repair and replay use `repair-<semantic_name>` and `replay-<semantic_name>`;
- resolution reuses the parent task worktree and only gets a dedicated `resolution-<semantic_name>` session;
- `.orchestrator/name-registry.json` is the local mapping table between `semantic_name` and `task_id`.

Use [`assets/manifest.template.json`](assets/manifest.template.json) as the seed manifest. The bootstrap step materializes `.orchestrator/` before worker launch, then the agent updates the local manifest in place.

Prompt materialization contract:

- every active parent task must have a rendered prompt artifact under `.orchestrator/prompts/<task-id>/`;
- the rendered prompt must be derived from template + manifest + runtime state + previous report / last-attempt memory;
- every rendered stage prompt must carry the resolved `professional_role`, `functional_role`, supporting roles, and their repo-stable role file paths;
- background information may come from `background[]`, `context[]`, or `.orchestrator/context/*.md`;
- the supervisor heartbeat must refresh prompts after meaningful state changes.

Stable artifact contract:

- `.orchestrator/specs/<task-id>/task_spec.json` is the current working task spec mirror;
- `.orchestrator/reports/<task-id>/criteria_packet.json` is the compact cross-stage packet the next stage should consume first;
- `.orchestrator/reports/<task-id>/validation_report.json` is the stable validator artifact;
- `.orchestrator/reports/<task-id>/decision_log.md` is the append-only control-plane audit trail.

### 3. Plan-To-Manifest

- This skill supports `Markdown-first` plan decomposition.
- If you start from an existing Markdown implementation plan, read the plan before editing `.orchestrator/manifest.json`.
- Derive parent tasks and `ralph_tasks` from executable work only.
- Derive one stable, unique `semantic_name` for every parent task.
- Keep risks, notes, open questions, and future ideas in `background`, `context`, or supervisor notes instead of turning them into executable tasks.
- When a manifest is derived from a Markdown plan, record:
  - top-level `plan_source`
  - task-level `source_ref`
  - Ralph-task-level `source_ref`

Read [`references/plan-to-manifest.md`](references/plan-to-manifest.md) for the decomposition, mapping, and dependency rules.

### 4. File Classes

Every orchestration run must define three file classes:

- **Class A**: shared governance and shared docs. These are trunk-owned and supervisor-owned for final writes.
- **Class B**: shared infra and shared tests. These must not be resolved with blind auto-merge when both sides changed them.
- **Class C**: task-owned code, config, outputs, and task-local tests.

Read [`references/merge-repair-policy.md`](references/merge-repair-policy.md) when defining file classes or merge rules.

### 5. Two-Level Reporting Contract

Workers must report at two levels:

- **Ralph task report**:
  - current Ralph task status;
  - validation results and gates run;
  - the single commit created for that Ralph task;
  - whether shared fix / replay is needed;
  - any `supervisor_updates`.
- **Parent task report**:
  - aggregate status for the whole parent task;
  - list of completed Ralph tasks and their commits;
  - whether the parent task is `ready_to_merge`;
  - summary of acceptance/completion criteria results.

The supervisor must consume these reports. A report that exists but is not consumed does not count as completion.

### 6. State Model

Required Ralph-task states:

- `pending`
- `running`
- `blocked`
- `validated`
- `committed`
- `failed`

Required parent-task states:

- `pending`
- `running`
- `repair_in_progress`
- `resolution_in_progress`
- `semantic_replay_required`
- `ready_to_merge`
- `merged`
- `complete`
- `failed`

Runtime bookkeeping should also track:

- top-level `supervisor_session`
- per-task `session`, `repair_session`, `replay_session`, `resolution_session`
- top-level `name_registry_path`
- per-task `current_prompt_path`
- per-task `last_report_path`
- per-task `last_decision_id`
- per-task `resolution_case_id`, `resolution_case_fingerprint`
- per-task `resolution_attempt_count`, `resolution_attempts[]`
- per-task `last_resolution_report_path`

### 7. Prebuilt Scaffolding

This skill ships small, parameterized scaffolding so you do not have to rebuild fragile control-plane glue on every run.

Scripts in [`scripts/`](scripts/) provide:

- [`bootstrap_runtime.py`](scripts/bootstrap_runtime.py): create the standard `.orchestrator/` runtime root, materialize local scripts/templates, render `supervisor_loop.py`, and initialize `runtime-state.json`.
- [`validate_manifest.py`](scripts/validate_manifest.py): validate parent-task, Ralph-task, file-class, merge-policy, and repair-policy structure.
- [`validate_report.py`](scripts/validate_report.py): validate worker / parent / validator / repair / replay / resolution / plan-review / criteria-alignment / supervisor JSON reports before the supervisor consumes them.
- [`apply_supervisor_updates.py`](scripts/apply_supervisor_updates.py): apply structured Class A shared-doc updates on the integration surface and record a supervisor-owned commit.
- [`classify_merge_conflicts.py`](scripts/classify_merge_conflicts.py): classify conflicted paths as Class A/B/C and recommend `auto_resolve_doc`, `semantic_replay`, `normal_merge`, or `defer_dirty_root`.
- [`route_repair.py`](scripts/route_repair.py): choose the next repair action from task state, repair report, and repo-root cleanliness.
- [`role_contract.py`](scripts/role_contract.py): resolve repo-stable role files and emit stage-aware role bundles.
- [`render_supervisor_prompt.py`](scripts/render_supervisor_prompt.py): render a supervisor decision prompt and decision report path under `.orchestrator/prompts/supervisor/` and `.orchestrator/reports/supervisor/`.
- [`render_task_prompt.py`](scripts/render_task_prompt.py): render worker, validator, repair, semantic-replay, resolution, plan-review, criteria-alignment, taskization-draft, or taskization-commit prompts from manifest + runtime state + prior reports + background context.
- [`render_status_snapshot.py`](scripts/render_status_snapshot.py): render `status_snapshot.json` and `status_snapshot.md` from manifest + runtime state.
- [`render_confirmation_request.py`](scripts/render_confirmation_request.py): materialize the repo-local confirmation packet for any frozen spec that is waiting on user confirmation.
- [`render_direction_change_request.py`](scripts/render_direction_change_request.py): materialize the second human-gate packet for invalidation, reopen, and fresh-worktree direction changes.
- [`manage_task_spec.py`](scripts/manage_task_spec.py): mint new frozen specs, reopen draft/alignment/taskization, and refresh draft artifacts.
- [`confirm_task_spec.py`](scripts/confirm_task_spec.py): confirm the current frozen spec and release execution.
- [`confirm_direction_change.py`](scripts/confirm_direction_change.py): confirm a hard-stop / direction-change packet so the queued route can apply.
- [`tmux_codex_session.py`](scripts/tmux_codex_session.py): standardize tmux-backed interactive Codex session launch, prompt injection, and pane capture.
- [`cleanup_runtime.py`](scripts/cleanup_runtime.py): identify and optionally clean orphan sessions, finished worktrees, and stale repair worktrees.

Templates in [`assets/`](assets/) provide output-facing seed files:

- [`manifest.template.json`](assets/manifest.template.json)
- [`worker_prompt.md.tmpl`](assets/worker_prompt.md.tmpl)
- [`plan_review_prompt.md.tmpl`](assets/plan_review_prompt.md.tmpl)
- [`criteria_alignment_prompt.md.tmpl`](assets/criteria_alignment_prompt.md.tmpl)
- [`taskization_prompt.md.tmpl`](assets/taskization_prompt.md.tmpl)
- [`taskization_commit_prompt.md.tmpl`](assets/taskization_commit_prompt.md.tmpl)
- [`repair_prompt.md.tmpl`](assets/repair_prompt.md.tmpl)
- [`semantic_replay_prompt.md.tmpl`](assets/semantic_replay_prompt.md.tmpl)
- [`resolution_prompt.md.tmpl`](assets/resolution_prompt.md.tmpl)
- [`supervisor_prompt.md.tmpl`](assets/supervisor_prompt.md.tmpl)

The bootstrap seed for the repo-local control plane lives in [`scripts/supervisor_loop.py.tmpl`](scripts/supervisor_loop.py.tmpl), not in `assets/`.

This scaffolding covers runtime bootstrap and prompt materialization, but it does not replace repo-specific worker launch logic or merge strategy.

## Workflow

1. Seed `.orchestrator/manifest.json` from [`assets/manifest.template.json`](assets/manifest.template.json) or an existing manifest.
2. Run [`scripts/bootstrap_runtime.py`](scripts/bootstrap_runtime.py) to materialize the repo-local runtime.
3. Update `.orchestrator/manifest.json` in place:
   - if you are starting from an existing Markdown plan, map it into manifest structure using [`references/plan-to-manifest.md`](references/plan-to-manifest.md);
   - fill task structure, `semantic_name`, file classes, policies, and context;
   - ask the user for `base_branch` if it is missing; there is no default;
   - if `model`, `reasoning_effort`, `supervisor.max_parallel_tasks`, or `supervisor.allow_manual_review` are missing and the user does not answer, write the defaults directly into the local manifest.
4. Run [`scripts/validate_manifest.py`](scripts/validate_manifest.py) on the local manifest before any worker launch.
5. Complete one `manifest_review` over behavior-sensitive parameters before the first real worker launch.
   - if `manifest_review` changes the manifest, run [`scripts/validate_manifest.py`](scripts/validate_manifest.py) again before proceeding.
6. Before each continued top-top orchestrator turn, check for pending human interaction:
   - if runtime does not exist yet, resolve `manifest_review` first;
   - if runtime exists, inspect `.orchestrator/status_snapshot.*` and pending gate packets first;
   - if `confirmation_required=true` or `direction_change_confirmation_required=true`, stop normal orchestration discussion and ask the user before proceeding.
7. Render prompts with [`scripts/render_task_prompt.py`](scripts/render_task_prompt.py) before each turn:
   - `plan_review` when `spec_status=draft`;
   - `criteria_alignment` when `spec_status=alignment_pending` and `planning_stage=''`;
   - `taskization_draft` when `spec_status=alignment_pending` and `planning_stage=taskization_draft`;
   - `taskization_commit` when `spec_status=alignment_pending` and `planning_stage=taskization_commit`;
   - `worker` / `validator` / `repair` / `semantic_replay` / `resolution` during execution and recovery.
8. Launch supervisor / worker / repair / replay / resolution sessions with the repo-local `tmux + codex` contract in [`references/agent-invocation.md`](references/agent-invocation.md).
9. Run one worker per parent-task worktree and execute Ralph tasks serially in that worktree.
10. On blocks, use [`scripts/classify_merge_conflicts.py`](scripts/classify_merge_conflicts.py) and [`scripts/route_repair.py`](scripts/route_repair.py).
   - if a path would normally require `manual_review` but `supervisor.allow_manual_review=false`, route the task into the resolution channel instead of stopping for human review.
11. When scheduler or merge routing needs AI judgment, render a supervisor prompt with [`scripts/render_supervisor_prompt.py`](scripts/render_supervisor_prompt.py) and send it to the long-lived supervisor session.
12. Refresh prompts and snapshots on supervisor heartbeats, materialize confirmation packets and direction-change packets when gates are active, validate JSON reports before consuming them, merge only on a clean repo root, then inspect cleanup candidates with [`scripts/cleanup_runtime.py`](scripts/cleanup_runtime.py).

Read [`references/template-usage.md`](references/template-usage.md) for the repo-local command sequence.

## Worker Loop Contract

- `ralph_tasks` are the parent task's serial execution units inside one dedicated worktree.
- The Ralph loop is mandatory:
  - select the next unfinished Ralph task;
  - implement only that task;
  - run programmatic gates and task-specific acceptance checks;
  - if gates fail, retry or route repair without a formal commit;
  - if gates pass, write the report and create exactly one Ralph-task commit;
  - never start the next Ralph task on a dirty worktree.
- Workers report at two levels:
  - Ralph task report: task status, validation, commit, shared-fix need, `supervisor_updates`;
  - parent task report: aggregate status, completed Ralph tasks and commits, readiness to merge, acceptance/completion results.
- A report that exists but is not consumed by the supervisor does not count as completion.

## Top-Top Operator Protocol

- The top-top Codex session is the user-facing operator session for orchestrator runs.
- The top-top session must treat human interaction as operator work, not as parent-task or Ralph-task execution.
- Before continuing normal orchestration discussion, the top-top session must first check:
  - unresolved `manifest_review` work before bootstrap;
  - `confirmation_required`;
  - `direction_change_confirmation_required`.
- If either runtime human gate is active, the top-top session must pause normal progress reporting for that task and ask the user first.
- The top-top session may explain and summarize, but it must not invent a new route that is not represented by the current manifest, runtime state, or queued control-plane action.
- When the user has not given a clear answer, default to keeping the task blocked.

## Runtime Human-Gate Protocol

- Runtime human-gate handling is currently binary:
  - frozen-spec gate: approve or hold;
  - direction-change gate: approve the queued action or hold.
- Use the rendered gate artifacts to explain the current request:
  - `.orchestrator/prompts/<task-id>/confirmation_request.md`
  - `.orchestrator/prompts/<task-id>/direction_change_request.md`
- Use the repo-local scripts to apply the user's answer:
  - `.orchestrator/scripts/confirm_task_spec.py`
  - `.orchestrator/scripts/confirm_direction_change.py`
- Do not continue the blocked task until the relevant confirm script has been run or the user has explicitly chosen to hold and discuss.
- When asking the user, always include:
  - what happened;
  - why user input is required now;
  - the currently queued action or approval target;
  - what happens if the user does nothing: the task stays blocked.

## Escalation Policy

- The supervisor runs as a long-lived loop, not a one-off helper.
- Each heartbeat must poll sessions, refresh prompts, refresh snapshots, route retry/repair/replay/resolution, consume reports, gate merges on a clean repo root, and clean stale runtime artifacts.
- Each heartbeat must also enforce the two human gates:
  - `confirmation_required` for frozen specs;
  - `direction_change_confirmation_required` for invalidation, reopen, and fresh-worktree routes.
- Automatic repair is mandatory:
  - task-local failures retry in the parent worktree;
  - shared blockers go to a dedicated repair worktree;
  - Class B shared infra/test conflicts require semantic replay.
- If a route would normally become `manual_review`:
  - when `supervisor.allow_manual_review=true`, supervisor may emit `manual_review`;
  - when `supervisor.allow_manual_review=false`, supervisor must route the task into the resolution channel instead.
- Resolution keeps using the parent task worktree. It changes the session and prompt/report contract, not the underlying worktree.
- Merge rules:
  - Class A shared docs remain supervisor-owned;
  - Class B `changed in both` conflicts stop normal merge and trigger semantic replay;
  - Class C uses normal parent-task merge flow.

## Resolution Retry Policy

- Resolution is a dedicated automation channel for unresolved cases that would otherwise stop at `manual_review`.
- Each unresolved case must have a stable `resolution_case_id` and `resolution_case_fingerprint`.
- If the case fingerprint does not change, the same unresolved case may be attempted at most 3 times.
- Resolution attempt 2 and 3 must inherit the previous attempts' summaries, actions, and unresolved reasons.
- If attempt 3 still does not resolve the case, the task moves to `blocked`, not `failed`.
- A blocked resolution case may only reopen when the fingerprint changes or the user changes manifest/background/supervisor notes.

## Practical Guidance

- Keep `.orchestrator/` inside the repo so prompt artifacts, reports, and runtime state are easy to inspect and replay.
- Use stable semantic slugs for `semantic_name`; they are runtime-visible.
- Keep Ralph tasks small enough to validate clearly and commit atomically.
- Do not let workers directly own governance docs, release summaries, or shared tests just because it is convenient in the moment.
- Prefer deterministic gates over narrative "looks done" judgments.
- Treat prompt rendering as first-class control-plane state, not as an ad hoc string concatenation step hidden in worker launch commands.
- When a merge conflict repeats, change routing policy or file ownership; do not only increase retry counts.
- Start from the materialized local runtime before inventing repo-specific control-plane glue.

## References

- [`references/plan-to-manifest.md`](references/plan-to-manifest.md): how to derive parent tasks, `ralph_tasks`, dependencies, and source refs from an existing Markdown plan
- [`references/template-usage.md`](references/template-usage.md): repo-local bootstrap and command flow
- [`references/agent-invocation.md`](references/agent-invocation.md): tmux + Codex session launch, prompt delivery, and report markers
- [`references/supervisor-first.md`](references/supervisor-first.md): supervisor responsibilities and integration rules
- [`references/merge-repair-policy.md`](references/merge-repair-policy.md): file classes, repair routing, and merge behavior
- [`references/operator-human-gates.md`](references/operator-human-gates.md): top-top session manifest review and runtime human-gate handling
