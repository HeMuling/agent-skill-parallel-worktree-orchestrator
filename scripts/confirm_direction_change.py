#!/usr/bin/env python3
"""Acknowledge a pending direction change so the supervisor may apply it."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--note", default="")
    parser.add_argument("--source", default="user")
    args = parser.parse_args()

    state = _load_json(args.state)
    task_state = state.setdefault("tasks", {}).setdefault(args.task_id, {})
    confirmed_at = _utc_now()
    task_state["direction_change_confirmation_required"] = False
    task_state["direction_change_confirmed_at"] = confirmed_at
    task_state["direction_change_confirmation_source"] = str(args.source).strip() or "user"
    task_state["direction_change_confirmation_note"] = str(args.note).strip()
    if str(task_state.get("status") or "") == "blocked" and task_state.get("candidate_actions") == ["confirm_direction_change"]:
        task_state["status"] = "pending"
        task_state["candidate_actions"] = []
    args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "task_id": args.task_id,
                "pending_direction_change_action": str(task_state.get("pending_direction_change_action") or ""),
                "confirmed_at": confirmed_at,
                "confirmation_source": task_state["direction_change_confirmation_source"],
                "confirmation_note": task_state["direction_change_confirmation_note"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
