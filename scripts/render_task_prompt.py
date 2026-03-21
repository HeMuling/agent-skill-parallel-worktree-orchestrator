#!/usr/bin/env python3
"""Render a task prompt from manifest + runtime state + prior execution context."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

from role_contract import role_bundle
from spec_contract import (
    criteria_packet_path,
    current_task_spec_path,
    decision_log_path,
    find_ralph_spec,
    load_effective_task_spec,
    load_working_task_spec,
    normalize_review_checklist,
    risk_process_profile,
    validation_report_path,
)


VALID_MODES = {
    "worker",
    "validator",
    "repair",
    "semantic_replay",
    "resolution",
    "plan_review",
    "criteria_alignment",
    "taskization_draft",
    "taskization_commit",
    "taskization",
}
RESOLUTION_ATTEMPT_BUDGET = 3


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _render_template(template: str, values: dict[str, str]) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", value)
    return rendered


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _bullet_list(items: list[str], *, empty: str = "- None") -> str:
    cleaned = [item.strip() for item in items if str(item).strip()]
    if not cleaned:
        return empty
    return "\n".join(f"- {item}" for item in cleaned)


def _stringify_validation(value: object) -> str:
    if isinstance(value, list):
        return _bullet_list([str(item) for item in value], empty="- No validation output recorded")
    if isinstance(value, dict):
        return _bullet_list([f"{key}: {json.dumps(item, ensure_ascii=False)}" for key, item in value.items()])
    if isinstance(value, str) and value.strip():
        return f"- {value.strip()}"
    return "- No validation output recorded"


def _format_value(value: object, *, empty: str = "- None") -> str:
    if value is None:
        return empty
    if isinstance(value, list):
        if value and all(isinstance(item, str) for item in value):
            return _bullet_list([str(item) for item in value], empty=empty)
        if not value:
            return empty
        return f"```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```"
    if isinstance(value, dict):
        if not value:
            return empty
        return f"```json\n{json.dumps(value, ensure_ascii=False, indent=2)}\n```"
    if isinstance(value, str):
        text = value.strip()
        return text or empty
    return str(value)


def _format_review_checklist(items: object, *, level: str | None = None, empty: str = "- None") -> str:
    try:
        normalized = normalize_review_checklist(items)
    except ValueError:
        return empty
    lines = []
    for item in normalized:
        if level and item["level"] != level:
            continue
        lines.append(f"[{item['level']}] {item['item']}")
    return _bullet_list(lines, empty=empty)


def _risk(task_spec: dict) -> dict:
    risk = task_spec.get("risk")
    if isinstance(risk, dict):
        return risk
    return {}


def _find_task(manifest: dict, task_id: str) -> dict:
    for task in manifest.get("tasks", []):
        if task.get("id") == task_id:
            return task
    raise SystemExit(f"Unknown task id: {task_id}")


def _semantic_name(task: dict, task_state: dict | None = None) -> str:
    if task_state is not None:
        value = str(task_state.get("semantic_name") or "").strip()
        if value:
            return value
    return str(task.get("semantic_name") or task["id"]).strip()


def _find_manifest_ralph(task: dict, ralph_id: str) -> dict | None:
    for ralph_task in task.get("ralph_tasks", []):
        if ralph_task.get("id") == ralph_id:
            return ralph_task
    return None


def _default_task_paths(task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    semantic_name = _semantic_name(task, task_state)
    worktree_root = runtime_root / "worktrees"
    return {
        "semantic_name": semantic_name,
        "worktree": str(task_state.get("worktree") or (worktree_root / semantic_name)),
        "repair_worktree": str(task_state.get("repair_worktree") or (worktree_root / f"repair-{semantic_name}")),
        "replay_worktree": str(task_state.get("replay_worktree") or (worktree_root / f"replay-{semantic_name}")),
        "branch": str(task_state.get("branch") or semantic_name),
        "repair_branch": str(task_state.get("repair_branch") or f"repair-{semantic_name}"),
        "replay_branch": str(task_state.get("replay_branch") or f"replay-{semantic_name}"),
    }


def _current_ralph_id(task: dict, task_state: dict) -> str:
    current = str(task_state.get("current_ralph_task") or "").strip()
    if current:
        return current
    completed = set(task_state.get("completed_ralph_tasks") or [])
    for ralph_task in task.get("ralph_tasks", []):
        if ralph_task["id"] not in completed:
            return ralph_task["id"]
    return task["ralph_tasks"][-1]["id"]


def _read_report(runtime_root: Path, task_id: str, task_state: dict, current_ralph_id: str, mode: str) -> dict:
    candidates: list[Path] = []
    if mode == "validator":
        validator_report = str(task_state.get("last_validator_report_path") or "").strip()
        if validator_report:
            candidates.append(Path(validator_report))
    else:
        last_report_path = str(task_state.get("last_report_path") or "").strip()
        if last_report_path:
            candidates.append(Path(last_report_path))

    report_dir = runtime_root / "reports" / task_id
    if mode == "worker":
        candidates.append(report_dir / f"{current_ralph_id}.json")
    elif mode == "validator":
        candidates.append(report_dir / f"{current_ralph_id}.validator.json")
    elif mode == "repair":
        candidates.append(report_dir / "repair.json")
    elif mode == "plan_review":
        candidates.append(report_dir / "plan_review.json")
    elif mode == "criteria_alignment":
        candidates.append(report_dir / "criteria_alignment.json")
    elif mode == "taskization_draft":
        candidates.append(report_dir / "taskization_draft.json")
    elif mode == "taskization_commit":
        candidates.append(report_dir / "taskization_commit.json")
    elif mode == "taskization":
        candidates.append(report_dir / "taskization_draft.json")
    elif mode == "resolution":
        resolution_report = str(task_state.get("last_resolution_report_path") or "").strip()
        if resolution_report:
            candidates.append(Path(resolution_report))
        candidates.append(report_dir / "resolution.json")
    else:
        candidates.append(report_dir / "semantic_replay.json")
    candidates.append(report_dir / "latest.json")
    for path in candidates:
        if path.exists():
            return _load_json(path)
    return {}


def _dependency_status(task: dict, all_tasks: dict) -> str:
    lines = []
    for dependency in task.get("dependsOn", []):
        dep_state = all_tasks.get(dependency, {})
        dep_status = str(dep_state.get("status") or "pending")
        dep_summary = str(dep_state.get("summary") or "").strip()
        line = f"{dependency}: {dep_status}"
        if dep_summary:
            line += f" ({dep_summary})"
        lines.append(line)
    return _bullet_list(lines)


def _completed_ralph_tasks(task_state: dict) -> str:
    completed = task_state.get("completed_ralph_tasks") or []
    commit_map = task_state.get("ralph_commits") or {}
    lines = []
    for ralph_id in completed:
        commit_id = str(commit_map.get(ralph_id) or "").strip()
        line = ralph_id
        if commit_id:
            line += f" -> {commit_id}"
        lines.append(line)
    return _bullet_list(lines, empty="- No Ralph tasks committed yet")


def _background_context(
    manifest: dict,
    task: dict,
    ralph_task: dict | None,
    runtime_root: Path,
) -> str:
    sections = []
    task_context = task.get("context") or []
    if task_context:
        sections.append("Parent-task context:\n" + _bullet_list([str(item) for item in task_context]))
    if ralph_task is not None:
        ralph_context = ralph_task.get("context") or []
        if ralph_context:
            sections.append("Current Ralph-task context:\n" + _bullet_list([str(item) for item in ralph_context]))

    project_background = _read_text(runtime_root / "context" / "project_background.md")
    if project_background:
        sections.append("Runtime background file:\n" + project_background)
    else:
        manifest_background = manifest.get("background") or []
        if manifest_background:
            sections.append("Project background:\n" + _bullet_list([str(item) for item in manifest_background]))

    if not sections:
        return "No background context recorded."
    return "\n\n".join(sections)


def _supervisor_notes(runtime_root: Path, state: dict, task_state: dict) -> str:
    notes = []
    runtime_notes = _read_text(runtime_root / "context" / "supervisor_notes.md")
    if runtime_notes:
        notes.append(runtime_notes)
    task_notes = str(task_state.get("supervisor_notes") or "").strip()
    if task_notes:
        notes.append(task_notes)
    global_notes = str(state.get("supervisor_notes") or "").strip()
    if global_notes:
        notes.append(global_notes)
    return "\n\n".join(notes) if notes else "No supervisor notes recorded."


def _role_values(manifest: dict, task: dict, task_spec: dict, runtime_root: Path, mode: str) -> dict[str, str]:
    bundle = role_bundle(manifest, task, task_spec, runtime_root, mode)
    return {
        "role_bundle_label": str(bundle.get("role_bundle_label") or ""),
        "professional_role": str(bundle.get("professional_role") or ""),
        "professional_role_path": str(bundle.get("professional_role_path") or ""),
        "functional_role": str(bundle.get("functional_role") or ""),
        "functional_role_path": str(bundle.get("functional_role_path") or ""),
        "supporting_roles": _bullet_list(
            [str(item) for item in bundle.get("supporting_roles", [])],
            empty="- No supporting roles required",
        ),
        "supporting_role_paths": _bullet_list(
            [str(item) for item in bundle.get("supporting_role_paths", [])],
            empty="- No supporting role files required",
        ),
        "roles_root": str(bundle.get("roles_root") or ""),
        "expected_artifact": str(bundle.get("expected_artifact") or "report"),
        "escalation_rule": str(
            bundle.get("escalation_rule") or "Escalate when the lane cannot continue safely."
        ).strip(),
    }


def _artifact_values(task_state: dict, runtime_root: Path, task_id: str) -> dict[str, str]:
    return {
        "task_spec_path": str(task_state.get("current_task_spec_path") or current_task_spec_path(runtime_root, task_id)),
        "criteria_packet_path": str(
            task_state.get("last_criteria_packet_path") or criteria_packet_path(runtime_root, task_id)
        ),
        "validation_report_path": str(
            task_state.get("last_validation_report_path") or validation_report_path(runtime_root, task_id)
        ),
        "decision_log_path": str(task_state.get("decision_log_path") or decision_log_path(runtime_root, task_id)),
    }


def _infer_mode(task_state: dict) -> str:
    status = str(task_state.get("status") or "").strip()
    if status == "repair_in_progress":
        return "repair"
    if status == "semantic_replay_required":
        return "semantic_replay"
    if status == "resolution_in_progress":
        return "resolution"
    spec_status = str(task_state.get("spec_status") or "").strip()
    if spec_status == "draft":
        return "plan_review"
    if spec_status == "alignment_pending":
        planning_stage = str(task_state.get("planning_stage") or "").strip()
        if planning_stage == "taskization_commit":
            return "taskization_commit"
        if planning_stage in {"taskization", "taskization_draft"}:
            return "taskization_draft"
        return "criteria_alignment"
    return "worker"


def _task_spec(task: dict, task_state: dict, runtime_root: Path) -> dict:
    return load_effective_task_spec(task, task_state, runtime_root)


def _working_task_spec(task: dict, task_state: dict, runtime_root: Path) -> dict:
    return load_working_task_spec(task, task_state, runtime_root)


def _worker_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> tuple[dict[str, str], str]:
    current_ralph_id = _current_ralph_id(task, task_state)
    task_spec = _task_spec(task, task_state, runtime_root)
    ralph_task = find_ralph_spec(task_spec, current_ralph_id)
    ralph_context = _find_manifest_ralph(task, current_ralph_id)
    last_report = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "worker")
    last_validator = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "validator")
    last_attempt = task_state.get("last_attempt") or {}
    local_remediation = task_state.get("active_local_remediation") or {}
    summary = str(last_report.get("summary") or last_attempt.get("summary") or task_state.get("summary") or "").strip()
    paths = _default_task_paths(task, task_state, runtime_root)
    risk = _risk(task_spec)
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "unknown"),
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or "n/a"),
        "risk_level": str(risk.get("risk_level") or "unknown"),
        "tripwire_sensitive": str(bool(risk.get("tripwire_sensitive"))).lower(),
        "assessment_confidence": str(risk.get("assessment_confidence") or "unknown"),
        "risk_drivers": _bullet_list([str(item) for item in risk.get("risk_drivers", [])], empty="- None recorded"),
        "required_controls": _bullet_list(
            [str(item) for item in risk.get("required_controls", [])],
            empty="- None recorded",
        ),
        "parent_task_acceptance_criteria": _bullet_list([str(item) for item in task_spec.get("acceptance_criteria", [])]),
        "parent_task_rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "parent_task_evidence_required": _bullet_list([str(item) for item in task_spec.get("evidence_required", [])]),
        "parent_task_non_goals": _bullet_list([str(item) for item in task_spec.get("non_goals", [])]),
        "parent_task_assumptions": _bullet_list([str(item) for item in task_spec.get("assumptions", [])]),
        "required_review_items": _format_review_checklist(
            task_spec.get("review_checklist"),
            level="required",
            empty="- No required review items recorded",
        ),
        "advisory_review_items": _format_review_checklist(
            task_spec.get("review_checklist"),
            level="advisory",
            empty="- No advisory review items recorded",
        ),
        "remediation_policy": _format_value(
            task_spec.get("remediation_policy"),
            empty="- No remediation policy recorded",
        ),
        "ralph_task_id": current_ralph_id,
        "ralph_task_title": str(ralph_task.get("title") or ""),
        "worktree_path": paths["worktree"],
        "allowed_write_roots": _bullet_list(
            [str(item) for item in task_state.get("allowed_write_roots", [])],
            empty=f"- {paths['worktree']}",
        ),
        "background_context": _background_context(manifest, task, ralph_context, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "completed_ralph_tasks": _completed_ralph_tasks(task_state),
        "last_attempt_summary": summary or "No previous attempt summary recorded.",
        "last_validation": _stringify_validation(last_report.get("validation") or last_attempt.get("validation")),
        "last_validator_outcome": str(
            task_state.get("last_validator_outcome")
            or last_validator.get("outcome")
            or "No validator outcome recorded"
        ),
        "local_remediation_mode": str(local_remediation.get("mode") or "No active local remediation recorded."),
        "local_remediation_id": str(local_remediation.get("remediation_id") or "n/a"),
        "local_remediation_summary": str(local_remediation.get("summary") or "No active local remediation recorded."),
        "local_remediation_report_path": str(
            task_state.get("last_local_remediation_report_path") or "n/a"
        ),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
        "gates": _bullet_list([str(item) for item in ralph_task.get("gates", [])]),
        "acceptance_criteria": _bullet_list([str(item) for item in ralph_task.get("acceptance_criteria", [])]),
        "ralph_evidence_required": _bullet_list(
            [str(item) for item in ralph_task.get("evidence_required", [])],
            empty="- No Ralph-task evidence requirements recorded",
        ),
        "stop_conditions": _bullet_list(
            [str(item) for item in ralph_task.get("stop_conditions", [])],
            empty="- No stop conditions recorded",
        ),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "worker"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values, current_ralph_id


def _validator_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> tuple[dict[str, str], str]:
    current_ralph_id = _current_ralph_id(task, task_state)
    task_spec = _task_spec(task, task_state, runtime_root)
    ralph_task = find_ralph_spec(task_spec, current_ralph_id)
    ralph_context = _find_manifest_ralph(task, current_ralph_id)
    worker_report_path = runtime_root / "reports" / task["id"] / f"{current_ralph_id}.json"
    last_worker_report = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "worker")
    last_validator = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "validator")
    paths = _default_task_paths(task, task_state, runtime_root)
    risk_profile = risk_process_profile(task_spec)
    file_class_summary = {
        "class_a": manifest.get("file_classes", {}).get("class_a", []),
        "class_b": manifest.get("file_classes", {}).get("class_b", []),
        "class_c": manifest.get("file_classes", {}).get("class_c", []),
    }
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "ralph_task_id": current_ralph_id,
        "ralph_task_title": str(ralph_task.get("title") or ""),
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or "n/a"),
        "worktree_path": paths["worktree"],
        "background_context": _background_context(manifest, task, ralph_context, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "worker_report_path": str(worker_report_path),
        "worker_summary": str(last_worker_report.get("summary") or "No worker report summary recorded."),
        "worker_validation": _stringify_validation(last_worker_report.get("validation")),
        "prior_validator_summary": str(last_validator.get("summary") or "No previous validator summary recorded."),
        "effective_acceptance_criteria": _bullet_list(
            [str(item) for item in ralph_task.get("acceptance_criteria", [])]
        ),
        "required_review_items": _format_review_checklist(
            task_spec.get("review_checklist"),
            level="required",
            empty="- No required review items recorded",
        ),
        "advisory_review_items": _format_review_checklist(
            task_spec.get("review_checklist"),
            level="advisory",
            empty="- No advisory review items recorded",
        ),
        "mandatory_evidence": _bullet_list(
            [str(item) for item in task_spec.get("evidence_required", [])]
            + [str(item) for item in ralph_task.get("evidence_required", [])],
            empty="- No mandatory evidence recorded",
        ),
        "required_review_dimensions": _bullet_list(
            [str(item) for item in risk_profile.get("validator_dimensions", [])],
            empty="- No additional review dimensions required",
        ),
        "independent_validation_required": str(bool(risk_profile.get("independent_validation_required"))).lower(),
        "rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "gates": _bullet_list([str(item) for item in ralph_task.get("gates", [])]),
        "file_class_summary": _format_value(file_class_summary, empty="- No file classes recorded"),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "validator"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values, current_ralph_id


def _repair_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    current_ralph_id = _current_ralph_id(task, task_state)
    task_spec = _task_spec(task, task_state, runtime_root)
    last_report = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "repair")
    retry_context = last_report.get("retry_context") or task_state.get("retry_context") or []
    paths = _default_task_paths(task, task_state, runtime_root)
    if isinstance(retry_context, str):
        retry_items = [retry_context]
    else:
        retry_items = [str(item) for item in retry_context]
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or "n/a"),
        "repair_branch": paths["repair_branch"],
        "repair_worktree_path": paths["repair_worktree"],
        "blocker_summary": str(task_state.get("blocker_summary") or task_state.get("summary") or "No blocker summary recorded."),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "retry_context": _bullet_list(retry_items, empty="- No retry context recorded"),
        "last_attempt_summary": str(last_report.get("summary") or task_state.get("summary") or "No previous repair attempt recorded."),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "repair"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _semantic_replay_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    current_ralph_id = _current_ralph_id(task, task_state)
    task_spec = _task_spec(task, task_state, runtime_root)
    last_report = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "semantic_replay")
    retry_context = last_report.get("retry_context") or task_state.get("retry_context") or []
    paths = _default_task_paths(task, task_state, runtime_root)
    if isinstance(retry_context, str):
        retry_items = [retry_context]
    else:
        retry_items = [str(item) for item in retry_context]
    conflicted_paths = [str(item) for item in task_state.get("conflicted_paths", [])]
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or "n/a"),
        "replay_branch": paths["replay_branch"],
        "replay_worktree_path": paths["replay_worktree"],
        "conflicted_paths": _bullet_list(conflicted_paths, empty="- No conflicted paths recorded"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "retry_context": _bullet_list(retry_items, empty="- No replay context recorded"),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "semantic_replay"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _resolution_attempt_history(task_state: dict) -> str:
    attempts = task_state.get("resolution_attempts") or []
    lines = []
    for attempt in attempts:
        if not isinstance(attempt, dict):
            continue
        index = attempt.get("attempt_index")
        result = str(attempt.get("result") or "unknown").strip() or "unknown"
        summary = str(attempt.get("summary") or "").strip()
        unresolved_reason = str(attempt.get("unresolved_reason") or "").strip()
        actions = attempt.get("actions_tried") or []
        line = f"Attempt {index}: result={result}"
        if summary:
            line += f"; summary={summary}"
        if unresolved_reason:
            line += f"; unresolved_reason={unresolved_reason}"
        lines.append(line)
        if isinstance(actions, list):
            lines.extend(f"  action: {item}" for item in actions if str(item).strip())
    return _bullet_list(lines, empty="- No prior resolution attempts recorded")


def _next_resolution_attempt_index(task_state: dict) -> int:
    attempts = task_state.get("resolution_attempts") or []
    if attempts and isinstance(attempts[-1], dict):
        last_attempt = attempts[-1]
        result = str(last_attempt.get("result") or "").strip().lower()
        if result in {"", "pending", "in_progress"}:
            index = last_attempt.get("attempt_index")
            if isinstance(index, int) and index > 0:
                return index
    return int(task_state.get("resolution_attempt_count") or 0) + 1


def _resolution_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    current_ralph_id = _current_ralph_id(task, task_state)
    task_spec = _task_spec(task, task_state, runtime_root)
    last_report = _read_report(runtime_root, task["id"], task_state, current_ralph_id, "resolution")
    paths = _default_task_paths(task, task_state, runtime_root)
    conflicted_paths = [str(item) for item in task_state.get("conflicted_paths", [])]
    conflict_summary = {
        "shared_conflict_class": task_state.get("shared_conflict_class"),
        "conflicted_paths": conflicted_paths,
    }
    blocker_summary = str(
        task_state.get("blocker_summary")
        or task_state.get("summary")
        or last_report.get("summary")
        or "No unresolved-case summary recorded."
    )
    resolution_case_id = str(task_state.get("resolution_case_id") or f"{task['id']}-resolution")
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or task_spec.get("_path") or "n/a"),
        "resolution_scope": str(task_state.get("resolution_scope") or "execution"),
        "resolution_case_id": resolution_case_id,
        "resolution_case_fingerprint": str(task_state.get("resolution_case_fingerprint") or "pending-fingerprint"),
        "resolution_attempt_index": str(_next_resolution_attempt_index(task_state)),
        "resolution_attempt_budget": str(RESOLUTION_ATTEMPT_BUDGET),
        "allow_manual_review": str(bool(manifest.get("supervisor", {}).get("allow_manual_review", False))).lower(),
        "worktree_path": paths["worktree"],
        "draft_spec_path": str(runtime_root / "specs" / task["id"] / "draft.json"),
        "criteria_alignment_path": str(runtime_root / "reports" / task["id"] / "criteria_alignment.json"),
        "taskization_path": str(runtime_root / "reports" / task["id"] / "taskization_draft.json"),
        "taskization_commit_path": str(runtime_root / "reports" / task["id"] / "taskization_commit.json"),
        "plan_review_path": str(runtime_root / "reports" / task["id"] / "plan_review.json"),
        "proposed_spec_changes_path": str(runtime_root / "reports" / task["id"] / f"{resolution_case_id}.spec.json"),
        "blocker_summary": blocker_summary,
        "latest_validator_outcome": str(task_state.get("last_validator_outcome") or "unknown"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "candidate_actions": _format_value(task_state.get("candidate_actions"), empty="- No candidate actions recorded"),
        "conflict_summary": _format_value(conflict_summary, empty="- No conflict summary recorded"),
        "previous_resolution_attempts": _resolution_attempt_history(task_state),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "resolution"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _plan_review_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    task_spec = _working_task_spec(task, task_state, runtime_root)
    last_report = _read_report(runtime_root, task["id"], task_state, _current_ralph_id(task, task_state), "plan_review")
    paths = _default_task_paths(task, task_state, runtime_root)
    risk = _risk(task_spec)
    risk_profile = risk_process_profile(task_spec)
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "draft"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or "n/a"),
        "draft_spec_path": str(task_state.get("draft_spec_path") or runtime_root / "specs" / task["id"] / "draft.json"),
        "plan_review_path": str(runtime_root / "reports" / task["id"] / "plan_review.json"),
        "criteria_alignment_path": str(runtime_root / "reports" / task["id"] / "criteria_alignment.json"),
        "spec_invalidated_reason": str(task_state.get("spec_invalidated_reason") or "none"),
        "risk_level": str(risk.get("risk_level") or "unknown"),
        "tripwire_sensitive": str(bool(risk.get("tripwire_sensitive"))).lower(),
        "assessment_confidence": str(risk.get("assessment_confidence") or "unknown"),
        "review_load_label": str(risk_profile.get("review_load_label") or "unknown"),
        "required_plan_review_roles": _bullet_list(
            [str(item) for item in risk_profile.get("plan_review_roles", [])],
            empty="- No extra review roles required",
        ),
        "acceptance_criteria": _bullet_list([str(item) for item in task_spec.get("acceptance_criteria", [])]),
        "rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "evidence_required": _bullet_list([str(item) for item in task_spec.get("evidence_required", [])]),
        "non_goals": _bullet_list([str(item) for item in task_spec.get("non_goals", [])]),
        "assumptions": _bullet_list([str(item) for item in task_spec.get("assumptions", [])]),
        "review_checklist": _format_review_checklist(
            task_spec.get("review_checklist"),
            empty="- No review checklist recorded",
        ),
        "remediation_policy": _format_value(task_spec.get("remediation_policy"), empty="- No remediation policy recorded"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "prior_plan_review_summary": str(last_report.get("summary") or "No previous plan review summary recorded."),
        "prior_plan_review_findings": _bullet_list(
            [str(item) for item in last_report.get("findings", [])],
            empty="- No prior findings recorded",
        ),
        "prior_open_questions": _bullet_list(
            [str(item) for item in last_report.get("open_questions", [])],
            empty="- No prior open questions recorded",
        ),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "plan_review"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _criteria_alignment_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    task_spec = _working_task_spec(task, task_state, runtime_root)
    last_report = _read_report(runtime_root, task["id"], task_state, _current_ralph_id(task, task_state), "criteria_alignment")
    plan_review = _read_report(runtime_root, task["id"], task_state, _current_ralph_id(task, task_state), "plan_review")
    paths = _default_task_paths(task, task_state, runtime_root)
    risk = _risk(task_spec)
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "alignment_pending"),
        "frozen_spec_path": str(task_state.get("frozen_spec_path") or "n/a"),
        "draft_spec_path": str(task_state.get("draft_spec_path") or runtime_root / "specs" / task["id"] / "draft.json"),
        "plan_review_path": str(runtime_root / "reports" / task["id"] / "plan_review.json"),
        "criteria_alignment_path": str(runtime_root / "reports" / task["id"] / "criteria_alignment.json"),
        "taskization_path": str(runtime_root / "reports" / task["id"] / "taskization_draft.json"),
        "taskization_commit_path": str(runtime_root / "reports" / task["id"] / "taskization_commit.json"),
        "risk_level": str(risk.get("risk_level") or "unknown"),
        "tripwire_sensitive": str(bool(risk.get("tripwire_sensitive"))).lower(),
        "assessment_confidence": str(risk.get("assessment_confidence") or "unknown"),
        "acceptance_criteria": _bullet_list([str(item) for item in task_spec.get("acceptance_criteria", [])]),
        "rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "evidence_required": _bullet_list([str(item) for item in task_spec.get("evidence_required", [])]),
        "non_goals": _bullet_list([str(item) for item in task_spec.get("non_goals", [])]),
        "assumptions": _bullet_list([str(item) for item in task_spec.get("assumptions", [])]),
        "review_checklist": _format_review_checklist(
            task_spec.get("review_checklist"),
            empty="- No review checklist recorded",
        ),
        "remediation_policy": _format_value(task_spec.get("remediation_policy"), empty="- No remediation policy recorded"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "plan_review_summary": str(plan_review.get("summary") or "No plan review summary recorded."),
        "plan_review_findings": _bullet_list(
            [str(item) for item in plan_review.get("findings", [])],
            empty="- No plan review findings recorded",
        ),
        "prior_alignment_summary": str(last_report.get("summary") or "No previous criteria alignment summary recorded."),
        "prior_alignment_decisions": _bullet_list(
            [str(item) for item in last_report.get("decisions", [])],
            empty="- No prior criteria decisions recorded",
        ),
        "prior_open_questions": _bullet_list(
            [str(item) for item in last_report.get("open_questions", [])],
            empty="- No prior open questions recorded",
        ),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "criteria_alignment"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _ralph_task_summary(task_spec: dict) -> str:
    lines = []
    for item in task_spec.get("ralph_tasks", []):
        if not isinstance(item, dict):
            continue
        ralph_id = str(item.get("id") or "").strip()
        if not ralph_id:
            continue
        title = str(item.get("title") or "").strip()
        gates = [str(gate) for gate in item.get("gates", []) if str(gate).strip()]
        acceptance = [str(entry) for entry in item.get("acceptance_criteria", []) if str(entry).strip()]
        line = ralph_id
        if title:
            line += f": {title}"
        if gates:
            line += f" | gates={', '.join(gates)}"
        if acceptance:
            line += f" | acceptance={'; '.join(acceptance[:2])}"
        lines.append(line)
    return _bullet_list(lines, empty="- No Ralph tasks recorded")


def _taskization_draft_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    task_spec = _working_task_spec(task, task_state, runtime_root)
    last_report = _read_report(
        runtime_root,
        task["id"],
        task_state,
        _current_ralph_id(task, task_state),
        "taskization_draft",
    )
    alignment_report = _read_report(
        runtime_root,
        task["id"],
        task_state,
        _current_ralph_id(task, task_state),
        "criteria_alignment",
    )
    paths = _default_task_paths(task, task_state, runtime_root)
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "alignment_pending"),
        "draft_spec_path": str(task_state.get("draft_spec_path") or runtime_root / "specs" / task["id"] / "draft.json"),
        "criteria_alignment_path": str(runtime_root / "reports" / task["id"] / "criteria_alignment.json"),
        "taskization_path": str(runtime_root / "reports" / task["id"] / "taskization_draft.json"),
        "taskization_commit_path": str(runtime_root / "reports" / task["id"] / "taskization_commit.json"),
        "acceptance_criteria": _bullet_list([str(item) for item in task_spec.get("acceptance_criteria", [])]),
        "rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "evidence_required": _bullet_list([str(item) for item in task_spec.get("evidence_required", [])]),
        "review_checklist": _format_review_checklist(
            task_spec.get("review_checklist"),
            empty="- No review checklist recorded",
        ),
        "non_goals": _bullet_list([str(item) for item in task_spec.get("non_goals", [])]),
        "assumptions": _bullet_list([str(item) for item in task_spec.get("assumptions", [])]),
        "remediation_policy": _format_value(task_spec.get("remediation_policy"), empty="- No remediation policy recorded"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "criteria_alignment_summary": str(alignment_report.get("summary") or "No criteria alignment summary recorded."),
        "criteria_alignment_decisions": _bullet_list(
            [str(item) for item in alignment_report.get("decisions", [])],
            empty="- No criteria alignment decisions recorded",
        ),
        "ralph_task_summary": _ralph_task_summary(task_spec),
        "prior_taskization_summary": str(last_report.get("summary") or "No previous taskization summary recorded."),
        "prior_taskization_decisions": _bullet_list(
            [str(item) for item in last_report.get("taskization_decisions", [])],
            empty="- No prior taskization decisions recorded",
        ),
        "prior_open_questions": _bullet_list(
            [str(item) for item in last_report.get("open_questions", [])],
            empty="- No prior open questions recorded",
        ),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "taskization_draft"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _taskization_commit_values(manifest: dict, task: dict, task_state: dict, runtime_root: Path) -> dict[str, str]:
    task_spec = _working_task_spec(task, task_state, runtime_root)
    commit_report = _read_report(
        runtime_root,
        task["id"],
        task_state,
        _current_ralph_id(task, task_state),
        "taskization_commit",
    )
    draft_report = _read_report(
        runtime_root,
        task["id"],
        task_state,
        _current_ralph_id(task, task_state),
        "taskization_draft",
    )
    alignment_report = _read_report(
        runtime_root,
        task["id"],
        task_state,
        _current_ralph_id(task, task_state),
        "criteria_alignment",
    )
    paths = _default_task_paths(task, task_state, runtime_root)
    values = {
        "project": str(manifest.get("project") or ""),
        "parent_task_id": task["id"],
        "parent_task_title": str(task.get("title") or ""),
        "parent_task_semantic_name": paths["semantic_name"],
        "spec_version": str(task_state.get("spec_version") or task_spec.get("spec_version") or "unknown"),
        "spec_status": str(task_state.get("spec_status") or task_spec.get("spec_status") or "alignment_pending"),
        "draft_spec_path": str(task_state.get("draft_spec_path") or runtime_root / "specs" / task["id"] / "draft.json"),
        "criteria_alignment_path": str(runtime_root / "reports" / task["id"] / "criteria_alignment.json"),
        "taskization_draft_path": str(runtime_root / "reports" / task["id"] / "taskization_draft.json"),
        "taskization_commit_path": str(runtime_root / "reports" / task["id"] / "taskization_commit.json"),
        "acceptance_criteria": _bullet_list([str(item) for item in task_spec.get("acceptance_criteria", [])]),
        "rejection_criteria": _bullet_list([str(item) for item in task_spec.get("rejection_criteria", [])]),
        "evidence_required": _bullet_list([str(item) for item in task_spec.get("evidence_required", [])]),
        "review_checklist": _format_review_checklist(
            task_spec.get("review_checklist"),
            empty="- No review checklist recorded",
        ),
        "non_goals": _bullet_list([str(item) for item in task_spec.get("non_goals", [])]),
        "assumptions": _bullet_list([str(item) for item in task_spec.get("assumptions", [])]),
        "remediation_policy": _format_value(task_spec.get("remediation_policy"), empty="- No remediation policy recorded"),
        "background_context": _background_context(manifest, task, None, runtime_root),
        "dependency_status": _dependency_status(task, task_state.get("_all_tasks", {})),
        "criteria_alignment_summary": str(alignment_report.get("summary") or "No criteria alignment summary recorded."),
        "criteria_alignment_decisions": _bullet_list(
            [str(item) for item in alignment_report.get("decisions", [])],
            empty="- No criteria alignment decisions recorded",
        ),
        "taskization_draft_summary": str(draft_report.get("summary") or "No taskization draft summary recorded."),
        "taskization_draft_decisions": _bullet_list(
            [str(item) for item in draft_report.get("taskization_decisions", [])],
            empty="- No taskization draft decisions recorded",
        ),
        "prior_commit_summary": str(commit_report.get("summary") or "No previous taskization commit summary recorded."),
        "prior_commit_decisions": _bullet_list(
            [str(item) for item in commit_report.get("taskization_decisions", [])],
            empty="- No prior taskization commit decisions recorded",
        ),
        "prior_open_questions": _bullet_list(
            [str(item) for item in (commit_report.get("open_questions") or draft_report.get("open_questions") or [])],
            empty="- No prior open questions recorded",
        ),
        "supervisor_notes": _supervisor_notes(runtime_root, task_state.get("_state", {}), task_state),
    }
    values.update(_role_values(manifest, task, task_spec, runtime_root, "taskization_commit"))
    values.update(_artifact_values(task_state, runtime_root, task["id"]))
    return values


def _template_path(runtime_root: Path, mode: str, explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    mapping = {
        "worker": "worker_prompt.md.tmpl",
        "validator": "validator_prompt.md.tmpl",
        "repair": "repair_prompt.md.tmpl",
        "semantic_replay": "semantic_replay_prompt.md.tmpl",
        "resolution": "resolution_prompt.md.tmpl",
        "plan_review": "plan_review_prompt.md.tmpl",
        "criteria_alignment": "criteria_alignment_prompt.md.tmpl",
        "taskization": "taskization_prompt.md.tmpl",
        "taskization_draft": "taskization_prompt.md.tmpl",
        "taskization_commit": "taskization_commit_prompt.md.tmpl",
    }
    return runtime_root / "templates" / mapping[mode]


def _output_path(runtime_root: Path, task_id: str, mode: str, current_ralph_id: str | None, explicit: Path | None) -> Path:
    if explicit is not None:
        return explicit
    task_dir = runtime_root / "prompts" / task_id
    if mode == "worker" and current_ralph_id:
        return task_dir / f"{current_ralph_id}.md"
    if mode == "validator" and current_ralph_id:
        return task_dir / f"{current_ralph_id}.validator.md"
    if mode == "repair":
        return task_dir / "repair.md"
    if mode == "resolution":
        return task_dir / "resolution.md"
    if mode == "plan_review":
        return task_dir / "plan_review.md"
    if mode == "criteria_alignment":
        return task_dir / "criteria_alignment.md"
    if mode == "taskization":
        return task_dir / "taskization_draft.md"
    if mode == "taskization_draft":
        return task_dir / "taskization_draft.md"
    if mode == "taskization_commit":
        return task_dir / "taskization_commit.md"
    return task_dir / "semantic_replay.md"


def _report_path(runtime_root: Path, task_id: str, mode: str, current_ralph_id: str | None) -> Path:
    report_dir = runtime_root / "reports" / task_id
    if mode == "worker" and current_ralph_id:
        return report_dir / f"{current_ralph_id}.json"
    if mode == "validator" and current_ralph_id:
        return report_dir / f"{current_ralph_id}.validator.json"
    if mode == "repair":
        return report_dir / "repair.json"
    if mode == "resolution":
        return report_dir / "resolution.json"
    if mode == "plan_review":
        return report_dir / "plan_review.json"
    if mode == "criteria_alignment":
        return report_dir / "criteria_alignment.json"
    if mode == "taskization":
        return report_dir / "taskization_draft.json"
    if mode == "taskization_draft":
        return report_dir / "taskization_draft.json"
    if mode == "taskization_commit":
        return report_dir / "taskization_commit.json"
    return report_dir / "semantic_replay.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--mode", choices=sorted(VALID_MODES))
    parser.add_argument("--template", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--update-state", action="store_true")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)
    task = _find_task(manifest, args.task_id)
    task_state = dict(state.get("tasks", {}).get(args.task_id, {}))
    task_state["_state"] = state
    task_state["_all_tasks"] = state.get("tasks", {})
    mode = args.mode or _infer_mode(task_state)

    current_ralph_id: str | None = None
    if mode == "worker":
        values, current_ralph_id = _worker_values(manifest, task, task_state, runtime_root)
    elif mode == "validator":
        values, current_ralph_id = _validator_values(manifest, task, task_state, runtime_root)
    elif mode == "repair":
        values = _repair_values(manifest, task, task_state, runtime_root)
    elif mode == "resolution":
        values = _resolution_values(manifest, task, task_state, runtime_root)
    elif mode == "plan_review":
        values = _plan_review_values(manifest, task, task_state, runtime_root)
    elif mode == "criteria_alignment":
        values = _criteria_alignment_values(manifest, task, task_state, runtime_root)
    elif mode == "taskization_commit":
        values = _taskization_commit_values(manifest, task, task_state, runtime_root)
    elif mode in {"taskization", "taskization_draft"}:
        values = _taskization_draft_values(manifest, task, task_state, runtime_root)
    else:
        values = _semantic_replay_values(manifest, task, task_state, runtime_root)

    report_path = _report_path(runtime_root, task["id"], mode, current_ralph_id)
    values["report_path"] = str(report_path)
    if mode == "worker":
        values["parent_report_path"] = str(runtime_root / "reports" / task["id"] / "parent.json")

    template_path = _template_path(runtime_root, mode, args.template)
    template = template_path.read_text(encoding="utf-8")
    rendered = _render_template(template, values)

    output_path = _output_path(runtime_root, task["id"], mode, current_ralph_id, args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(rendered if rendered.endswith("\n") else rendered + "\n", encoding="utf-8")

    if args.update_state:
        tasks = state.setdefault("tasks", {})
        state_task = tasks.setdefault(task["id"], {})
        state_task["current_prompt_path"] = str(output_path)
        state_task["current_prompt_mode"] = mode
        state_task["current_prompt_fingerprint"] = _sha256_text(rendered)
        args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    result = {
        "task_id": task["id"],
        "mode": mode,
        "current_ralph_task": current_ralph_id,
        "template": str(template_path),
        "output": str(output_path),
        "report_path": str(report_path),
        "prompt_fingerprint": _sha256_text(rendered),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
