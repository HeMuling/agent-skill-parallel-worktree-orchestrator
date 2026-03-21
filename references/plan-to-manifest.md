# Plan To Manifest

Use this reference when `.orchestrator/manifest.json` is being created from an existing Markdown implementation plan.

## Supported Input

- One existing Markdown plan document.
- Treat headings, checklists, and imperative substeps as the primary source material.
- Do not treat arbitrary prose as executable work without first classifying it.

## Step 1: Classify Plan Content

Split the plan into two buckets before creating any tasks:

- `executable work`
- `context / risks / open questions / notes`

Only `executable work` may become parent tasks or `ralph_tasks`.

`context / risks / open questions / notes` may only become:

- repo-wide `background`
- task / Ralph-task `context`
- supervisor notes

Do not turn risks, future ideas, or unresolved questions into executable tasks just because they appear in the same section as real work.

## Step 2: Derive Parent Tasks

Create a parent task only when the source section describes work that:

- can advance inside one dedicated worktree
- has a clear merge or dependency boundary
- has an observable parent-level acceptance outcome
- does not bundle unrelated delivery goals into one integration unit

Split one source section into multiple parent tasks when it spans:

- multiple merge surfaces
- multiple independent file classes
- multiple independently mergeable outcomes

Every parent task must also get one stable, unique `semantic_name`:

- use a short lowercase slug that describes the worktree's purpose
- prefer semantic labels like `api-hardening` over opaque ids
- do not include `task_id` in the slug
- the slug must stay unique across all parent tasks in the manifest

If a section lacks a clear acceptance outcome, do not create a parent task from it yet. Keep it as context until the outcome is clarified.

## Step 3: Derive Ralph Tasks

`ralph_tasks` are the parent task's serial execution units.

Create a Ralph task only when the source item can satisfy all of these:

- one formal commit
- one short closed loop: implement, validate, report, commit
- at least one programmatic gate
- one rollback boundary

Default mapping:

- checklist item or imperative substep -> candidate Ralph task
- explicit test/build/typecheck/validation instruction -> `gates`
- user-visible or subsystem-visible success statement -> `acceptance_criteria`

Merge adjacent source items into one Ralph task when a single item is too small to justify a formal commit.

Split a source item further when it would require:

- multiple formal commits
- multiple unstable sub-goals
- multiple independent rollback boundaries

If a candidate Ralph task has no validation information, add at least one programmatic gate before treating it as executable.

## Step 4: Map Plan Content Into Manifest

When a manifest is derived from a Markdown plan, record the source:

- top-level `plan_source`
- task-level `source_ref`
- Ralph-task-level `source_ref`

Use these mappings:

- top-level plan document -> `plan_source`
- source section heading path -> `source_ref.heading_path`
- checklist item text -> `source_ref.item`
- large deliverable block -> parent task `title`
- parent task purpose slug -> `semantic_name`
- explicit prerequisite relation -> `dependsOn`
- outcome statements -> `acceptance_criteria`
- hard red lines -> `rejection_criteria`
- review probes / audit checks -> `review_checklist`
- mandatory proof / evidence statements -> `evidence_required`
- explicit non-goals -> `non_goals`
- assumptions / temporary constraints -> `assumptions`
- default recovery instructions -> `remediation_policy`
- risk statements -> `risk_level`, `tripwire_sensitive`, optional `risk_drivers`, optional `required_controls`
- integration-done / clean-state conditions -> `completion_criteria`
- non-executable notes -> `context` or `background`

`source_ref.heading_path` must preserve the Markdown heading ancestry so the task can be traced back to the plan after regeneration.

Bootstrap materializes the initial frozen task spec from these manifest seed fields, then execution should read the versioned spec under `.orchestrator/specs/<task-id>/vNNNN.json`.

## Step 5: Derive Dependencies

Write `dependsOn` from the plan only when the dependency is real.

Dependency order is:

- explicit prerequisite / depends-on / before-after statements first
- otherwise, only true artifact dependency

Document order alone is not enough to create a dependency edge.

If two sections are listed in sequence but can proceed in parallel in separate worktrees, do not force `dependsOn`.

## Short Example

Given this source fragment:

```md
## Phase 2: API Hardening

- Add request validation middleware
- Add contract tests for invalid payloads

Risk: external provider may throttle retries
```

Map it like this:

- `Phase 2: API Hardening` -> parent task
- `Add request validation middleware` -> Ralph task
- `Add contract tests for invalid payloads` -> Ralph task, or merge with the first Ralph task if both belong to one commit boundary
- `Risk: external provider may throttle retries` -> task `context` or repo `background`, not an executable task
