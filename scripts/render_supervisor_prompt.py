#!/usr/bin/env python3
"""Render a supervisor decision prompt for parallel-worktree-orchestrator."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spec_contract import load_effective_task_spec


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_text(path: Path | None) -> str:
    if path is None or not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _render_template(template: str, values: dict[str, str]) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", value)
    return rendered


def _bullet_list(items: list[str], *, empty: str = "- None") -> str:
    cleaned = [item.strip() for item in items if str(item).strip()]
    if not cleaned:
        return empty
    return "\n".join(f"- {item}" for item in cleaned)


def _pretty_json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)


def _find_task(manifest: dict, task_id: str | None) -> dict | None:
    if not task_id:
        return None
    for task in manifest.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task id: {task_id}")


def _read_structured(path: Path | None) -> object:
    if path is None or not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text.strip()


def _format_structured(label: str, value: object, *, empty: str) -> str:
    if value is None:
        return empty
    if isinstance(value, str):
        return value.strip() or empty
    if isinstance(value, list):
        if value and all(isinstance(item, str) for item in value):
            return _bullet_list([str(item) for item in value], empty=empty)
        return f"{label}:\n```json\n{_pretty_json(value)}\n```"
    if isinstance(value, dict):
        return f"{label}:\n```json\n{_pretty_json(value)}\n```"
    return str(value)


def _task_spec_summary(manifest: dict, task: dict | None, task_state: dict, runtime_root: Path) -> str:
    if task is None:
        return "- No task-scoped spec selected"
    task_spec = load_effective_task_spec(task, task_state, runtime_root)
    risk = task_spec.get("risk") or {}
    lines = [
        f"spec_status: {task_state.get('spec_status') or task_spec.get('spec_status') or 'unknown'}",
        f"planning_stage: {task_state.get('planning_stage') or 'none'}",
        f"spec_version: {task_state.get('spec_version') or task_spec.get('spec_version') or 'unknown'}",
        f"frozen_spec_path: {task_state.get('frozen_spec_path') or task_spec.get('_path') or 'none'}",
        f"current_task_spec_path: {task_state.get('current_task_spec_path') or 'none'}",
        f"draft_spec_path: {task_state.get('draft_spec_path') or 'none'}",
        f"plan_review_artifact: {task_state.get('last_plan_review_artifact_path') or 'none'}",
        f"criteria_alignment_artifact: {task_state.get('last_criteria_alignment_artifact_path') or 'none'}",
        f"taskization_artifact: {task_state.get('last_taskization_artifact_path') or 'none'}",
        f"criteria_packet_path: {task_state.get('last_criteria_packet_path') or 'none'}",
        f"validation_report_path: {task_state.get('last_validation_report_path') or 'none'}",
        f"decision_log_path: {task_state.get('decision_log_path') or 'none'}",
        f"spec_user_confirmed: {bool(task_state.get('spec_user_confirmed', False))}",
        f"confirmation_request_json: {task_state.get('last_confirmation_request_json_path') or 'none'}",
        f"confirmation_request_md: {task_state.get('last_confirmation_request_md_path') or 'none'}",
        f"direction_change_confirmation_required: {bool(task_state.get('direction_change_confirmation_required', False))}",
        f"direction_change_request_md: {task_state.get('last_direction_change_request_md_path') or 'none'}",
        f"spec_invalidated_reason: {task_state.get('spec_invalidated_reason') or 'none'}",
        f"risk_level: {risk.get('risk_level') or 'unknown'}",
        f"tripwire_sensitive: {bool(risk.get('tripwire_sensitive'))}",
        f"last_validator_outcome: {task_state.get('last_validator_outcome') or 'unknown'}",
    ]
    return _bullet_list(lines)


def _runtime_state_summary(state: dict, task_id: str | None) -> str:
    tasks = state.get("tasks", {})
    if task_id:
        task_state = tasks.get(task_id, {})
        lines = [
            f"task_status: {task_state.get('status', 'pending')}",
            f"planning_stage: {task_state.get('planning_stage') or 'none'}",
            f"semantic_name: {task_state.get('semantic_name') or 'none'}",
            f"current_ralph_task: {task_state.get('current_ralph_task') or 'none'}",
            f"last_report_path: {task_state.get('last_report_path') or 'none'}",
            f"last_validator_report_path: {task_state.get('last_validator_report_path') or 'none'}",
            f"resolution_scope: {task_state.get('resolution_scope') or 'execution'}",
            f"resolution_case_id: {task_state.get('resolution_case_id') or 'none'}",
            f"resolution_attempt_count: {task_state.get('resolution_attempt_count', 0)}",
            f"last_resolution_report_path: {task_state.get('last_resolution_report_path') or 'none'}",
            f"pending_direction_change_action: {task_state.get('pending_direction_change_action') or 'none'}",
        ]
        return _bullet_list(lines)
    lines = [
        f"repo_root_dirty: {state.get('repo_root_dirty', False)}",
        f"task_count: {len(tasks)}",
        f"updated_at: {state.get('updated_at', 'unknown')}",
    ]
    return _bullet_list(lines)


def _background_context(manifest: dict, runtime_root: Path, task: dict | None) -> str:
    sections = []
    if task is not None:
        task_context = task.get("context") or []
        if task_context:
            sections.append("Parent-task context:\n" + _bullet_list([str(item) for item in task_context]))

    runtime_background = _read_text(runtime_root / "context" / "project_background.md")
    if runtime_background:
        sections.append("Runtime background file:\n" + runtime_background)
    else:
        manifest_background = manifest.get("background") or []
        if manifest_background:
            sections.append("Project background:\n" + _bullet_list([str(item) for item in manifest_background]))

    if not sections:
        return "No background context recorded."
    return "\n\n".join(sections)


def _supervisor_notes(runtime_root: Path, state: dict) -> str:
    notes = []
    runtime_notes = _read_text(runtime_root / "context" / "supervisor_notes.md")
    if runtime_notes:
        notes.append(runtime_notes)
    global_notes = str(state.get("supervisor_notes") or "").strip()
    if global_notes:
        notes.append(global_notes)
    return "\n\n".join(notes) if notes else "No supervisor notes recorded."


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--decision-id", required=True)
    parser.add_argument("--task-id")
    parser.add_argument("--candidate-actions-file", type=Path)
    parser.add_argument("--conflict-summary-file", type=Path)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--update-state", action="store_true")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)
    task = _find_task(manifest, args.task_id)
    task_state = state.get("tasks", {}).get(args.task_id, {}) if args.task_id else {}

    template_path = args.template or (runtime_root / "templates" / "supervisor_prompt.md.tmpl")
    output_path = args.output or (runtime_root / "prompts" / "supervisor" / f"{args.decision_id}.md")
    decision_report_path = runtime_root / "reports" / "supervisor" / f"{args.decision_id}.json"

    candidate_actions = _read_structured(args.candidate_actions_file)
    if candidate_actions is None:
        candidate_actions = task_state.get("candidate_actions") or state.get("candidate_actions")

    conflict_summary = _read_structured(args.conflict_summary_file)
    if conflict_summary is None:
        conflict_summary = {
            "shared_conflict_class": task_state.get("shared_conflict_class"),
            "conflicted_paths": task_state.get("conflicted_paths") or [],
        }

    values = {
        "project": str(manifest.get("project") or ""),
        "decision_id": args.decision_id,
        "repo_root": str(runtime_root.parent),
        "runtime_root": str(runtime_root),
        "max_parallel_tasks": str(manifest.get("supervisor", {}).get("max_parallel_tasks", 6)),
        "allow_manual_review": str(bool(manifest.get("supervisor", {}).get("allow_manual_review", False))).lower(),
        "target_task_id": args.task_id or "global",
        "target_task_semantic_name": str(task_state.get("semantic_name") or (task.get("semantic_name") if task else "global") or "global"),
        "target_task_title": str(task.get("title") if task else "global"),
        "target_task_status": str(task_state.get("status") or "n/a"),
        "current_ralph_task": str(task_state.get("current_ralph_task") or "n/a"),
        "last_report_path": str(task_state.get("last_report_path") or "n/a"),
        "background_context": _background_context(manifest, runtime_root, task),
        "supervisor_notes": _supervisor_notes(runtime_root, state),
        "runtime_state_summary": _runtime_state_summary(state, args.task_id),
        "task_spec_summary": _task_spec_summary(manifest, task, task_state, runtime_root),
        "candidate_actions": _format_structured(
            "candidate_actions",
            candidate_actions,
            empty="- No candidate actions recorded",
        ),
        "conflict_summary": _format_structured(
            "conflict_summary",
            conflict_summary,
            empty="- No conflict summary recorded",
        ),
        "decision_report_path": str(decision_report_path),
    }

    rendered = _render_template(template_path.read_text(encoding="utf-8"), values)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    decision_report_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = rendered if rendered.endswith("\n") else rendered + "\n"
    output_path.write_text(rendered, encoding="utf-8")

    if args.update_state:
        state["last_supervisor_prompt_path"] = str(output_path)
        if args.task_id:
            tasks = state.setdefault("tasks", {})
            task_state = tasks.setdefault(args.task_id, {})
            task_state["last_decision_id"] = args.decision_id
        args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "decision_id": args.decision_id,
                "task_id": args.task_id,
                "template": str(template_path),
                "output": str(output_path),
                "decision_report_path": str(decision_report_path),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
