#!/usr/bin/env python3
"""Recommend the next repair action from task state and repair status."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _load_json(path: Path | None) -> dict:
    if path is None:
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _decide(task_state: dict, repair_report: dict, *, repo_root_dirty: bool) -> tuple[str, list[str]]:
    reasons: list[str] = []
    status = str(task_state.get("status") or "")
    blocker_scope = str(task_state.get("blocker_scope") or "")
    shared_conflict_class = str(task_state.get("shared_conflict_class") or "")
    needs_shared_fix = bool(task_state.get("needs_shared_fix"))
    repair_status = str(repair_report.get("status") or "")

    if repo_root_dirty:
        reasons.append("repo root is dirty")
        return "defer", reasons

    if repair_status == "ready_to_retry":
        reasons.append("repair report is ready to consume")
        return "consume_repair", reasons

    if repair_status == "failed":
        reasons.append("repair report failed")

    if status == "semantic_replay_required" or blocker_scope == "shared_infra" or shared_conflict_class == "class_b":
        reasons.append("shared infra conflict requires semantic replay")
        return "launch_semantic_replay", reasons

    if needs_shared_fix or blocker_scope == "shared":
        reasons.append("shared blocker requires dedicated repair")
        return "launch_repair", reasons

    if status in {"blocked", "failed"}:
        reasons.append("task-local blocker can retry in parent task worktree")
        return "retry_local", reasons

    if status in {"ready_to_merge", "merged", "complete"}:
        reasons.append("no repair action required for finished task state")
        return "no_action", reasons

    reasons.append("task is still running or lacks repair signals")
    return "no_action", reasons


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Path to manifest.json")
    parser.add_argument("--task-state", required=True, type=Path, help="Path to task-state.json")
    parser.add_argument("--repair-report", type=Path, help="Optional repair report JSON")
    parser.add_argument("--repo-root-dirty", action="store_true", help="Treat repo root as dirty")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    task_state = _load_json(args.task_state)
    repair_report = _load_json(args.repair_report)

    if manifest.get("merge_policy", {}).get("task_commit_policy") != "one_commit_per_ralph_task":
        raise SystemExit("Manifest task_commit_policy must be one_commit_per_ralph_task")

    action, reasons = _decide(task_state, repair_report, repo_root_dirty=args.repo_root_dirty)
    result = {
        "next_action": action,
        "reasons": reasons,
        "task_status": task_state.get("status"),
        "repair_status": repair_report.get("status"),
        "repo_root_dirty": args.repo_root_dirty,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
