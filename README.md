# Parallel Worktree Orchestrator

Parallel Worktree Orchestrator is a supervisor-first Codex skill for large, multi-task builds that need more than "run several workers at once." It coordinates one worktree per parent task, serial Ralph tasks inside each worktree, dedicated repair and semantic replay channels for shared blockers, versioned frozen task specs, and a repo-local `.orchestrator/` runtime for prompts, reports, state, and cleanup.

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
- `Ralph task`: a serial execution unit inside a parent task worktree. Each Ralph task must finish `implement -> validate -> report -> one commit` before the next one begins.
- `validator`: a functional role, not a new runtime lane. Validator prompts use the same task lane but emit `passed | inconclusive | review_failed | invalidated`.
- `repair`: a dedicated path for shared blockers that should not be patched ad hoc in the parent task branch.
- `semantic replay`: the recovery path for Class B shared infra or shared test conflicts that cannot be blindly auto-merged.
- `resolution`: the fallback channel for unresolved cases when `manual_review` is disallowed. It reuses the parent task worktree but switches session, prompt, and report mode.
- `.orchestrator/`: the repo-local runtime root. It holds the manifest, runtime state, versioned specs, prompts, reports, scripts, templates, logs, and naming registry used by the control plane.

## Workflow Logic

```text
+----------------------------------+
| 1. Prepare orchestration inputs  |
+----------------------------------+
| Seed or derive manifest:         |
| - start from template, or        |
| - map an existing Markdown plan  |
| - define parent tasks            |
| - define Ralph tasks             |
| - define file classes/policies   |
+-----------------+----------------+
                  |
                  v
+----------------------------------+
| 2. Bootstrap repo-local runtime  |
+----------------------------------+
| materialize the local runtime:   |
| .orchestrator/{scripts,templates,|
| specs,prompts,reports,state,     |
| registry}                        |
+-----------------+----------------+
                  |
                  v
+----------------------------------+
| 3. Validate manifest             |
+----------------------------------+
| check structure, defaults, and   |
| required orchestration fields    |
+-----------+----------------------+
            |
    invalid?| yes
            v
   +------------------+
   | fix manifest and |
   | validate again   |
   +--------+---------+
            |
            +------------------------------+
                                           |
                                           v
                            +-------------------------------+
                            | 4. Start supervisor loop      |
                            +-------------------------------+
                            | long-lived orch-supervisor    |
                            | heartbeat owns control plane  |
                            +---------------+---------------+
                                            |
                                            v
+-------------------------------------------------------------------+
| Supervisor heartbeat                                               |
+-------------------------------------------------------------------+
| - load manifest + runtime-state                                    |
| - refresh rendered prompts and status snapshots                    |
| - poll tmux sessions, validate reports, then consume JSON          |
| - apply supervisor-owned shared-doc updates on Class A paths       |
| - enforce dependsOn and max_parallel_tasks                         |
| - keep repo-root integration clean                                 |
| - route retry / repair / semantic replay / resolution              |
| - inspect cleanup candidates                                       |
+---------------------------+---------------------------------------+
                            |
                    runnable parent task?
                     +------+------+
                     |             |
                    no            yes
                     |             |
                     |             v
                     |   +------------------------------------------+
                     |   | 5. Launch or resume parent task          |
                     |   +------------------------------------------+
                     |   | repo-specific launch logic provisions    |
                     |   | the task worktree/branch                 |
                     |   | supervisor ensures task-<semantic_name>  |
                     |   | session exists, renders prompt, pushes   |
                     |   | prompt into the tmux Codex session       |
                     |   +-------------------+----------------------+
                     |                       |
                     |                       v
                     |   +------------------------------------------+
                     |   | 6. Worker loop in one parent worktree    |
                     |   +------------------------------------------+
                     |   | select next unfinished Ralph task        |
                     |   | implement only that Ralph task           |
                     |   | run gates and acceptance checks          |
                     |   +-------------------+----------------------+
                     |                       |
                     |                  gates pass?
                     |                   +---+---+
                     |                   |       |
                     |                  no      yes
                     |                   |       |
                     |                   v       v
                     |   +------------------+  +---------------------------+
                     |   | classify failure |  | write Ralph task report   |
                     |   | or conflict      |  | create exactly one commit |
                     |   +--------+---------+  | update parent task report |
                     |            |            +------------+--------------+
                     |            |                         |
                     |            |                 more Ralph tasks?
                     |            |                  +-----+------+
                     |            |                  |            |
                     |            |                 yes          no
                     |            |                  |            |
                     |            |                  +----loop----+
                     |            |                               |
                     |            |                               v
                     |            |                 +------------------------+
                     |            |                 | parent task becomes    |
                     |            |                 | ready_to_merge         |
                     |            |                 +-----------+------------+
                     |            |                             |
                     +------------+-----------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
| 7. Failure and conflict routing                                    |
+-------------------------------------------------------------------+
| task-local failure              -> retry in parent worktree        |
| shared blocker                  -> dedicated repair worktree       |
| Class B changed-in-both conflict-> semantic replay worktree        |
| repo root dirty                 -> defer consume / defer merge     |
| manual_review allowed           -> stop for human review           |
| manual_review disallowed        -> resolution session in parent wt |
+---------------------------+---------------------------------------+
                            |
                            v
+-------------------------------------------------------------------+
| 8. Specialized recovery channels                                   |
+-------------------------------------------------------------------+
| Repair: apply shared fix in repair worktree, then report result    |
| Replay: reapply intended behavior on a clean trunk-aligned base    |
| Resolution: stay in parent worktree, switch to resolution session, |
|             carry previous attempts and unresolved reasons forward |
+---------------------------+---------------------------------------+
                            |
                       recovered?
                     +----+-----+
                     |          |
                    no         yes
                     |          |
                     |          v
                     |  +-------------------------------------------+
                     |  | supervisor consumes recovery report,      |
                     |  | refreshes prompt/branch/state, and        |
                     |  | resumes the parent task worker loop       |
                     |  +--------------------+----------------------+
                     |                       |
                     |                       +------ back to step 6
                     |
                     v
   +---------------------------------------------------------------+
   | If the same resolution fingerprint reaches 3 attempts, move   |
   | the parent task to blocked. Reopen only after the fingerprint |
   | or supervisor inputs change.                                  |
   +---------------------------+-----------------------------------+
                               |
                               v
+-------------------------------------------------------------------+
| 9. Integration                                                     |
+-------------------------------------------------------------------+
| supervisor merges only on a clean repo root                        |
| Class A shared docs      -> supervisor-owned final write           |
| Class B shared conflicts -> semantic replay instead of blind merge |
| Class C task-owned paths -> normal parent-task merge flow          |
+---------------------------+---------------------------------------+
                            |
                       merge ok?
                     +----+-----+
                     |          |
                    no         yes
                     |          |
                     |          v
                     |  +-------------------------------------------+
                     |  | mark task merged -> complete              |
                     |  +--------------------+----------------------+
                     |                       |
                     +----------- route back to repair/replay ------+
                                             |
                                             v
+-------------------------------------------------------------------+
| 10. End-of-heartbeat maintenance                                  |
+-------------------------------------------------------------------+
| render status snapshots, notify on meaningful changes, inspect    |
| cleanup candidates, and remove stale sessions/worktrees only when |
| cleanup is safe to apply                                          |
+---------------------------+---------------------------------------+
                            |
                      all tasks complete?
                     +------+------+
                     |             |
                    no            yes
                     |             |
                     +-- next -----+----> orchestration complete
                        heartbeat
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
- [`assets/`](./assets/): manifest, versioned-spec, freeze-artifact, and prompt templates shipped with the skill, including upstream `plan_review` and `criteria_alignment` modes.
- [`scripts/`](./scripts/): bootstrap, validation, rendering, lifecycle management, routing, cleanup, and tmux session helpers.
- [`references/`](./references/): focused documentation for plan decomposition, runtime usage, agent invocation, merge policy, and supervisor behavior.

## Further Reading

- [`SKILL.md`](./SKILL.md)
- [`references/template-usage.md`](./references/template-usage.md)
- [`references/agent-invocation.md`](./references/agent-invocation.md)
- [`references/plan-to-manifest.md`](./references/plan-to-manifest.md)
- [`references/merge-repair-policy.md`](./references/merge-repair-policy.md)
- [`references/supervisor-first.md`](./references/supervisor-first.md)
