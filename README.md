# Parallel Worktree Orchestrator

Parallel Worktree Orchestrator is a supervisor-first Codex skill for large, multi-task builds that need more than "run several workers at once." It coordinates one worktree per parent task, serial Ralph tasks inside each worktree, dedicated repair and semantic replay channels for shared blockers, versioned frozen task specs, a four-stage planning pipeline, two explicit human gates, repo-stable role files, and a repo-local `.orchestrator/` runtime for prompts, reports, state, and cleanup.

## What This Skill Is For

- Large builds split into multiple parent tasks with real dependencies.
- Long-lived tmux-backed Codex sessions that need a supervisor to schedule, monitor, and integrate work.
- Runs where shared docs, shared infra, and task-owned code need different merge and repair policies.
- Workflows that benefit from prompt regeneration, status snapshots, retry routing, and structured cleanup.

## When Not to Use It

- A single agent can finish the job in one iterative loop.
- The work does not need separate worktrees or explicit concurrency limits.
- You do not need supervisor-owned repair, replay, or merge routing.
- A simpler repo-local script or one Codex session is enough.

## Core Model

- `supervisor`: the control plane. It owns scheduling, report consumption, routing, repo-root cleanliness, and final integration decisions.
- `parent task`: the orchestrator-visible task. Each parent task owns one dedicated worktree from start to finish.
- `versioned task spec`: the execution contract for one parent task. Worker, validator, and resolution prompts consume the current frozen spec from `.orchestrator/specs/<task-id>/vNNNN.json`.
- `plan review -> criteria alignment -> taskization draft -> taskization commit`: the upstream planning pipeline that must finish before a new frozen spec is minted for execution.
- `Ralph task`: a serial execution unit inside a parent task worktree. Each Ralph task must finish `implement -> validate -> report -> one commit` before the next one begins.
- `validator`: a functional role, not a new runtime lane. Validator prompts use the same task lane but emit `passed | inconclusive | review_failed | invalidated`.
- `repair`: a dedicated path for shared blockers that should not be patched ad hoc in the parent task branch.
- `semantic replay`: the recovery path for Class B shared infra or shared test conflicts that cannot be blindly auto-merged.
- `resolution`: the fallback channel for unresolved cases when `manual_review` is disallowed. It reuses the parent task worktree but switches session, prompt, and report mode.
- `role bundle`: every stage prompt carries `professional_role + functional_role`, repo-stable role file paths, and stage-specific expected artifacts.
- `stable artifacts`: each task maintains `.orchestrator/specs/<task-id>/task_spec.json`, `.orchestrator/reports/<task-id>/criteria_packet.json`, `.orchestrator/reports/<task-id>/validation_report.json`, and `.orchestrator/reports/<task-id>/decision_log.md`.
- `.orchestrator/`: the repo-local runtime root. It holds the manifest, runtime state, versioned specs, prompts, reports, scripts, templates, logs, and naming registry used by the control plane.

## Current Planning Flow

The current control plane treats planning as a first-class state machine:

- `draft -> plan_review`
- `alignment_pending + planning_stage='' -> criteria_alignment`
- `alignment_pending + planning_stage=taskization_draft -> taskization draft`
- `alignment_pending + planning_stage=taskization_commit -> taskization commit`
- `taskization_commit + freeze_spec -> vNNNN frozen spec`

The supervisor also enforces two explicit human gates:

- `confirmation_required`: the frozen spec cannot execute until the current freeze artifact is confirmed.
- `direction_change_confirmation_required`: invalidation, reopen-to-draft/taskization, or fresh-worktree routes cannot apply until the user confirms the direction change packet.

Risk level is not metadata only. `low | medium | high` already changes required plan-review roles and validator review dimensions, and high-risk tasks require stronger validation coverage before the supervisor will consume the result.

## Workflow Logic

```text
     ┌─────────────────────────────────────────────────────────────────────┐
     │  1. PREPARE ORCHESTRATION INPUTS                                    │
     ├─────────────────────────────────────────────────────────────────────┤
     │  · seed / derive manifest                                           │
     │  · define parent tasks + Ralphs                                     │
     │  · define file classes + policies                                   │
     └──────────────────────────────────┬──────────────────────────────────┘
                                        │
                                        ▼
     ┌─────────────────────────────────────────────────────────────────────┐
     │  2. BOOTSTRAP + VALIDATE RUNTIME                                    │
     ├─────────────────────────────────────────────────────────────────────┤
     │  · materialize .orchestrator/                                       │
     │  · validate manifest / defaults                                     │
     └──────────────────────────────────┬──────────────────────────────────┘
                                        │
                                        ▼
     ┌─────────────────────────────────────────────────────────────────────┐
     │  3. START SUPERVISOR HEARTBEAT                                      │
     ├─────────────────────────────────────────────────────────────────────┤
     │  owns:  state  ·  prompt refresh  ·  routing                        │
     │         merge  ·  snapshots  ·  cleanup                             │
     └──────────────────────────────────┬──────────────────────────────────┘
                                        │
                                        ▼
     ╔═════════════════════════════════════════════════════════════════════╗
     ║  4. PLANNING STATE MACHINE  ( per task )                            ║
     ╠═════════════════════════════════════════════════════════════════════╣
     ║                                                                     ║
     ║  ┌─ spec_status = DRAFT ─────────────────────────────────────────┐  ║
     ║  │  render / consume:  plan_review  (enforce risk-driven load)   │  ║
     ║  │  → advance_to_alignment  |  stay_draft  |  launch_resolution  │  ║
     ║  └───────────────────────────────────────────────────────────────┘  ║
     ║                                                                     ║
     ║  ┌─ spec_status = ALIGNMENT_PENDING ─────────────────────────────┐  ║
     ║  │  render / consume:  criteria_alignment                        │  ║
     ║  │  → advance_to_taskization  |  reopen_draft  |  launch_resol.  │  ║
     ║  └───────────────────────────────────────────────────────────────┘  ║
     ║                                                                     ║
     ║  ┌─ planning_stage = TASKIZATION_DRAFT ──────────────────────────┐  ║
     ║  │  render / consume:  taskization_draft                         │  ║
     ║  │  → advance_to_taskization_commit  |  reopen_alignment         │  ║
     ║  │  → stay_taskization_draft  |  launch_resolution               │  ║
     ║  └───────────────────────────────────────────────────────────────┘  ║
     ║                                                                     ║
     ║  ┌─ planning_stage = TASKIZATION_COMMIT ─────────────────────────┐  ║
     ║  │  render / consume:  taskization_commit                        │  ║
     ║  │  → freeze_spec  |  reopen_alignment  |  reopen_task._draft    │  ║
     ║  │  → stay_taskization_commit  |  launch_resolution              │  ║
     ║  └───────────────────────────────────────────────────────────────┘  ║
     ║                                                                     ║
     ╚══════════════════════════════════╦══════════════════════════════════╝
                                        ║  freeze_spec
                                        ▼
     ┌─────────────────────────────────────────────────────────────────────┐
     │  5. FREEZE + HUMAN GATE A                                           │
     ├─────────────────────────────────────────────────────────────────────┤
     │  · mint .orchestrator/specs/<task>/vNNNN.json + vNNNN.freeze.json   │
     │  · set confirmation_required = true                                 │
     │  · block until confirm_task_spec.py clears the gate                 │
     └──────────────────────────────────┬──────────────────────────────────┘
                                        │
                                  ┌─────┴──────┐
                                 NO            YES
                                  │             │
                                  ▼             ▼
                            ╌╌╌╌╌╌╌╌╌   ┌─────────────────────────────────────┐
                            ╌  SKIP ╌   │  6. EXECUTION LOOP (parent worktree)│
                            ╌╌╌╌╌╌╌╌╌   ├─────────────────────────────────────┤
                                  │     │  · ensure task session              │
                                  │     │  · prompt dispatch                  │
                                  │     │  · worker handles one Ralph / run   │
                                  │     │  · write Ralph + parent reports     │
                                  │     └──────────────────┬──────────────────┘
                                  │                        │
                                  │                        ▼
                                  │     ┌─────────────────────────────────────┐
                                  │     │  VALIDATION                         │
                                  │     ├─────────────────────────────────────┤
                                  │     │  outcomes:                          │
                                  │     │    passed  |  inconclusive          │
                                  │     │    review_failed  |  invalidated    │
                                  │     └───────────┬───────────────┬─────────┘
                                  │                 │               │
                                  │                PASS            FAIL
                                  │                 │               │
                                  │                 ▼               ▼
                                  │     ┌───────────────┐   ┌──────────────────────────────┐
                                  │     │  Commit Ralph │   │  7. REPAIR / REPLAY /        │
                                  │     │  task; advance│   │     RESOLUTION ROUTING       │
                                  │     │  next Ralph   │   ├──────────────────────────────┤
                                  │     │  or mark      │   │  local defect  → retry       │
                                  │     │  ready_to_    │   │  shared blocker → repair     │
                                  │     │  merge        │   │  class B conflict → replay   │
                                  │     └──────┬────────┘   │  structural / spec →         │
                                  │            │            │    resolution (parent wt)    │
                                  │            │            └──────────────┬───────────────┘
                                  │            │                            │
                                  │            │                   ┌────────┴────────┐
                                  │            │                  NO      Direction   YES
                                  │            │                   │      Change?     │
                                  │            │                   │                  ▼
                                  │            │                   │    ┌─────────────────────┐
                                  │            │                   │    │  8. HUMAN GATE B    │
                                  │            │                   │    ├─────────────────────┤
                                  │            │                   │    │  queue:             │
                                  │            │                   │    │  · reopen_draft     │
                                  │            │                   │    │  · reopen_taskiz.   │
                                  │            │                   │    │  · fresh_worktree   │
                                  │            │                   │    │  · resolution route │
                                  │            │                   │    │  wait for:          │
                                  │            │                   │    │  confirm_direction_ │
                                  │            │                   │    │  change.py          │
                                  │            │                   │    └──────────┬──────────┘
                                  │            │                   │               │
                                  │            │                   │        (re-plan → step 4)
                                  │            │                   │
                                  └────────────┴───────────────────┘
                                                                   │
                                                                   ▼
     ╔═════════════════════════════════════════════════════════════════════╗
     ║  9. INTEGRATION + SUPERVISOR-OWNED SURFACE                          ║
     ╠═════════════════════════════════════════════════════════════════════╣
     ║  · apply pending Class A supervisor updates                         ║
     ║  · require clean repo root                                          ║
     ║  · Class A                   →  supervisor-owned final write        ║ 
     ║  · Class B (changed-in-both) →  semantic replay  (not blind merge)  ║
     ║  · Class C                   →  normal merge path                   ║
     ╚══════════════════════════════════╦══════════════════════════════════╝
                                        │
                                  ┌─────┴──────┐
                                 NO          MERGE
                                  │        COMPLETE?
                                  │             │ YES
                                  ▼             ▼
                            ╌╌╌╌╌╌╌╌╌   ┌────────────────────┐
                            ╌ retry ╌   │  mark task merged  │
                            ╌╌╌╌╌╌╌╌╌   │  → complete        │
                                  │     └────────────────────┘
                                  └──────────┐
                                             │
                                             ▼
     ┌─────────────────────────────────────────────────────────────────────┐
     │  10. END-OF-HEARTBEAT MAINTENANCE                                   │
     ├─────────────────────────────────────────────────────────────────────┤
     │  · refresh prompts + snapshots                                      │
     │  · inspect cleanup candidates  ·  retain archived worktrees         │
     │  · continue until all tasks complete                                │
     └──────────────────────────────────┬──────────────────────────────────┘
                                        │
                                  ┌─────┴──────┐
                                 NO            YES
                            All tasks?          │
                                  │             ▼
                                  │       ╔═══════════════════╗
                           next heartbeat ║  ORCHESTRATION    ║
                            ◄──── (loop)  ║    COMPLETE  ✓    ║
                                          ╚═══════════════════╝
```

## Prerequisites

- `python3`
- `tmux`
- `codex`
- A Git-managed repository where `.orchestrator/` can live at the repo root
- Permission to create repo-local worktrees, branches, prompts, reports, and runtime state

The shipped scripts use the Python standard library only. The runtime assumes that `tmux` and `codex` are available on `PATH`.

## Repository Contents

- [`SKILL.md`](./SKILL.md): the full operating contract, escalation policy, and workflow rules.
- [`assets/`](./assets/): manifest, versioned-spec, freeze-artifact, role, and prompt templates shipped with the skill, including `plan_review`, `criteria_alignment`, `taskization_draft`, and `taskization_commit`.
- [`scripts/`](./scripts/): bootstrap, validation, rendering, lifecycle management, role selection, confirmation gating, routing, cleanup, and tmux session helpers.
- [`references/`](./references/): focused documentation for plan decomposition, runtime usage, agent invocation, merge policy, and supervisor behavior.
- [`notes/sub-designs/`](./notes/sub-designs/): implementation notes that now track both realized design and remaining gaps.

## Further Reading

- [`SKILL.md`](./SKILL.md)
- [`references/template-usage.md`](./references/template-usage.md)
- [`references/agent-invocation.md`](./references/agent-invocation.md)
- [`references/plan-to-manifest.md`](./references/plan-to-manifest.md)
- [`references/merge-repair-policy.md`](./references/merge-repair-policy.md)
- [`references/supervisor-first.md`](./references/supervisor-first.md)
