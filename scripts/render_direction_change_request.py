#!/usr/bin/env python3
"""Render a direction-change confirmation request packet."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from spec_contract import load_effective_task_spec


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
    risk = task_spec.get("risk") or {}

    json_out = args.json_out or (runtime_root / "reports" / args.task_id / "direction_change_request.json")
    md_out = args.md_out or (runtime_root / "prompts" / args.task_id / "direction_change_request.md")
    confirm_command = (
        f"python3 {runtime_root / 'scripts' / 'confirm_direction_change.py'} "
        f"--manifest {args.manifest} --state {args.state} --task-id {args.task_id}"
    )

    payload = {
        "artifact_kind": "direction_change_request",
        "task_id": args.task_id,
        "title": str(task.get("title") or ""),
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "unknown"),
        "proposed_action": str(task_state.get("pending_direction_change_action") or ""),
        "proposed_source": str(task_state.get("pending_direction_change_source") or ""),
        "reason": str(task_state.get("direction_change_reason") or task_state.get("summary") or "").strip(),
        "summary": str(task_state.get("pending_direction_change_summary") or task_state.get("summary") or "").strip(),
        "spec_invalidated_reason": str(task_state.get("spec_invalidated_reason") or "").strip(),
        "pending_report_path": str(task_state.get("pending_direction_change_report_path") or "").strip(),
        "risk": {
            "risk_level": str(risk.get("risk_level") or "unknown"),
            "tripwire_sensitive": bool(risk.get("tripwire_sensitive")),
            "assessment_confidence": str(risk.get("assessment_confidence") or "unknown"),
        },
        "requested_at": _utc_now(),
        "confirm_command": confirm_command,
    }

    markdown = "\n".join(
        [
            "# Direction Change Request",
            "",
            f"- Task: `{args.task_id}` {task.get('title') or ''}".rstrip(),
            f"- Proposed action: `{payload['proposed_action'] or 'n/a'}`",
            f"- Source: `{payload['proposed_source'] or 'n/a'}`",
            f"- Spec version: `{payload['spec_version']}`",
            f"- Spec status: `{payload['spec_status']}`",
            f"- Risk level: `{payload['risk']['risk_level']}`",
            f"- Tripwire sensitive: `{str(payload['risk']['tripwire_sensitive']).lower()}`",
            "",
            "## Reason",
            payload["reason"] or "No direction-change reason recorded.",
            "",
            "## Summary",
            payload["summary"] or "No summary recorded.",
            "",
            "## Invalidated Reason",
            payload["spec_invalidated_reason"] or "None",
            "",
            "## Pending Report Path",
            f"`{payload['pending_report_path'] or 'n/a'}`",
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

    task_state["last_direction_change_request_json_path"] = str(json_out)
    task_state["last_direction_change_request_md_path"] = str(md_out)
    task_state["last_direction_change_request_fingerprint"] = fingerprint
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
