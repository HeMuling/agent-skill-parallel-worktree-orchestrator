#!/usr/bin/env python3
"""Render a task-spec confirmation request packet."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from spec_contract import load_effective_task_spec, load_freeze_artifact


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _find_task(manifest: dict, task_id: str) -> dict:
    for task in manifest.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task id: {task_id}")


def _bullet_list(items: list[str], *, empty: str = "- None") -> str:
    cleaned = [str(item).strip() for item in items if str(item).strip()]
    if not cleaned:
        return empty
    return "\n".join(f"- {item}" for item in cleaned)


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)
    task = _find_task(manifest, args.task_id)
    task_state = state.get("tasks", {}).get(args.task_id, {})
    task_spec = load_effective_task_spec(task, task_state, runtime_root)
    freeze_artifact = load_freeze_artifact(task, task_state, runtime_root)
    risk = task_spec.get("risk") or {}

    json_out = args.json_out or (runtime_root / "reports" / args.task_id / "confirmation_request.json")
    md_out = args.md_out or (runtime_root / "prompts" / args.task_id / "confirmation_request.md")
    confirm_command = (
        f"python3 {runtime_root / 'scripts' / 'confirm_task_spec.py'} "
        f"--manifest {args.manifest} --state {args.state} --task-id {args.task_id}"
    )

    payload = {
        "artifact_kind": "confirmation_request",
        "task_id": args.task_id,
        "title": str(task.get("title") or ""),
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "unknown"),
        "confirmation_reason": str(task_state.get("confirmation_reason") or "").strip(),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or ""),
        "freeze_artifact_path": str(task_state.get("last_freeze_artifact_path") or freeze_artifact.get("_path") or ""),
        "risk": {
            "risk_level": str(risk.get("risk_level") or "unknown"),
            "tripwire_sensitive": bool(risk.get("tripwire_sensitive")),
            "assessment_confidence": str(risk.get("assessment_confidence") or "unknown"),
            "risk_drivers": [str(item).strip() for item in risk.get("risk_drivers", []) if str(item).strip()],
            "required_controls": [
                str(item).strip() for item in risk.get("required_controls", []) if str(item).strip()
            ],
        },
        "acceptance_criteria": [str(item).strip() for item in task_spec.get("acceptance_criteria", []) if str(item).strip()],
        "rejection_criteria": [str(item).strip() for item in task_spec.get("rejection_criteria", []) if str(item).strip()],
        "evidence_required": [str(item).strip() for item in task_spec.get("evidence_required", []) if str(item).strip()],
        "non_goals": [str(item).strip() for item in task_spec.get("non_goals", []) if str(item).strip()],
        "assumptions": [str(item).strip() for item in task_spec.get("assumptions", []) if str(item).strip()],
        "review_artifact_paths": [
            str(item).strip() for item in freeze_artifact.get("review_artifact_paths", []) if str(item).strip()
        ],
        "freeze_summary": str(freeze_artifact.get("summary") or "").strip(),
        "requested_at": _utc_now(),
        "confirm_command": confirm_command,
    }

    markdown = "\n".join(
        [
            "# Confirmation Request",
            "",
            f"- Task: `{args.task_id}` {task.get('title') or ''}".rstrip(),
            f"- Spec version: `{payload['spec_version']}`",
            f"- Spec status: `{payload['spec_status']}`",
            f"- Reason: `{payload['confirmation_reason'] or 'initial_frozen_spec'}`",
            f"- Frozen spec path: `{payload['frozen_spec_path'] or 'n/a'}`",
            f"- Freeze artifact path: `{payload['freeze_artifact_path'] or 'n/a'}`",
            f"- Risk level: `{payload['risk']['risk_level']}`",
            f"- Tripwire sensitive: `{str(payload['risk']['tripwire_sensitive']).lower()}`",
            "",
            "## Acceptance Criteria",
            payload["acceptance_criteria"] and _bullet_list(payload["acceptance_criteria"]) or "- None",
            "",
            "## Rejection Criteria",
            payload["rejection_criteria"] and _bullet_list(payload["rejection_criteria"]) or "- None",
            "",
            "## Evidence Required",
            payload["evidence_required"] and _bullet_list(payload["evidence_required"]) or "- None",
            "",
            "## Non-Goals",
            payload["non_goals"] and _bullet_list(payload["non_goals"]) or "- None",
            "",
            "## Assumptions",
            payload["assumptions"] and _bullet_list(payload["assumptions"]) or "- None",
            "",
            "## Freeze Summary",
            payload["freeze_summary"] or "No freeze summary recorded.",
            "",
            "## Review Artifacts",
            payload["review_artifact_paths"] and _bullet_list(payload["review_artifact_paths"]) or "- None",
            "",
            "## Confirm Command",
            f"`{confirm_command}`",
            "",
        ]
    )

    json_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.parent.mkdir(parents=True, exist_ok=True)
    _write_json(json_out, payload)
    md_out.write_text(markdown, encoding="utf-8")
    fingerprint = _sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))

    task_state["last_confirmation_request_json_path"] = str(json_out)
    task_state["last_confirmation_request_md_path"] = str(md_out)
    task_state["last_confirmation_request_fingerprint"] = fingerprint
    _write_json(args.state, state)

    print(
        json.dumps(
            {
                "task_id": args.task_id,
                "json_path": str(json_out),
                "md_path": str(md_out),
                "fingerprint": fingerprint,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
