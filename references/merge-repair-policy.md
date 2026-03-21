# Merge and Repair Policy

Read this file when defining file classes, merge routing, or repair behavior.

## File Classes

### Class A: Shared Governance / Shared Docs

Examples:

- release summaries
- retention matrices
- shared progress plans
- governance READMEs

Rules:

- single writer at integration time: supervisor;
- parent task worktrees should not keep long-lived diffs;
- doc-only conflicts may auto-resolve in favor of trunk/supervisor.

### Class B: Shared Infra / Shared Tests

Examples:

- shared orchestrator code
- shared helper libraries
- shared integration tests
- common fixtures that define behavior contracts

Rules:

- never blindly auto-merge `changed in both`;
- route to semantic replay in a dedicated repair worktree;
- replay the intended behavior on top of current trunk, then retry.

### Class C: Task-Owned Code / Config / Outputs

Examples:

- task-local source changes
- task-specific configs
- generated outputs retained by that task
- task-local tests

Rules:

- normal merge flow is allowed;
- standard retry logic is allowed;
- still obey task-level acceptance criteria and worktree cleanliness.

## Repair Routing

Use this default routing:

- task-local failure -> local retry inside parent task worktree;
- validator `inconclusive` -> gather evidence first;
- repeated same-spec `inconclusive` -> resolution / spec resolution;
- validator `review_failed(local)` -> remediation Ralph task in the parent worktree;
- validator `review_failed(structural)` -> resolution;
- validator `invalidated` -> resolution or fresh worktree, depending on scope and provenance;
- shared blocker -> dedicated repair worktree and repair branch;
- shared infra conflict -> semantic replay;
- consumed repair result still blocked by dirty trunk -> defer consume;
- repeated same conflict after refresh -> escalate to replay or explicit policy change, not blind retry inflation.

## Repair Consumption

A repair is only done when the supervisor has:

1. read the repair report;
2. merged or replayed the necessary shared fix;
3. refreshed the parent task branch if required;
4. relaunched or resumed the blocked parent task.

Generating the report alone does not count as repair completion.

## Stale Branch / TTL Policy

Every parent task branch should have a stale-history TTL.

When exceeded:

- refresh from trunk before merge or retry;
- drop long-lived Class A drift;
- re-run conflict classification;
- if Class B still collides, route to semantic replay.

## Conflict Reduction Defaults

Prefer these defaults:

- supervisor-only integration surface;
- shared docs single-writer;
- explicit Class A/B/C policy in the manifest;
- replay instead of repeated repair for shared behavior conflicts;
- defer rather than consume on dirty integration state.

## Manual Review vs Resolution

- Unknown conflict classification is still a signal that normal automation lacks enough evidence.
- When `supervisor.allow_manual_review=true`, the supervisor may stop at `manual_review`.
- When `supervisor.allow_manual_review=false`, the same case must route to the resolution channel instead.
- Resolution continues inside the parent task worktree; it does not get a separate resolution branch or worktree.
- Resolution attempts must accumulate history and may repeat at most 3 times for the same unchanged case fingerprint.
- If the third resolution attempt still does not resolve the case, the parent task becomes `blocked`, not `failed`.
