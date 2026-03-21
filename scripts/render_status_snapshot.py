#!/usr/bin/env python3
"""Render parallel-worktree-orchestrator status snapshots."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path


ACTIVE_STATUSES = {"running", "repair_in_progress", "resolution_in_progress"}
ATTENTION_STATUSES = {"blocked", "semantic_replay_required", "failed"}
READY_STATUSES = {"ready_to_merge"}
DONE_STATUSES = {"merged", "complete"}


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _manifest_review_state(state: dict) -> dict:
    review = dict(state.get("manifest_review") or {})
    review.setdefault("emitted", False)
    review.setdefault("resolution", "pending" if bool(state.get("manifest_review_required", True)) else "explicit_continue")
    review.setdefault("window_closed", not bool(state.get("manifest_review_required", True)))
    review.setdefault("request_json_path", str(state.get("last_manifest_review_request_json_path") or ""))
    review.setdefault("request_md_path", str(state.get("last_manifest_review_request_md_path") or ""))
    review.setdefault("fingerprint", str(state.get("last_manifest_review_request_fingerprint") or ""))
    review.setdefault("emitted_at", "")
    review.setdefault("resolved_at", str(state.get("manifest_review_completed_at") or ""))
    review.setdefault("confirmation_source", str(state.get("manifest_review_confirmation_source") or ""))
    review.setdefault("confirmation_note", str(state.get("manifest_review_confirmation_note") or ""))
    return review


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _task_items(manifest: dict, state: dict) -> list[dict]:
    state_tasks = state.get("tasks", {})
    items = []
    for task in manifest.get("tasks", []):
        task_state = state_tasks.get(task["id"], {})
        status = str(task_state.get("status") or "pending")
        items.append(
            {
                "id": task["id"],
                "semantic_name": task_state.get("semantic_name") or task.get("semantic_name", ""),
                "title": task.get("title", ""),
                "status": status,
                "spec_status": task_state.get("spec_status", "unknown"),
                "planning_stage": task_state.get("planning_stage", ""),
                "spec_version": task_state.get("spec_version", "unknown"),
                "spec_user_confirmed": bool(task_state.get("spec_user_confirmed", False)),
                "draft_spec_path": task_state.get("draft_spec_path", ""),
                "current_task_spec_path": task_state.get("current_task_spec_path", ""),
                "criteria_packet_path": task_state.get("last_criteria_packet_path", ""),
                "validation_report_path": task_state.get("last_validation_report_path", ""),
                "decision_log_path": task_state.get("decision_log_path", ""),
                "confirmation_request_json_path": task_state.get("last_confirmation_request_json_path", ""),
                "confirmation_request_md_path": task_state.get("last_confirmation_request_md_path", ""),
                "confirmation_required": bool(task_state.get("confirmation_required", False)),
                "direction_change_request_json_path": task_state.get("last_direction_change_request_json_path", ""),
                "direction_change_request_md_path": task_state.get("last_direction_change_request_md_path", ""),
                "direction_change_confirmation_required": bool(
                    task_state.get("direction_change_confirmation_required", False)
                ),
                "last_validator_outcome": task_state.get("last_validator_outcome", ""),
                "ralph_task_count": len(task.get("ralph_tasks", [])),
                "current_ralph_task": task_state.get("current_ralph_task"),
                "summary": task_state.get("summary"),
                "resolution_scope": task_state.get("resolution_scope"),
                "resolution_case_id": task_state.get("resolution_case_id"),
                "resolution_attempt_count": task_state.get("resolution_attempt_count", 0),
                "active_local_remediation": task_state.get("active_local_remediation") or {},
                "last_local_remediation_report_path": task_state.get("last_local_remediation_report_path", ""),
            }
        )
    return items


def _operator_gates(state: dict, items: list[dict]) -> list[dict]:
    gates: list[dict] = []
    review = _manifest_review_state(state)
    if bool(state.get("manifest_review_required")):
        gates.append(
            {
                "kind": "manifest_review",
                "scope": "runtime",
                "summary": "Manifest review is the current pre-runtime user checkpoint",
                "request_md_path": str(review.get("request_md_path") or ""),
                "request_json_path": str(review.get("request_json_path") or ""),
            }
        )
        if str(review.get("resolution") or "pending") == "pending":
            return gates
    for item in items:
        if item.get("confirmation_required"):
            gates.append(
                {
                    "kind": "spec_confirmation",
                    "task_id": item["id"],
                    "summary": f"Task {item['id']} waits on frozen-spec confirmation",
                    "request_md_path": item.get("confirmation_request_md_path") or "",
                    "request_json_path": item.get("confirmation_request_json_path") or "",
                }
            )
        if item.get("direction_change_confirmation_required"):
            gates.append(
                {
                    "kind": "direction_change",
                    "task_id": item["id"],
                    "summary": f"Task {item['id']} waits on direction-change confirmation",
                    "request_md_path": item.get("direction_change_request_md_path") or "",
                    "request_json_path": item.get("direction_change_request_json_path") or "",
                }
            )
    return gates


def _render_markdown(snapshot: dict) -> str:
    lines = [
        "# Status Snapshot",
        "",
        f"Generated: `{snapshot['generated_at']}`",
        f"Project: `{snapshot['project']}`",
        f"Progress: `{snapshot['completed_tasks']}/{snapshot['total_tasks']}` parent tasks done",
        "",
        "## Counts",
    ]
    for key, value in sorted(snapshot["counts"].items()):
        lines.append(f"- `{key}`: {value}")

    lines.append("")
    lines.append("## Operator Gates")
    if snapshot["operator_gates"]:
        for gate in snapshot["operator_gates"]:
            line = f"- `{gate['kind']}` {gate['summary']}"
            if gate.get("request_md_path"):
                line += f" (packet: `{gate['request_md_path']}`)"
            lines.append(line)
    else:
        lines.append("- None")

    def add_section(title: str, items: list[dict]) -> None:
        lines.append("")
        lines.append(f"## {title}")
        if not items:
            lines.append("- None")
            return
        for item in items:
            line = (
                f"- `{item['id']}` `{item.get('semantic_name') or 'unnamed'}` "
                f"`{item['status']}` {item['title']} "
                f"(spec `{item.get('spec_version') or 'unknown'}` / `{item.get('spec_status') or 'unknown'}`)"
            )
            if item.get("spec_status") == "frozen" and not item.get("spec_user_confirmed", False):
                line += " (awaiting user confirmation)"
                if item.get("confirmation_request_md_path"):
                    line += f" (packet: `{item['confirmation_request_md_path']}`)"
            if item.get("direction_change_confirmation_required"):
                line += " (awaiting direction-change confirmation)"
                if item.get("direction_change_request_md_path"):
                    line += f" (packet: `{item['direction_change_request_md_path']}`)"
            elif item.get("spec_status") in {"draft", "alignment_pending"} and item.get("draft_spec_path"):
                line += " (draft spec prepared)"
            if item.get("criteria_packet_path"):
                line += f" (criteria packet: `{item['criteria_packet_path']}`)"
            planning_stage = str(item.get("planning_stage") or "").strip()
            if planning_stage:
                line += f" (planning stage: `{planning_stage}`)"
            current = item.get("current_ralph_task")
            if current:
                line += f" (current Ralph task: `{current}`)"
            validator_outcome = str(item.get("last_validator_outcome") or "").strip()
            if validator_outcome:
                line += f" (validator: `{validator_outcome}`)"
            resolution_case_id = item.get("resolution_case_id")
            if resolution_case_id:
                line += (
                    f" (resolution `{item.get('resolution_scope') or 'execution'}`: `{resolution_case_id}`, "
                    f"attempts: `{item.get('resolution_attempt_count', 0)}`)"
                )
            local_remediation = item.get("active_local_remediation") or {}
            if isinstance(local_remediation, dict) and local_remediation.get("mode"):
                line += (
                    f" (local remediation: `{local_remediation.get('mode')}`"
                    f", id: `{local_remediation.get('remediation_id') or 'pending'}`)"
                )
                if item.get("last_local_remediation_report_path"):
                    line += f" (remediation artifact: `{item['last_local_remediation_report_path']}`)"
            lines.append(line)

    add_section("Active Tasks", snapshot["active_tasks"])
    add_section("Attention", snapshot["attention_tasks"])
    add_section("Ready To Merge", snapshot["ready_tasks"])
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--json-out", required=True, type=Path)
    parser.add_argument("--md-out", required=True, type=Path)
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    items = _task_items(manifest, state)

    counts = Counter(item["status"] for item in items)
    snapshot = {
        "generated_at": _utc_now(),
        "project": manifest.get("project", "unknown"),
        "total_tasks": len(items),
        "completed_tasks": sum(1 for item in items if item["status"] in DONE_STATUSES),
        "counts": dict(counts),
        "manifest_review_required": bool(state.get("manifest_review_required")),
        "manifest_review_completed_at": str(state.get("manifest_review_completed_at") or ""),
        "manifest_review": _manifest_review_state(state),
        "operator_gates": _operator_gates(state, items),
        "active_tasks": [item for item in items if item["status"] in ACTIVE_STATUSES],
        "attention_tasks": [item for item in items if item["status"] in ATTENTION_STATUSES],
        "ready_tasks": [item for item in items if item["status"] in READY_STATUSES],
    }

    args.json_out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    args.md_out.write_text(_render_markdown(snapshot), encoding="utf-8")
    print(
        f"Rendered status snapshot for {snapshot['project']}: "
        f"{snapshot['completed_tasks']}/{snapshot['total_tasks']} done"
    )


if __name__ == "__main__":
    main()
