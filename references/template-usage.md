# Template Usage

Use this reference when you want to bootstrap a run from the built-in `assets/` and `scripts/`.

## Standard Flow

1. Create a seed manifest from [`assets/manifest.template.json`](../assets/manifest.template.json) at `<repo>/.orchestrator/manifest.json`.
   - if the manifest comes from an existing Markdown plan, derive parent tasks, `ralph_tasks`, `dependsOn`, and source refs with [`plan-to-manifest.md`](plan-to-manifest.md);
   - fill `base_branch`, task `semantic_name`, task structure, policies, context, and task-spec seed fields before bootstrap;
   - if `base_branch` is missing, ask the user; there is no default;
   - if `model`, `reasoning_effort`, `supervisor.max_parallel_tasks`, or `supervisor.allow_manual_review` are missing, ask the user only for the missing values;
   - if the user does not answer, write these defaults into the seed manifest:
     - `model = gpt-5.4`
     - `reasoning_effort = xhigh`
     - `supervisor.max_parallel_tasks = 6`
     - `supervisor.allow_manual_review = false`
2. Validate the seed manifest before bootstrap:

   ```bash
   python scripts/validate_manifest.py /path/to/repo/.orchestrator/manifest.json
   ```

3. Bootstrap the repo-local runtime from the validated seed manifest:

   ```bash
   python scripts/bootstrap_runtime.py --manifest /path/to/repo/.orchestrator/manifest.json
   ```

   Bootstrap also materializes an initial `v0001` frozen spec and matching freeze artifact for each task under:

   - `/path/to/repo/.orchestrator/specs/<task-id>/v0001.json`
   - `/path/to/repo/.orchestrator/specs/<task-id>/v0001.freeze.json`

4. Render and resolve the local `manifest_review` before the first real worker launch:

   ```bash
   python /path/to/repo/.orchestrator/scripts/render_manifest_review.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json
   ```

   After review, if `.orchestrator/manifest.json` changed, validate it again with:

   ```bash
   python /path/to/repo/.orchestrator/scripts/validate_manifest.py \
     /path/to/repo/.orchestrator/manifest.json
   ```

   Read [`operator-human-gates.md`](operator-human-gates.md) for the top-top
   session protocol.

5. Render the current prompt for the active task:

   ```bash
   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1
   ```

   When you want an explicit validator turn, render it with:

   ```bash
   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1 \
     --mode validator
   ```

   When a task is in upstream spec work instead of execution, render the
   first-class stage prompts with:

   ```bash
   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1 \
     --mode plan_review

   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1 \
     --mode criteria_alignment

   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1 \
     --mode taskization_draft

   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1 \
     --mode taskization_commit
   ```

6. Launch workers from the materialized local runtime. Do not keep running the long-lived workflow from the original skill path. Use [`references/agent-invocation.md`](agent-invocation.md) for the standard `tmux + codex` launch and prompt-injection contract.
7. On a block:
   - gather conflicted paths from `git merge-tree`, `git diff`, or an existing report;
   - validate worker / parent / validator / repair / replay / resolution / supervisor JSON with `.orchestrator/scripts/validate_report.py` before consuming it into runtime state;
   - if workers returned `supervisor_updates`, apply them with `.orchestrator/scripts/apply_supervisor_updates.py` before merge;
   - classify them with `.orchestrator/scripts/classify_merge_conflicts.py`;
   - route the next action with `.orchestrator/scripts/route_repair.py`.
   - if conflict classification or supervisor routing would become `manual_review` while `supervisor.allow_manual_review=false`, render and launch a resolution prompt instead.
   - if a spec-scoped resolution should not freeze immediately, let it return `recommended_route = reopen_alignment`, `reopen_taskization`, or `reopen_draft`; the supervisor will materialize the matching upstream artifact plus `.orchestrator/specs/<task-id>/draft.json`, and keep execution blocked until the planning lifecycle moves forward again.
   - if scheduler / merge / replay routing needs AI judgment, render a supervisor decision prompt with `.orchestrator/scripts/render_supervisor_prompt.py` and send it to the `orch-supervisor` session.
8. After each heartbeat cycle, refresh prompts and snapshots:

   ```bash
   python /path/to/repo/.orchestrator/scripts/render_task_prompt.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --task-id t1

   python /path/to/repo/.orchestrator/scripts/render_status_snapshot.py \
     --manifest /path/to/repo/.orchestrator/manifest.json \
     --state /path/to/repo/.orchestrator/runtime-state.json \
     --json-out /path/to/repo/.orchestrator/status_snapshot.json \
     --md-out /path/to/repo/.orchestrator/status_snapshot.md
   ```

   Before continuing normal orchestration discussion in the top-top session,
   inspect the latest snapshot and any gate packets:

   - if `confirmation_required=true`, resolve the frozen-spec gate first;
   - if `direction_change_confirmation_required=true`, resolve the queued
     direction-change gate first.

9. When a task or repair finishes, inspect cleanup candidates:

   ```bash
   python /path/to/repo/.orchestrator/scripts/cleanup_runtime.py \
     --runtime-root /path/to/repo/.orchestrator \
     --state-file /path/to/repo/.orchestrator/runtime-state.json
   ```

10. Re-run cleanup with `--apply` only after you confirm the candidate list.

## Notes

- `bootstrap_runtime.py` materializes a repo-local runtime. It is not a manual `cp` workflow for individual Python files.
- `.orchestrator/manifest.json` is the single source of truth for `model`, `reasoning_effort`, `supervisor.max_parallel_tasks`, and `supervisor.allow_manual_review`.
- Worker and supervisor prompts should consume the current frozen spec from `.orchestrator/specs/<task-id>/vNNNN.json`, not ad hoc copies of criteria.
- Bootstrap-generated manifest task fields act as seed data for the initial frozen spec. Once the spec exists, treat the versioned spec as the execution-time authority.
- `.orchestrator/scripts/manage_task_spec.py` now owns three lifecycle operations:
- `.orchestrator/scripts/manage_task_spec.py` now owns four lifecycle operations:
  - `--mode freeze` to mint `vNNNN.json` plus `vNNNN.freeze.json`;
  - `--mode reopen_alignment` to materialize `criteria_alignment.json` and refresh `draft.json`;
  - `--mode reopen_taskization` to materialize `taskization_draft.json` and refresh `draft.json`;
  - `--mode reopen_draft` to materialize `plan_review.json` and refresh `draft.json`.
- `render_task_prompt.py` now covers upstream stage prompts too:
  - `plan_review` for `spec_status=draft`
  - `criteria_alignment` for `spec_status=alignment_pending` with no active planning stage
  - `taskization_draft` and `taskization_commit` for the two taskization phases
  - these reuse the resolution session lane, but they are distinct prompt/report modes.
- When `confirmation_required=true`, supervisor heartbeat materializes:
  - `.orchestrator/reports/<task-id>/confirmation_request.json`
  - `.orchestrator/prompts/<task-id>/confirmation_request.md`
  - both point at the current frozen spec, freeze artifact, confirmation reason, and the repo-local `confirm_task_spec.py` command.
- When `direction_change_confirmation_required=true`, supervisor heartbeat materializes:
  - `.orchestrator/reports/<task-id>/direction_change_request.json`
  - `.orchestrator/prompts/<task-id>/direction_change_request.md`
  - both point at the queued reopen/fresh-worktree action and the repo-local `confirm_direction_change.py` command.
- The minimal user-facing operator flow is documented in
  [`operator-human-gates.md`](operator-human-gates.md). Use that flow before
  inventing repo-specific notification glue.
- Bootstrap materializes runtime-local role files under `.orchestrator/orchestrator_roles` by default, or under an explicit `roles_root` override, and every rendered stage prompt now carries the resolved `professional_role + functional_role` bundle plus role file paths.
- If a task is derived from an existing Markdown plan, record `plan_source` and task / Ralph-task `source_ref` entries so the decomposition stays traceable.
- Every parent task needs a unique `semantic_name`. Bootstrap writes the local semantic-name mapping to `.orchestrator/name-registry.json`.
- `tmux_codex_session.py` is the standard helper for long-lived Codex TUI sessions. Do not re-invent `tmux send-keys` quoting by hand.
- [`assets/manifest.template.json`](../assets/manifest.template.json) is the seed file. [`assets/task_spec.template.json`](../assets/task_spec.template.json) and [`assets/spec_freeze.template.json`](../assets/spec_freeze.template.json) show the runtime-facing structure that bootstrap materializes.
- [`scripts/supervisor_loop.py.tmpl`](../scripts/supervisor_loop.py.tmpl) is the bootstrap seed for the repo-local supervisor loop. It already contains the core state machine, but repo-specific worker launch and integration policy still belong to the target repo.

## Default Safety Rules

- Keep `cleanup_runtime.py` in dry-run mode until the candidate list looks right.
- Refresh assets with `bootstrap_runtime.py --refresh-assets` when the skill changes, but avoid overwriting repo-specific template edits unless you intend to rebase them.
- Treat `manual_review` as a conditional path:
  - when allowed, stop for human review;
  - when disallowed, route to resolution and carry previous resolution attempts into the next resolution prompt.
- Resolution reuses the parent task worktree; it does not create a separate resolution worktree.
- If `route_repair.py` returns `defer`, clean the integration surface before trying to consume repair again.
- Do not bypass `validate_manifest.py`; broken manifests cause ambiguous control behavior later.
- Do not consume stale or schema-broken reports; `validate_report.py` should reject spec-version mismatches and missing required fields before they drive state transitions.
