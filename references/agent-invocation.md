# Agent Invocation

Use this reference when you need the concrete `tmux + codex` contract for the orchestrator runtime.

## Session Roles

- Supervisor session: `orch-supervisor`
- Parent-task worker session: `task-<semantic_name>`
- Repair session: `repair-<semantic_name>`
- Replay session: `replay-<semantic_name>`
- Resolution session: `resolution-<semantic_name>`

Each parent task keeps one long-lived worker session. Repair and replay use separate long-lived sessions. Resolution is a fourth dedicated channel for unresolved cases that are not allowed to stop at `manual_review`, but it still reuses the parent task worktree.

## Launch Contract

The local runtime uses:

- `.orchestrator/tmux.sock`
- `codex --dangerously-bypass-approvals-and-sandbox --no-alt-screen`
- `-m <manifest.model>`
- `-c model_reasoning_effort="<manifest.reasoning_effort>"`

Use [`scripts/tmux_codex_session.py`](../scripts/tmux_codex_session.py) instead of hand-writing `tmux new-session` or `tmux send-keys` strings.

Dry-run the launch command:

```bash
python .orchestrator/scripts/tmux_codex_session.py ensure-session \
  --socket-path .orchestrator/tmux.sock \
  --session task-api-hardening \
  --cwd /path/to/worktree \
  --model gpt-5.4 \
  --reasoning-effort xhigh \
  --dry-run
```

Create the session:

```bash
python .orchestrator/scripts/tmux_codex_session.py ensure-session \
  --socket-path .orchestrator/tmux.sock \
  --session task-api-hardening \
  --cwd /path/to/worktree \
  --model gpt-5.4 \
  --reasoning-effort xhigh
```

## Prompt Delivery

- Render prompts to files first.
- Inject prompts with `load-buffer + paste-buffer`, not one-line `send-keys` quoting.

Push a rendered prompt:

```bash
python .orchestrator/scripts/tmux_codex_session.py push-prompt \
  --socket-path .orchestrator/tmux.sock \
  --session task-api-hardening \
  --prompt-file .orchestrator/prompts/t1/t1-r1.md
```

Supervisor prompts live under `.orchestrator/prompts/supervisor/`. Resolution prompts live under `.orchestrator/prompts/<task_id>/resolution.md`. The local mapping between `semantic_name` and `task_id` lives in `.orchestrator/name-registry.json`. Session / worktree naming uses `semantic_name`; prompt and report directories still use `task_id`.

## Report Contract

- Authority is JSON under `.orchestrator/reports/`.
- Worker / repair / replay / resolution sessions must print:
  - `REPORT_READY: <report_path>`
- Supervisor decisions must print:
  - `DECISION_READY: <decision_report_path>`

The control plane must treat the JSON report file as authoritative. Terminal markers are only human-visible hints.
