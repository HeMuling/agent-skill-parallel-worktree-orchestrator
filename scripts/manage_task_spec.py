#!/usr/bin/env python3
"""Freeze a new versioned task spec from a proposal artifact."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spec_contract import (
    build_freeze_artifact,
    load_effective_task_spec,
    merge_task_spec,
    next_spec_version,
)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _find_task(manifest: dict, task_id: str) -> dict:
    for task in manifest.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task id: {task_id}")


def _proposal_payload(path: Path) -> dict:
    payload = _load_json(path)
    if not isinstance(payload, dict):
        raise SystemExit("Spec proposal must be a JSON object")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--proposal", required=True, type=Path)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--review-artifact-path", action="append", default=[])
    parser.add_argument("--user-confirmed", action="store_true")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    task = _find_task(manifest, args.task_id)
    task_state = state.get("tasks", {}).get(args.task_id, {})
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)

    base_spec = load_effective_task_spec(task, task_state, runtime_root)
    proposal = _proposal_payload(args.proposal)
    current_version = str(task_state.get("spec_version") or base_spec.get("spec_version") or "")
    new_version = next_spec_version(current_version)
    spec = merge_task_spec(base_spec, proposal, spec_version=new_version, spec_status="frozen")

    spec_dir = runtime_root / "specs" / args.task_id
    spec_dir.mkdir(parents=True, exist_ok=True)
    spec_path = spec_dir / f"{new_version}.json"
    freeze_path = spec_dir / f"{new_version}.freeze.json"
    if spec_path.exists() or freeze_path.exists():
        raise SystemExit(f"Refusing to overwrite existing spec artifacts for {new_version}")

    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    freeze_artifact = build_freeze_artifact(
        task,
        spec,
        spec_path,
        review_artifact_paths=args.review_artifact_path,
        user_confirmed=args.user_confirmed,
        summary=args.summary,
    )
    freeze_path.write_text(json.dumps(freeze_artifact, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "task_id": args.task_id,
                "spec_version": new_version,
                "spec_path": str(spec_path),
                "freeze_artifact_path": str(freeze_path),
                "user_confirmed": freeze_artifact["user_confirmed"],
                "confirmed_at": freeze_artifact["confirmed_at"],
                "review_artifact_paths": freeze_artifact["review_artifact_paths"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
