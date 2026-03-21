#!/usr/bin/env python3
"""Validate orchestrator JSON reports before supervisor consumption."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


VALID_KINDS = {
    "worker",
    "parent",
    "validator",
    "repair",
    "semantic_replay",
    "resolution",
    "plan_review",
    "criteria_alignment",
    "taskization",
    "taskization_draft",
    "taskization_commit",
    "supervisor",
}
VALIDATOR_OUTCOMES = {"passed", "inconclusive", "review_failed", "invalidated"}
VALIDATOR_FAILURE_SCOPES = {"local", "structural"}
REPAIR_STATUSES = {"ready_to_retry", "needs_semantic_replay", "failed"}
REPLAY_STATUSES = {"ready_to_retry", "failed"}
RESOLUTION_SCOPES = {"execution", "spec"}
PLAN_REVIEW_ACTIONS = {"advance_to_alignment", "stay_draft", "launch_resolution"}
CRITERIA_ALIGNMENT_ACTIONS = {"advance_to_taskization", "stay_alignment", "reopen_draft", "launch_resolution"}
TASKIZATION_DRAFT_ACTIONS = {
    "advance_to_taskization_commit",
    "stay_taskization_draft",
    "reopen_alignment",
    "launch_resolution",
}
TASKIZATION_COMMIT_ACTIONS = {
    "freeze_spec",
    "stay_taskization_commit",
    "reopen_alignment",
    "reopen_taskization_draft",
    "launch_resolution",
}
SUPERVISOR_UPDATE_OPERATIONS = {"append_markdown", "replace_text"}


def _parse_bool(value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes"}:
        return True
    if normalized in {"0", "false", "no"}:
        return False
    raise argparse.ArgumentTypeError(f"Invalid boolean value: {value}")


def _load_report(path: Path) -> tuple[dict | None, list[str]]:
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None, [f"Report not found: {path}"]
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        return None, [f"Report is not valid JSON: {exc.msg} at line {exc.lineno} column {exc.colno}"]
    if not isinstance(payload, dict):
        return None, ["Report root must be a JSON object"]
    return payload, []


def _require_string(
    report: dict,
    key: str,
    errors: list[str],
    *,
    allow_empty: bool = False,
) -> str:
    value = report.get(key)
    if not isinstance(value, str):
        errors.append(f"{key} must be a string")
        return ""
    if not allow_empty and not value.strip():
        errors.append(f"{key} must not be empty")
    return value.strip()


def _require_bool(report: dict, key: str, errors: list[str]) -> bool | None:
    value = report.get(key)
    if not isinstance(value, bool):
        errors.append(f"{key} must be a boolean")
        return None
    return value


def _require_int(report: dict, key: str, errors: list[str], *, minimum: int | None = None) -> int | None:
    value = report.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        errors.append(f"{key} must be an integer")
        return None
    if minimum is not None and value < minimum:
        errors.append(f"{key} must be >= {minimum}")
    return value


def _require_string_list(
    report: dict,
    key: str,
    errors: list[str],
    *,
    allow_empty_items: bool = False,
    require_non_empty_list: bool = False,
) -> list[str]:
    value = report.get(key)
    if not isinstance(value, list):
        errors.append(f"{key} must be a list")
        return []
    cleaned: list[str] = []
    for index, item in enumerate(value):
        if not isinstance(item, str):
            errors.append(f"{key}[{index}] must be a string")
            continue
        if not allow_empty_items and not item.strip():
            errors.append(f"{key}[{index}] must not be empty")
            continue
        cleaned.append(item.strip())
    if require_non_empty_list and not cleaned:
        errors.append(f"{key} must contain at least one item")
    return cleaned


def _require_dict(report: dict, key: str, errors: list[str]) -> dict:
    value = report.get(key)
    if not isinstance(value, dict):
        errors.append(f"{key} must be an object")
        return {}
    return value


def _require_string_dict(report: dict, key: str, errors: list[str]) -> dict[str, str]:
    value = _require_dict(report, key, errors)
    result: dict[str, str] = {}
    for nested_key, nested_value in value.items():
        if not isinstance(nested_key, str):
            errors.append(f"{key} keys must be strings")
            continue
        if not isinstance(nested_value, str) or not nested_value.strip():
            errors.append(f"{key}.{nested_key} must be a non-empty string")
            continue
        result[nested_key] = nested_value.strip()
    return result


def _require_list(report: dict, key: str, errors: list[str]) -> list:
    value = report.get(key)
    if not isinstance(value, list):
        errors.append(f"{key} must be a list")
        return []
    return value


def _validate_supervisor_updates(updates: list, errors: list[str]) -> None:
    seen_ids: set[str] = set()
    for index, item in enumerate(updates):
        if not isinstance(item, dict):
            errors.append(f"supervisor_updates[{index}] must be an object")
            continue
        update_id = item.get("update_id")
        if not isinstance(update_id, str) or not update_id.strip():
            errors.append(f"supervisor_updates[{index}].update_id must be a non-empty string")
        elif update_id.strip() in seen_ids:
            errors.append(f"duplicate supervisor_updates.update_id: {update_id.strip()}")
        else:
            seen_ids.add(update_id.strip())
        target_path = item.get("target_path")
        if not isinstance(target_path, str) or not target_path.strip():
            errors.append(f"supervisor_updates[{index}].target_path must be a non-empty string")
        operation = item.get("operation")
        if not isinstance(operation, str) or operation.strip() not in SUPERVISOR_UPDATE_OPERATIONS:
            errors.append(
                f"supervisor_updates[{index}].operation must be one of {sorted(SUPERVISOR_UPDATE_OPERATIONS)}"
            )
            continue
        summary = item.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            errors.append(f"supervisor_updates[{index}].summary must be a non-empty string")
        if operation.strip() == "append_markdown":
            content = item.get("content")
            if not isinstance(content, str) or not content.strip():
                errors.append(f"supervisor_updates[{index}].content must be a non-empty string")
        else:
            match_text = item.get("match_text")
            if not isinstance(match_text, str) or not match_text:
                errors.append(f"supervisor_updates[{index}].match_text must be a non-empty string")
            replacement_text = item.get("replacement_text")
            if not isinstance(replacement_text, str):
                errors.append(f"supervisor_updates[{index}].replacement_text must be a string")


def _match_expected(actual: str | int, expected: str | int | None, label: str, errors: list[str]) -> None:
    if expected is None:
        return
    if actual != expected:
        errors.append(f"{label} must match expected value {expected!r}")


def _validate_worker(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "worker", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "ralph_task_id", errors), args.ralph_task_id, "ralph_task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    status = _require_string(report, "status", errors)
    _require_string(report, "summary", errors)
    _require_string_list(report, "validation", errors)
    commit = _require_string(report, "commit", errors, allow_empty=True)
    needs_shared_fix = _require_bool(report, "needs_shared_fix", errors)
    supervisor_updates = _require_list(report, "supervisor_updates", errors)
    _validate_supervisor_updates(supervisor_updates, errors)
    if status in {"completed", "validated", "committed"} and not commit:
        warnings.append("worker report for a completed Ralph task should include a commit hash")
    if needs_shared_fix is True and commit:
        warnings.append("worker report should usually omit commit when needs_shared_fix=true")


def _validate_parent(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "parent", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    ready = _require_bool(report, "ready_to_merge", errors)
    completed = _require_string_list(report, "completed_ralph_tasks", errors)
    commits = _require_string_dict(report, "ralph_commits", errors)
    _require_string(report, "summary", errors)
    if ready and not completed:
        warnings.append("ready_to_merge parent report should list completed Ralph tasks")
    if ready and not commits:
        warnings.append("ready_to_merge parent report should include Ralph-task commits")


def _validate_validator(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "validator", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "ralph_task_id", errors), args.ralph_task_id, "ralph_task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    outcome = _require_string(report, "outcome", errors)
    if outcome and outcome not in VALIDATOR_OUTCOMES:
        errors.append(f"outcome must be one of {sorted(VALIDATOR_OUTCOMES)}")
    _require_string(report, "summary", errors)
    _require_string(report, "recommended_route", errors)
    _require_string_list(report, "evidence_paths", errors)
    _require_string_list(report, "gates_run", errors)
    _require_string_list(report, "review_dimensions", errors)
    _require_bool(report, "independent_validation_done", errors)

    if outcome == "review_failed":
        failure_scope = _require_string(report, "failure_scope", errors)
        if failure_scope and failure_scope not in VALIDATOR_FAILURE_SCOPES:
            errors.append(f"failure_scope must be one of {sorted(VALIDATOR_FAILURE_SCOPES)}")
        _require_string_list(report, "failed_review_items", errors, require_non_empty_list=True)
    elif "failure_scope" in report:
        failure_scope = _require_string(report, "failure_scope", errors)
        if failure_scope and failure_scope not in VALIDATOR_FAILURE_SCOPES:
            errors.append(f"failure_scope must be one of {sorted(VALIDATOR_FAILURE_SCOPES)}")

    if outcome == "inconclusive":
        _require_string_list(report, "missing_evidence", errors, require_non_empty_list=True)
    elif "missing_evidence" in report:
        _require_string_list(report, "missing_evidence", errors)

    if outcome == "invalidated":
        _require_string_list(report, "triggered_rejections", errors, require_non_empty_list=True)
    elif "triggered_rejections" in report:
        _require_string_list(report, "triggered_rejections", errors)

    if outcome == "passed" and report.get("recommended_route") not in {"no_action", "passed", ""}:
        warnings.append("passed validator report should usually recommend no_action")


def _validate_repair_like(
    report: dict,
    errors: list[str],
    *,
    valid_statuses: set[str],
    status_label: str,
) -> None:
    status = _require_string(report, "status", errors)
    if status and status not in valid_statuses:
        errors.append(f"status must be one of {sorted(valid_statuses)}")
    _require_string(report, "summary", errors)
    _require_string_list(report, "retry_context", errors)
    shared_fix_commit = _require_string(report, "shared_fix_commit", errors, allow_empty=True)
    _require_string_list(report, "replayed_paths", errors)
    if status == "ready_to_retry" and not shared_fix_commit:
        errors.append(f"{status_label} report with status=ready_to_retry must include shared_fix_commit")


def _validate_resolution(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "resolution", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    scope = _require_string(report, "resolution_scope", errors)
    if scope and scope not in RESOLUTION_SCOPES:
        errors.append(f"resolution_scope must be one of {sorted(RESOLUTION_SCOPES)}")
    _match_expected(
        _require_string(report, "resolution_case_id", errors),
        args.resolution_case_id,
        "resolution_case_id",
        errors,
    )
    _match_expected(_require_int(report, "attempt_index", errors, minimum=1), args.attempt_index, "attempt_index", errors)
    outcome = _require_string(report, "outcome", errors)
    _require_string(report, "summary", errors)
    _require_string(report, "recommended_route", errors)
    _require_string_list(report, "proposed_actions", errors)
    remaining = report.get("remaining_blockers")
    if isinstance(remaining, list):
        _require_string_list(report, "remaining_blockers", errors)
    elif isinstance(remaining, str):
        if not remaining.strip():
            errors.append("remaining_blockers must not be empty")
    else:
        errors.append("remaining_blockers must be a string or a list")
    if scope == "spec":
        proposed_path = report.get("proposed_spec_changes_path")
        if outcome == "passed":
            if not isinstance(proposed_path, str) or not proposed_path.strip():
                errors.append("proposed_spec_changes_path must be a non-empty string for passed spec resolution")
        elif proposed_path is not None and (not isinstance(proposed_path, str) or not proposed_path.strip()):
            errors.append("proposed_spec_changes_path must be a non-empty string when present")
    if outcome == "passed" and remaining not in ("", []):
        warnings.append("passed resolution report should usually leave no remaining blockers")


def _validate_supervisor(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    _match_expected(_require_string(report, "decision_id", errors), args.decision_id, "decision_id", errors)
    _require_string(report, "scope", errors)
    action = _require_string(report, "recommended_action", errors)
    _require_string_list(report, "reasons", errors)
    _require_dict(report, "task_updates", errors)
    _require_list(report, "next_prompts", errors)
    if args.allow_manual_review is False and action == "manual_review":
        warnings.append("manual_review is disallowed by supervisor policy; prefer launch_resolution")


def _validate_plan_review(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "plan_review", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    _require_string(report, "draft_spec_path", errors)
    _require_string(report, "summary", errors)
    action = _require_string(report, "recommended_action", errors)
    if action and action not in PLAN_REVIEW_ACTIONS:
        errors.append(f"recommended_action must be one of {sorted(PLAN_REVIEW_ACTIONS)}")
    _require_string_list(report, "findings", errors)
    _require_string_list(report, "open_questions", errors)
    _require_string_list(report, "completed_review_roles", errors)
    _require_string_list(report, "review_load_notes", errors)
    if action == "advance_to_alignment" and report.get("open_questions") not in ([], None):
        warnings.append("advance_to_alignment plan review should usually leave no open_questions")


def _validate_criteria_alignment(report: dict, args: argparse.Namespace, errors: list[str], warnings: list[str]) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    _match_expected(report_kind, "criteria_alignment", "report_kind", errors)
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    _require_string(report, "draft_spec_path", errors)
    _require_string(report, "summary", errors)
    action = _require_string(report, "recommended_action", errors)
    if action and action not in CRITERIA_ALIGNMENT_ACTIONS:
        errors.append(f"recommended_action must be one of {sorted(CRITERIA_ALIGNMENT_ACTIONS)}")
    _require_string_list(report, "decisions", errors)
    _require_string_list(report, "open_questions", errors)
    if action == "advance_to_taskization" and report.get("open_questions") not in ([], None):
        warnings.append("advance_to_taskization criteria alignment should usually leave no open_questions")


def _validate_taskization(
    report: dict,
    args: argparse.Namespace,
    errors: list[str],
    warnings: list[str],
    *,
    expected_kinds: set[str],
    actions: set[str],
) -> None:
    report_kind = _require_string(report, "report_kind", errors)
    if report_kind and report_kind not in expected_kinds:
        errors.append(f"report_kind must be one of {sorted(expected_kinds)}")
    _match_expected(_require_string(report, "task_id", errors), args.task_id, "task_id", errors)
    _match_expected(_require_string(report, "spec_version", errors), args.spec_version, "spec_version", errors)
    _require_string(report, "draft_spec_path", errors)
    _require_string(report, "summary", errors)
    action = _require_string(report, "recommended_action", errors)
    if action and action not in actions:
        errors.append(f"recommended_action must be one of {sorted(actions)}")
    _require_string_list(report, "taskization_decisions", errors)
    _require_string_list(report, "open_questions", errors)
    if action == "freeze_spec" and report.get("open_questions") not in ([], None):
        warnings.append("freeze_spec taskization commit should usually leave no open_questions")
    if action == "advance_to_taskization_commit" and report.get("open_questions") not in ([], None):
        warnings.append("advance_to_taskization_commit should usually leave no open_questions")


def _validate(kind: str, report: dict, args: argparse.Namespace) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    if kind == "worker":
        _validate_worker(report, args, errors, warnings)
    elif kind == "parent":
        _validate_parent(report, args, errors, warnings)
    elif kind == "validator":
        _validate_validator(report, args, errors, warnings)
    elif kind == "repair":
        _validate_repair_like(report, errors, valid_statuses=REPAIR_STATUSES, status_label="repair")
    elif kind == "semantic_replay":
        _validate_repair_like(report, errors, valid_statuses=REPLAY_STATUSES, status_label="semantic replay")
    elif kind == "resolution":
        _validate_resolution(report, args, errors, warnings)
    elif kind == "plan_review":
        _validate_plan_review(report, args, errors, warnings)
    elif kind == "criteria_alignment":
        _validate_criteria_alignment(report, args, errors, warnings)
    elif kind == "taskization":
        _validate_taskization(
            report,
            args,
            errors,
            warnings,
            expected_kinds={"taskization", "taskization_draft", "taskization_commit"},
            actions=TASKIZATION_DRAFT_ACTIONS | TASKIZATION_COMMIT_ACTIONS,
        )
    elif kind == "taskization_draft":
        _validate_taskization(
            report,
            args,
            errors,
            warnings,
            expected_kinds={"taskization_draft"},
            actions=TASKIZATION_DRAFT_ACTIONS,
        )
    elif kind == "taskization_commit":
        _validate_taskization(
            report,
            args,
            errors,
            warnings,
            expected_kinds={"taskization_commit"},
            actions=TASKIZATION_COMMIT_ACTIONS,
        )
    elif kind == "supervisor":
        _validate_supervisor(report, args, errors, warnings)
    else:
        errors.append(f"Unsupported report kind: {kind}")
    return errors, warnings


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, type=Path)
    parser.add_argument("--kind", required=True, choices=sorted(VALID_KINDS))
    parser.add_argument("--task-id")
    parser.add_argument("--ralph-task-id")
    parser.add_argument("--spec-version")
    parser.add_argument("--decision-id")
    parser.add_argument("--resolution-case-id")
    parser.add_argument("--attempt-index", type=int)
    parser.add_argument("--allow-manual-review", type=_parse_bool)
    args = parser.parse_args()

    report, load_errors = _load_report(args.report)
    errors = list(load_errors)
    warnings: list[str] = []
    if report is not None:
        errors, warnings = _validate(args.kind, report, args)

    result = {
        "kind": args.kind,
        "report_path": str(args.report),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "report": report,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
