#!/usr/bin/env python3
"""Validate a parallel-worktree-orchestrator manifest."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from spec_contract import (
    ALLOWED_ASSESSMENT_CONFIDENCE,
    ALLOWED_RISK_LEVELS,
    REVIEW_LEVELS,
    normalize_review_checklist,
)


REQUIRED_TOP_LEVEL = {
    "project",
    "repo",
    "base_branch",
    "workdir",
    "supervisor",
    "file_classes",
    "merge_policy",
    "repair_policy",
    "tasks",
}
REQUIRED_FILE_CLASSES = {"class_a", "class_b", "class_c"}
OPTIONAL_TOP_LEVEL_STRING_LISTS = {"background"}
OPTIONAL_TOP_LEVEL_STRINGS = {"model", "roles_root"}
REQUIRED_PLAN_SOURCE = {"path", "format"}
REQUIRED_SOURCE_REF = {"heading_path"}
REQUIRED_MERGE_POLICY = {
    "task_commit_policy",
    "stale_branch_ttl_minutes",
    "dirty_repo_root",
    "shared_doc_resolution",
    "shared_infra_conflict",
}
REQUIRED_REPAIR_POLICY = {
    "task_local_retry_limit",
    "shared_fix_mode",
    "repair_consume_mode",
}
REQUIRED_TASK_FIELDS = {
    "id",
    "title",
    "semantic_name",
    "dependsOn",
    "acceptance_criteria",
    "rejection_criteria",
    "review_checklist",
    "evidence_required",
    "non_goals",
    "assumptions",
    "remediation_policy",
    "risk_level",
    "tripwire_sensitive",
    "completion_criteria",
    "ralph_tasks",
}
REQUIRED_RALPH_FIELDS = {
    "id",
    "title",
    "gates",
    "acceptance_criteria",
    "evidence_required",
    "stop_conditions",
}
TASK_COMMIT_POLICY = "one_commit_per_ralph_task"
DEFAULT_MODEL = "gpt-5.4"
DEFAULT_REASONING_EFFORT = "xhigh"
DEFAULT_MAX_PARALLEL_TASKS = 6
DEFAULT_ALLOW_MANUAL_REVIEW = False
ALLOWED_REASONING_EFFORTS = {"low", "medium", "high", "xhigh"}
SEMANTIC_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MANIFEST_REVIEW_FIELD_SPECS = (
    ("base_branch", "Base branch for integration and merge routing"),
    ("model", "Default agent model for the orchestration run"),
    ("reasoning_effort", "Default reasoning effort for orchestrator-owned sessions"),
    ("supervisor.max_parallel_tasks", "Maximum number of parent tasks the supervisor may run concurrently"),
    ("supervisor.allow_manual_review", "Whether manual-review actions remain available in runtime routing"),
)


def _fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def _load_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _fail(f"Manifest not found: {path}")
    except json.JSONDecodeError as exc:
        _fail(f"Invalid JSON in {path}: {exc}")
    if not isinstance(data, dict):
        _fail("Manifest root must be a JSON object")
    return data


def _require_keys(obj: dict, keys: set[str], label: str) -> None:
    missing = sorted(keys - set(obj))
    if missing:
        _fail(f"{label} missing required keys: {', '.join(missing)}")


def _require_string_list(value: object, label: str, *, allow_empty: bool = False) -> None:
    if not isinstance(value, list) or any(not isinstance(item, str) or not item for item in value):
        _fail(f"{label} must be a list of non-empty strings")
    if not allow_empty and not value:
        _fail(f"{label} must not be empty")


def _normalized_string(value: object, default: str) -> str:
    if not isinstance(value, str) or not value.strip():
        return default
    return value.strip()


def _require_non_empty_string(value: object, label: str) -> None:
    if not isinstance(value, str) or not value.strip():
        _fail(f"{label} must be a non-empty string")


def _validate_review_checklist(value: object, label: str) -> None:
    try:
        normalized = normalize_review_checklist(value)
    except ValueError as exc:
        _fail(f"{label} invalid: {exc}")
    if not normalized:
        _fail(f"{label} must not be empty")
    for index, item in enumerate(normalized, start=1):
        if item["level"] not in REVIEW_LEVELS:
            _fail(f"{label}[{index}].level must be one of {', '.join(sorted(REVIEW_LEVELS))}")


def _validate_string_map(value: object, label: str) -> None:
    if not isinstance(value, dict) or not value:
        _fail(f"{label} must be a non-empty object")
    for key, item in value.items():
        _require_non_empty_string(key, f"{label} key")
        _require_non_empty_string(item, f"{label}.{key}")


def _validate_optional_small_string_list(value: object, label: str, *, max_items: int) -> None:
    _require_string_list(value, label)
    if len(value) > max_items:
        _fail(f"{label} must contain at most {max_items} items")


def _validate_plan_source(value: object, label: str = "plan_source") -> None:
    if not isinstance(value, dict):
        _fail(f"{label} must be an object")
    _require_keys(value, REQUIRED_PLAN_SOURCE, label)
    _require_non_empty_string(value.get("path"), f"{label}.path")
    if value.get("format") != "markdown":
        _fail(f"{label}.format must be 'markdown'")


def _validate_source_ref(value: object, label: str) -> None:
    if not isinstance(value, dict):
        _fail(f"{label} must be an object")
    _require_keys(value, REQUIRED_SOURCE_REF, label)
    _require_string_list(value.get("heading_path"), f"{label}.heading_path")
    if "item" in value:
        _require_non_empty_string(value.get("item"), f"{label}.item")


def _normalize_reasoning_effort(value: object) -> str:
    normalized = _normalized_string(value, DEFAULT_REASONING_EFFORT).lower()
    if normalized not in ALLOWED_REASONING_EFFORTS:
        _fail(
            "reasoning_effort must be one of: "
            + ", ".join(sorted(ALLOWED_REASONING_EFFORTS))
        )
    return normalized


def _validate_semantic_name(value: object, label: str) -> str:
    _require_non_empty_string(value, label)
    normalized = str(value).strip()
    if not SEMANTIC_NAME_RE.fullmatch(normalized):
        _fail(
            f"{label} must be a lowercase slug using only letters, digits, and hyphens"
        )
    return normalized


def apply_manifest_defaults(manifest: dict) -> dict:
    normalized = dict(manifest)
    normalized["model"] = _normalized_string(manifest.get("model"), DEFAULT_MODEL)
    normalized["reasoning_effort"] = _normalize_reasoning_effort(manifest.get("reasoning_effort"))
    supervisor = normalized.get("supervisor")
    if isinstance(supervisor, dict):
        normalized_supervisor = dict(supervisor)
        max_parallel = normalized_supervisor.get("max_parallel_tasks")
        if max_parallel in (None, ""):
            normalized_supervisor["max_parallel_tasks"] = DEFAULT_MAX_PARALLEL_TASKS
        if "allow_manual_review" not in normalized_supervisor:
            normalized_supervisor["allow_manual_review"] = DEFAULT_ALLOW_MANUAL_REVIEW
        normalized["supervisor"] = normalized_supervisor
    return normalized


def _lookup_field(payload: dict, dotted_path: str) -> object:
    current: object = payload
    for part in dotted_path.split("."):
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current


def build_manifest_review_items(original_manifest: dict, normalized_manifest: dict) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for field_path, summary in MANIFEST_REVIEW_FIELD_SPECS:
        original_value = _lookup_field(original_manifest, field_path)
        current_value = _lookup_field(normalized_manifest, field_path)
        items.append(
            {
                "field_path": field_path,
                "summary": summary,
                "current_value": current_value,
                "review_reason": "defaulted" if original_value is None else "explicit",
            }
        )
    return items


def build_manifest_review_notes(manifest: dict) -> list[str]:
    notes: list[str] = []
    high_risk_tasks = [
        str(task.get("id") or "").strip()
        for task in manifest.get("tasks", [])
        if str(task.get("risk_level") or "").strip().lower() == "high"
    ]
    if high_risk_tasks:
        notes.append("High-risk tasks require extra operator attention: " + ", ".join(high_risk_tasks))
    tripwire_tasks = [
        str(task.get("id") or "").strip()
        for task in manifest.get("tasks", [])
        if bool(task.get("tripwire_sensitive"))
    ]
    if tripwire_tasks:
        notes.append("Tripwire-sensitive tasks are present: " + ", ".join(tripwire_tasks))
    return notes


def validate_manifest(path: Path) -> dict:
    manifest = _load_json(path)
    _require_keys(manifest, REQUIRED_TOP_LEVEL, "Manifest")
    manifest = apply_manifest_defaults(manifest)
    for key in ("project", "repo", "base_branch", "workdir", "model"):
        if not isinstance(manifest[key], str) or not manifest[key]:
            _fail(f"{key} must be a non-empty string")
    if not Path(manifest["workdir"]).is_absolute():
        _fail("workdir must be an absolute path")
    for key in OPTIONAL_TOP_LEVEL_STRING_LISTS:
        if key in manifest:
            _require_string_list(manifest[key], key)
    for key in OPTIONAL_TOP_LEVEL_STRINGS:
        if key in manifest and (not isinstance(manifest[key], str) or not manifest[key]):
            _fail(f"{key} must be a non-empty string")
    if "plan_source" in manifest:
        _validate_plan_source(manifest["plan_source"])

    supervisor = manifest["supervisor"]
    if not isinstance(supervisor, dict):
        _fail("supervisor must be an object")
    interval = supervisor.get("interval_seconds")
    if not isinstance(interval, int) or interval <= 0:
        _fail("supervisor.interval_seconds must be a positive integer")
    max_parallel = supervisor.get("max_parallel_tasks")
    if not isinstance(max_parallel, int) or max_parallel <= 0:
        _fail("supervisor.max_parallel_tasks must be a positive integer")
    for flag in ("status_snapshot", "notifications"):
        if flag in supervisor and not isinstance(supervisor[flag], bool):
            _fail(f"supervisor.{flag} must be a boolean")
    if not isinstance(supervisor.get("allow_manual_review"), bool):
        _fail("supervisor.allow_manual_review must be a boolean")

    file_classes = manifest["file_classes"]
    if not isinstance(file_classes, dict):
        _fail("file_classes must be an object")
    _require_keys(file_classes, REQUIRED_FILE_CLASSES, "file_classes")
    for key in sorted(REQUIRED_FILE_CLASSES):
        _require_string_list(file_classes[key], f"file_classes.{key}", allow_empty=True)

    merge_policy = manifest["merge_policy"]
    if not isinstance(merge_policy, dict):
        _fail("merge_policy must be an object")
    _require_keys(merge_policy, REQUIRED_MERGE_POLICY, "merge_policy")
    if merge_policy["task_commit_policy"] != TASK_COMMIT_POLICY:
        _fail(f"merge_policy.task_commit_policy must be {TASK_COMMIT_POLICY!r}")
    if not isinstance(merge_policy["stale_branch_ttl_minutes"], int) or merge_policy["stale_branch_ttl_minutes"] <= 0:
        _fail("merge_policy.stale_branch_ttl_minutes must be a positive integer")

    repair_policy = manifest["repair_policy"]
    if not isinstance(repair_policy, dict):
        _fail("repair_policy must be an object")
    _require_keys(repair_policy, REQUIRED_REPAIR_POLICY, "repair_policy")
    if not isinstance(repair_policy["task_local_retry_limit"], int) or repair_policy["task_local_retry_limit"] < 0:
        _fail("repair_policy.task_local_retry_limit must be a non-negative integer")

    tasks = manifest["tasks"]
    if not isinstance(tasks, list) or not tasks:
        _fail("tasks must be a non-empty list")

    task_ids: set[str] = set()
    semantic_names: set[str] = set()
    for index, task in enumerate(tasks, start=1):
        label = f"tasks[{index}]"
        if not isinstance(task, dict):
            _fail(f"{label} must be an object")
        _require_keys(task, REQUIRED_TASK_FIELDS, label)
        task_id = task["id"]
        if not isinstance(task_id, str) or not task_id:
            _fail(f"{label}.id must be a non-empty string")
        if task_id in task_ids:
            _fail(f"Duplicate task id: {task_id}")
        task_ids.add(task_id)
        if not isinstance(task["title"], str) or not task["title"]:
            _fail(f"{label}.title must be a non-empty string")
        semantic_name = _validate_semantic_name(task["semantic_name"], f"{label}.semantic_name")
        if semantic_name in semantic_names:
            _fail(f"Duplicate task semantic_name: {semantic_name}")
        semantic_names.add(semantic_name)
        _require_string_list(task["dependsOn"], f"{label}.dependsOn", allow_empty=True)
        _require_string_list(task["acceptance_criteria"], f"{label}.acceptance_criteria")
        _require_string_list(task["rejection_criteria"], f"{label}.rejection_criteria")
        _validate_review_checklist(task["review_checklist"], f"{label}.review_checklist")
        _require_string_list(task["evidence_required"], f"{label}.evidence_required")
        _require_string_list(task["non_goals"], f"{label}.non_goals")
        _require_string_list(task["assumptions"], f"{label}.assumptions")
        _validate_string_map(task["remediation_policy"], f"{label}.remediation_policy")
        risk_level = str(task["risk_level"]).strip().lower()
        if risk_level not in ALLOWED_RISK_LEVELS:
            _fail(f"{label}.risk_level must be one of: {', '.join(sorted(ALLOWED_RISK_LEVELS))}")
        if not isinstance(task["tripwire_sensitive"], bool):
            _fail(f"{label}.tripwire_sensitive must be a boolean")
        if "assessment_confidence" in task:
            confidence = str(task["assessment_confidence"]).strip().lower()
            if confidence not in ALLOWED_ASSESSMENT_CONFIDENCE:
                _fail(
                    f"{label}.assessment_confidence must be one of: "
                    + ", ".join(sorted(ALLOWED_ASSESSMENT_CONFIDENCE))
                )
        if "risk_drivers" in task:
            _validate_optional_small_string_list(task["risk_drivers"], f"{label}.risk_drivers", max_items=3)
        if "required_controls" in task:
            _validate_optional_small_string_list(task["required_controls"], f"{label}.required_controls", max_items=3)
        _require_string_list(task["completion_criteria"], f"{label}.completion_criteria")
        if "context" in task:
            _require_string_list(task["context"], f"{label}.context")
        if "source_ref" in task:
            _validate_source_ref(task["source_ref"], f"{label}.source_ref")
        if "professional_role" in task:
            _require_non_empty_string(task["professional_role"], f"{label}.professional_role")

        ralph_tasks = task["ralph_tasks"]
        if not isinstance(ralph_tasks, list) or not ralph_tasks:
            _fail(f"{label}.ralph_tasks must be a non-empty list")
        ralph_ids: set[str] = set()
        for r_index, ralph_task in enumerate(ralph_tasks, start=1):
            r_label = f"{label}.ralph_tasks[{r_index}]"
            if not isinstance(ralph_task, dict):
                _fail(f"{r_label} must be an object")
            _require_keys(ralph_task, REQUIRED_RALPH_FIELDS, r_label)
            ralph_id = ralph_task["id"]
            if not isinstance(ralph_id, str) or not ralph_id:
                _fail(f"{r_label}.id must be a non-empty string")
            if ralph_id in ralph_ids:
                _fail(f"Duplicate Ralph task id within {task_id}: {ralph_id}")
            ralph_ids.add(ralph_id)
            if not isinstance(ralph_task["title"], str) or not ralph_task["title"]:
                _fail(f"{r_label}.title must be a non-empty string")
            _require_string_list(ralph_task["gates"], f"{r_label}.gates")
            _require_string_list(ralph_task["acceptance_criteria"], f"{r_label}.acceptance_criteria")
            _require_string_list(ralph_task["evidence_required"], f"{r_label}.evidence_required")
            _require_string_list(ralph_task["stop_conditions"], f"{r_label}.stop_conditions")
            if "context" in ralph_task:
                _require_string_list(ralph_task["context"], f"{r_label}.context")
            if "source_ref" in ralph_task:
                _validate_source_ref(ralph_task["source_ref"], f"{r_label}.source_ref")

    unknown_dependencies = sorted(
        dep for task in tasks for dep in task["dependsOn"] if dep not in task_ids
    )
    if unknown_dependencies:
        _fail(
            "Unknown task dependencies referenced: " + ", ".join(dict.fromkeys(unknown_dependencies))
        )

    return {
        "project": manifest["project"],
        "task_count": len(tasks),
        "ralph_task_count": sum(len(task["ralph_tasks"]) for task in tasks),
        "task_commit_policy": merge_policy["task_commit_policy"],
        "base_branch": manifest["base_branch"],
        "model": manifest["model"],
        "reasoning_effort": manifest["reasoning_effort"],
        "max_parallel_tasks": max_parallel,
        "allow_manual_review": supervisor["allow_manual_review"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path, help="Path to manifest.json")
    args = parser.parse_args()

    summary = validate_manifest(args.manifest)
    print(
        "Manifest is valid: "
        f"project={summary['project']} "
        f"tasks={summary['task_count']} "
        f"ralph_tasks={summary['ralph_task_count']} "
        f"task_commit_policy={summary['task_commit_policy']} "
        f"base_branch={summary['base_branch']} "
        f"model={summary['model']} "
        f"reasoning_effort={summary['reasoning_effort']} "
        f"max_parallel_tasks={summary['max_parallel_tasks']} "
        f"allow_manual_review={summary['allow_manual_review']}"
    )


if __name__ == "__main__":
    main()
