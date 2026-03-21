#!/usr/bin/env python3
"""Manage draft, alignment, and frozen task-spec artifacts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spec_contract import (
    build_criteria_alignment_artifact,
    build_freeze_artifact,
    build_plan_review_artifact,
    build_taskization_artifact,
    criteria_alignment_artifact_path,
    current_task_spec_path,
    draft_spec_path,
    load_working_task_spec,
    merge_task_spec,
    next_spec_version,
    plan_review_artifact_path,
    taskization_draft_artifact_path,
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


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _clean_strings(items: list[object]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
    return values


def _base_context(args: argparse.Namespace) -> tuple[dict, dict, dict, dict, Path]:
    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    task = _find_task(manifest, args.task_id)
    task_state = state.get("tasks", {}).get(args.task_id, {})
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)
    return manifest, state, task, task_state, runtime_root


def _review_artifact_paths(args: argparse.Namespace) -> list[str]:
    return _clean_strings(list(args.review_artifact_path or []))


def _open_questions(args: argparse.Namespace) -> list[str]:
    return _clean_strings(list(args.open_question or []))


def _proposal(args: argparse.Namespace) -> dict:
    if args.proposal is None:
        return {}
    return _proposal_payload(args.proposal)


def _freeze(args: argparse.Namespace) -> dict:
    manifest, state, task, task_state, runtime_root = _base_context(args)
    base_spec = load_working_task_spec(task, task_state, runtime_root)
    proposal = _proposal(args)
    current_version = str(task_state.get("spec_version") or base_spec.get("spec_version") or "")
    new_version = next_spec_version(current_version)
    spec = merge_task_spec(base_spec, proposal, spec_version=new_version, spec_status="frozen")

    spec_dir = runtime_root / "specs" / args.task_id
    spec_dir.mkdir(parents=True, exist_ok=True)
    spec_path = spec_dir / f"{new_version}.json"
    freeze_path = spec_dir / f"{new_version}.freeze.json"
    current_spec_path = current_task_spec_path(runtime_root, args.task_id)
    if spec_path.exists() or freeze_path.exists():
        raise SystemExit(f"Refusing to overwrite existing spec artifacts for {new_version}")

    _write_json(spec_path, spec)
    _write_json(current_spec_path, spec)
    freeze_artifact = build_freeze_artifact(
        task,
        spec,
        spec_path,
        review_artifact_paths=_review_artifact_paths(args),
        user_confirmed=args.user_confirmed,
        summary=args.summary,
    )
    _write_json(freeze_path, freeze_artifact)
    return {
        "task_id": args.task_id,
        "mode": "freeze",
        "spec_status": "frozen",
        "spec_version": new_version,
        "spec_path": str(spec_path),
        "task_spec_path": str(current_spec_path),
        "freeze_artifact_path": str(freeze_path),
        "user_confirmed": freeze_artifact["user_confirmed"],
        "confirmed_at": freeze_artifact["confirmed_at"],
        "review_artifact_paths": freeze_artifact["review_artifact_paths"],
    }


def _reopen(args: argparse.Namespace, *, target_status: str, stage: str) -> dict:
    manifest, state, task, task_state, runtime_root = _base_context(args)
    base_spec = load_working_task_spec(task, task_state, runtime_root)
    base_spec_version = str(task_state.get("spec_version") or base_spec.get("spec_version") or "")
    draft_spec = merge_task_spec(
        base_spec,
        _proposal(args),
        spec_version=base_spec_version,
        spec_status=target_status,
    )

    draft_path = draft_spec_path(runtime_root, args.task_id)
    current_spec_path = current_task_spec_path(runtime_root, args.task_id)
    _write_json(draft_path, draft_spec)
    _write_json(current_spec_path, draft_spec)

    if stage == "criteria_alignment":
        artifact_path = criteria_alignment_artifact_path(runtime_root, args.task_id)
        artifact = build_criteria_alignment_artifact(
            task,
            draft_spec,
            draft_path,
            base_spec_version=base_spec_version,
            summary=args.summary,
            source_artifact_paths=_review_artifact_paths(args),
            open_questions=_open_questions(args),
        )
    elif stage == "taskization":
        artifact_path = taskization_draft_artifact_path(runtime_root, args.task_id)
        artifact = build_taskization_artifact(
            task,
            draft_spec,
            draft_path,
            base_spec_version=base_spec_version,
            summary=args.summary,
            source_artifact_paths=_review_artifact_paths(args),
            open_questions=_open_questions(args),
        )
    else:
        artifact_path = plan_review_artifact_path(runtime_root, args.task_id)
        artifact = build_plan_review_artifact(
            task,
            draft_spec,
            draft_path,
            base_spec_version=base_spec_version,
            summary=args.summary,
            source_artifact_paths=_review_artifact_paths(args),
            invalidated_reason=args.invalidated_reason,
            open_questions=_open_questions(args),
            boundary_reconsidered=args.boundary_reconsidered,
        )
    _write_json(artifact_path, artifact)
    return {
        "task_id": args.task_id,
        "mode": args.mode,
        "spec_status": target_status,
        "spec_version": base_spec_version,
        "draft_spec_path": str(draft_path),
        "task_spec_path": str(current_spec_path),
        "artifact_path": str(artifact_path),
        "artifact_kind": artifact["artifact_kind"],
        "summary": artifact["summary"],
        "source_artifact_paths": artifact["source_artifact_paths"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--mode",
        choices=["freeze", "reopen_alignment", "reopen_taskization", "reopen_draft"],
        default="freeze",
        help="freeze a new version, reopen to criteria alignment or taskization, or reopen to draft",
    )
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--proposal", type=Path)
    parser.add_argument("--summary", required=True)
    parser.add_argument("--review-artifact-path", action="append", default=[])
    parser.add_argument("--user-confirmed", action="store_true")
    parser.add_argument("--open-question", action="append", default=[])
    parser.add_argument("--invalidated-reason", default="")
    parser.add_argument("--boundary-reconsidered", action="store_true")
    args = parser.parse_args()

    if args.mode == "freeze":
        result = _freeze(args)
    elif args.mode == "reopen_alignment":
        result = _reopen(args, target_status="alignment_pending", stage="criteria_alignment")
    elif args.mode == "reopen_taskization":
        result = _reopen(args, target_status="alignment_pending", stage="taskization")
    else:
        result = _reopen(args, target_status="draft", stage="plan_review")

    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
