#!/usr/bin/env python3
"""Mark the current frozen task spec as user-confirmed."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from spec_contract import load_freeze_artifact


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _find_task(manifest: dict, task_id: str) -> dict:
    for task in manifest.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task id: {task_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--note", default="")
    parser.add_argument("--source", default="user")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)
    task = _find_task(manifest, args.task_id)
    task_state = state.setdefault("tasks", {}).setdefault(args.task_id, {})
    freeze_artifact = load_freeze_artifact(task, task_state, runtime_root)
    freeze_path = Path(str(freeze_artifact.get("_path") or ""))
    if not freeze_path.exists():
        raise SystemExit(f"Freeze artifact not found for task {args.task_id}")

    confirmed_at = _utc_now()
    freeze_artifact["user_confirmed"] = True
    freeze_artifact["confirmed_at"] = confirmed_at
    freeze_artifact["confirmation_source"] = str(args.source).strip() or "user"
    freeze_artifact["confirmation_note"] = str(args.note).strip()
    freeze_artifact.pop("_path", None)
    freeze_path.write_text(json.dumps(freeze_artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    task_state["last_freeze_artifact_path"] = str(freeze_path)
    task_state["spec_user_confirmed"] = True
    task_state["confirmation_required"] = False
    task_state["confirmation_reason"] = ""
    task_state["last_confirmation_at"] = confirmed_at
    task_state["last_confirmation_note"] = str(args.note).strip()
    if str(task_state.get("status") or "") == "blocked" and task_state.get("candidate_actions") == ["confirm_frozen_spec"]:
        task_state["status"] = "pending"
        task_state["candidate_actions"] = []
    args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "task_id": args.task_id,
                "freeze_artifact_path": str(freeze_path),
                "confirmation_request_json_path": str(task_state.get("last_confirmation_request_json_path") or ""),
                "confirmation_request_md_path": str(task_state.get("last_confirmation_request_md_path") or ""),
                "confirmed_at": confirmed_at,
                "confirmation_source": freeze_artifact["confirmation_source"],
                "confirmation_note": freeze_artifact["confirmation_note"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
