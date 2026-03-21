#!/usr/bin/env python3
"""Plan or apply runtime cleanup for parallel-worktree-orchestrator."""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path


DONE_STATUSES = {"merged", "complete", "failed"}


def _load_state(path: Path | None) -> dict:
    if path is None:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _tmux_sessions(socket_path: Path | None) -> list[str]:
    if socket_path is None:
        return []
    try:
        result = subprocess.run(
            ["tmux", "-S", str(socket_path), "list-sessions", "-F", "#{session_name}"],
            check=True,
            text=True,
            capture_output=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _collect_references(state: dict) -> tuple[set[str], set[Path], set[str]]:
    tasks = state.get("tasks", {})
    active_sessions: set[str] = set()
    active_worktrees: set[Path] = set()
    finished_worktree_ids: set[str] = set()
    supervisor_session = str(state.get("supervisor_session") or "").strip()
    if supervisor_session:
        active_sessions.add(supervisor_session)
    for task_id, task_state in tasks.items():
        session = str(task_state.get("session") or "").strip()
        repair_session = str(task_state.get("repair_session") or "").strip()
        replay_session = str(task_state.get("replay_session") or "").strip()
        resolution_session = str(task_state.get("resolution_session") or "").strip()
        if session:
            active_sessions.add(session)
        if repair_session:
            active_sessions.add(repair_session)
        if replay_session:
            active_sessions.add(replay_session)
        if resolution_session:
            active_sessions.add(resolution_session)

        worktree = str(task_state.get("worktree") or "").strip()
        repair_worktree = str(task_state.get("repair_worktree") or "").strip()
        replay_worktree = str(task_state.get("replay_worktree") or "").strip()
        if worktree:
            active_worktrees.add(Path(worktree))
        if repair_worktree:
            active_worktrees.add(Path(repair_worktree))
        if replay_worktree:
            active_worktrees.add(Path(replay_worktree))
        for entry in task_state.get("fresh_worktree_history") or []:
            if not isinstance(entry, dict):
                continue
            for key in ("archived_worktree", "archived_repair_worktree", "archived_replay_worktree"):
                archived = str(entry.get(key) or "").strip()
                if archived:
                    active_worktrees.add(Path(archived))

        if str(task_state.get("status") or "") in DONE_STATUSES:
            finished_worktree_ids.add(task_id)
    return active_sessions, active_worktrees, finished_worktree_ids


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime-root", required=True, type=Path)
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--socket-path", type=Path)
    parser.add_argument("--apply", action="store_true", help="Actually remove candidates / kill sessions")
    args = parser.parse_args()

    state = _load_state(args.state_file)
    active_sessions, active_worktrees, _ = _collect_references(state)

    worktree_root = args.runtime_root / "worktrees"

    orphan_candidates = sorted(
        [path for path in worktree_root.iterdir()] if worktree_root.exists() else [],
        key=lambda p: p.name,
    )
    orphan_candidates = [path for path in orphan_candidates if path not in active_worktrees]
    orphan_repairs = [path for path in orphan_candidates if path.name.startswith("repair-")]
    orphan_replays = [path for path in orphan_candidates if path.name.startswith("replay-")]
    orphan_worktrees = [
        path
        for path in orphan_candidates
        if path not in orphan_repairs and path not in orphan_replays
    ]

    sessions = _tmux_sessions(args.socket_path)
    orphan_sessions = [name for name in sessions if name not in active_sessions]

    result = {
        "runtime_root": str(args.runtime_root),
        "name_registry_path": str(args.runtime_root / "name-registry.json"),
        "orphan_sessions": orphan_sessions,
        "orphan_worktrees": [str(path) for path in orphan_worktrees],
        "orphan_repair_worktrees": [str(path) for path in orphan_repairs],
        "orphan_replay_worktrees": [str(path) for path in orphan_replays],
        "apply": args.apply,
    }

    if args.apply:
        for name in orphan_sessions:
            subprocess.run(["tmux", "-S", str(args.socket_path), "kill-session", "-t", name], check=False)
        for path in orphan_candidates:
            shutil.rmtree(path, ignore_errors=True)

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
