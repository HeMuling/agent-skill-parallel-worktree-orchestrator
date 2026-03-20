# Supervisor-First Notes

Read this file when you are implementing or auditing the control plane itself.

## Supervisor Responsibilities

The supervisor owns:

- dependency advancement and concurrency caps;
- runtime state and status snapshots;
- rendered prompt artifacts under `.orchestrator/prompts/`;
- the long-lived `orch-supervisor` agent session and its decision reports under `.orchestrator/reports/supervisor/`;
- repo-root integration cleanliness;
- merge, retry, repair, replay, and resolution routing;
- shared-doc final writes;
- cleanup of orphan sessions, finished worktrees, and stale repair artifacts.

Workers own implementation inside a parent task worktree. They do not own final integration.

## Parent Task vs. Ralph Task

- A **parent task** is the orchestrator-visible task with one dedicated worktree.
- A **Ralph task** is a serial subtask inside that worktree.
- Each Ralph task must end with exactly one formal commit after gates pass.
- Parent-task completion requires all Ralph tasks committed, parent-task gates satisfied, parent-task report emitted, and the worktree returned to a clean state.

## Shared-Doc Ownership

Treat shared governance files as supervisor-owned even when workers can infer what should change.

Recommended pattern:

- workers emit `supervisor_updates` with structured intent;
- supervisor applies those updates on trunk or the integration surface;
- supervisor records its own integration commit separately from worker commits.

## Status Snapshots and Notifications

Required expectations:

- refresh rendered prompts when the current Ralph task, blocker state, or supervisor notes change;
- snapshot on every meaningful state change;
- notify on task start, block, repair start, replay start, merge success, and final completion;
- avoid noisy notifications for every heartbeat tick.

## Dirty Integration Surface

If repo root is dirty:

- do not consume repair into trunk;
- do not attempt child merge;
- record a defer reason in runtime state;
- retry once the integration surface is clean.

## Manual Review Policy

- `supervisor.allow_manual_review` is the global escalation switch.
- If it is `true`, supervisor may stop a case at `manual_review`.
- If it is `false`, supervisor must route the same case into the resolution channel instead of stopping for human review.
- If resolution does not solve the unchanged case after 3 attempts, move the task to `blocked` and wait for a fingerprint change before retrying.
