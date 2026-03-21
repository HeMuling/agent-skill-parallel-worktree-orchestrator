#!/usr/bin/env python3
"""Helpers for versioned task specs in parallel-worktree-orchestrator."""

from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import re
from pathlib import Path


DEFAULT_SPEC_VERSION = "v0001"
DEFAULT_SPEC_STATUS = "frozen"
DRAFT_SPEC_FILENAME = "draft.json"
CURRENT_TASK_SPEC_FILENAME = "task_spec.json"
CRITERIA_PACKET_FILENAME = "criteria_packet.json"
VALIDATION_REPORT_FILENAME = "validation_report.json"
DECISION_LOG_FILENAME = "decision_log.md"
SPEC_STATUSES = {"draft", "alignment_pending", "frozen", "invalidated"}
ALLOWED_RISK_LEVELS = {"low", "medium", "high"}
ALLOWED_ASSESSMENT_CONFIDENCE = {"low", "medium", "high"}
REVIEW_LEVELS = {"required", "advisory"}
REVIEW_DIMENSIONS = (
    "objective validity",
    "boundary integrity",
    "evidence quality",
    "robustness",
    "integration safety",
    "operational fitness",
)
TASK_SPEC_REQUIRED_FIELDS = {
    "artifact_kind",
    "task_id",
    "title",
    "professional_role",
    "spec_version",
    "spec_status",
    "risk",
    "acceptance_criteria",
    "rejection_criteria",
    "review_checklist",
    "evidence_required",
    "non_goals",
    "assumptions",
    "remediation_policy",
    "ralph_tasks",
}
RALPH_SPEC_REQUIRED_FIELDS = {
    "id",
    "title",
    "gates",
    "acceptance_criteria",
    "evidence_required",
    "stop_conditions",
}
SPEC_VERSION_RE = re.compile(r"^v(\d{4})$")


def _string_list(items: object) -> list[str]:
    if not isinstance(items, list):
        return []
    return [str(item).strip() for item in items if str(item).strip()]


def _dedupe_strings(items: list[object]) -> list[str]:
    seen: set[str] = set()
    values: list[str] = []
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
    return values


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _require_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value.strip()


def _require_string_list(value: object, label: str) -> list[str]:
    if not isinstance(value, list):
        raise ValueError(f"{label} must be a list")
    items = [str(item).strip() for item in value if isinstance(item, str) and str(item).strip()]
    if len(items) != len(value):
        raise ValueError(f"{label} must contain only non-empty strings")
    return items


def _normalize_spec_version(spec_version: object) -> str:
    if not isinstance(spec_version, str) or not spec_version.strip():
        raise ValueError("spec_version must be a non-empty string")
    normalized = spec_version.strip()
    if not SPEC_VERSION_RE.fullmatch(normalized):
        raise ValueError("spec_version must use the form vNNNN")
    return normalized


def next_spec_version(spec_version: object) -> str:
    current = _normalize_spec_version(spec_version)
    match = SPEC_VERSION_RE.fullmatch(current)
    assert match is not None
    return f"v{int(match.group(1)) + 1:04d}"


def normalize_review_checklist(items: object) -> list[dict[str, str]]:
    if not isinstance(items, list):
        raise ValueError("review_checklist must be a list")

    normalized: list[dict[str, str]] = []
    for index, item in enumerate(items, start=1):
        entry_id = f"review-{index:02d}"
        if isinstance(item, str):
            text = item.strip()
            if not text:
                raise ValueError("review_checklist entries must be non-empty")
            normalized.append({"id": entry_id, "item": text, "level": "required"})
            continue
        if not isinstance(item, dict):
            raise ValueError("review_checklist entries must be strings or objects")
        text = str(item.get("item") or "").strip()
        if not text:
            raise ValueError("review_checklist object entries must include a non-empty item")
        level = str(item.get("level") or "required").strip().lower()
        if level not in REVIEW_LEVELS:
            raise ValueError(f"review_checklist level must be one of {sorted(REVIEW_LEVELS)}")
        normalized.append(
            {
                "id": str(item.get("id") or entry_id).strip() or entry_id,
                "item": text,
                "level": level,
            }
        )
    return normalized


def build_task_spec(
    task: dict,
    *,
    spec_version: str = DEFAULT_SPEC_VERSION,
    spec_status: str = DEFAULT_SPEC_STATUS,
) -> dict:
    return {
        "artifact_kind": "task_spec",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or ""),
        "professional_role": str(task.get("professional_role") or "Software Engineer"),
        "spec_version": spec_version,
        "spec_status": spec_status,
        "source_ref": task.get("source_ref"),
        "risk": {
            "risk_level": str(task.get("risk_level") or "medium"),
            "tripwire_sensitive": bool(task.get("tripwire_sensitive")),
            "assessment_confidence": str(task.get("assessment_confidence") or "medium"),
            "risk_drivers": _string_list(task.get("risk_drivers")),
            "required_controls": _string_list(task.get("required_controls")),
        },
        "acceptance_criteria": _string_list(task.get("acceptance_criteria")),
        "rejection_criteria": _string_list(task.get("rejection_criteria")),
        "review_checklist": normalize_review_checklist(task.get("review_checklist") or []),
        "evidence_required": _string_list(task.get("evidence_required")),
        "non_goals": _string_list(task.get("non_goals")),
        "assumptions": _string_list(task.get("assumptions")),
        "remediation_policy": dict(task.get("remediation_policy") or {}),
        "ralph_tasks": [
            {
                "id": str(ralph_task["id"]),
                "title": str(ralph_task.get("title") or ""),
                "source_ref": ralph_task.get("source_ref"),
                "gates": _string_list(ralph_task.get("gates")),
                "acceptance_criteria": _string_list(ralph_task.get("acceptance_criteria")),
                "evidence_required": _string_list(ralph_task.get("evidence_required")),
                "stop_conditions": _string_list(ralph_task.get("stop_conditions")),
            }
            for ralph_task in task.get("ralph_tasks", [])
        ],
    }


def risk_process_profile(task_spec: dict) -> dict[str, object]:
    risk = task_spec.get("risk") or {}
    risk_level = str(risk.get("risk_level") or "medium").strip().lower()
    if risk_level == "low":
        return {
            "risk_level": "low",
            "plan_review_roles": ["plan-reviewer"],
            "validator_dimensions": ["objective validity", "evidence quality"],
            "independent_validation_required": False,
            "review_load_label": "basic",
        }
    if risk_level == "high":
        return {
            "risk_level": "high",
            "plan_review_roles": ["plan-reviewer", "red-team reviewer"],
            "validator_dimensions": list(REVIEW_DIMENSIONS),
            "independent_validation_required": True,
            "review_load_label": "high",
        }
    return {
        "risk_level": "medium",
        "plan_review_roles": ["plan-reviewer", "targeted-sidecar"],
        "validator_dimensions": [
            "objective validity",
            "boundary integrity",
            "evidence quality",
            "integration safety",
        ],
        "independent_validation_required": True,
        "review_load_label": "elevated",
    }


def build_freeze_artifact(
    task: dict,
    spec: dict,
    spec_path: Path,
    *,
    review_artifact_paths: list[str] | None = None,
    user_confirmed: bool = False,
    summary: str | None = None,
    resolved_open_questions: list[str] | None = None,
    confirmed_at: str = "",
    confirmation_source: str = "",
    confirmation_note: str = "",
) -> dict:
    risk = spec.get("risk") or {}
    return {
        "artifact_kind": "spec_freeze",
        "task_id": str(task["id"]),
        "spec_version": str(spec.get("spec_version") or DEFAULT_SPEC_VERSION),
        "frozen_spec_path": str(spec_path),
        "review_artifact_paths": [str(item).strip() for item in review_artifact_paths or [] if str(item).strip()],
        "risk_level": str(risk.get("risk_level") or "medium"),
        "tripwire_sensitive": bool(risk.get("tripwire_sensitive")),
        "user_confirmed": bool(user_confirmed),
        "confirmed_at": str(confirmed_at).strip(),
        "confirmation_source": str(confirmation_source).strip(),
        "confirmation_note": str(confirmation_note).strip(),
        "summary": str(summary or "Bootstrap-generated initial frozen spec from manifest seed fields.").strip(),
        "resolved_open_questions": [
            str(item).strip() for item in resolved_open_questions or [] if str(item).strip()
        ],
        "carried_assumptions": _string_list(spec.get("assumptions")),
    }


def draft_spec_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "specs" / task_id / DRAFT_SPEC_FILENAME


def current_task_spec_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "specs" / task_id / CURRENT_TASK_SPEC_FILENAME


def freeze_artifact_path(runtime_root: Path, task_id: str, spec_version: str) -> Path:
    return runtime_root / "specs" / task_id / f"{_normalize_spec_version(spec_version)}.freeze.json"


def plan_review_artifact_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / "plan_review.json"


def criteria_alignment_artifact_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / "criteria_alignment.json"


def taskization_artifact_path(runtime_root: Path, task_id: str) -> Path:
    return taskization_draft_artifact_path(runtime_root, task_id)


def taskization_draft_artifact_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / "taskization_draft.json"


def taskization_commit_artifact_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / "taskization_commit.json"


def criteria_packet_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / CRITERIA_PACKET_FILENAME


def validation_report_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / VALIDATION_REPORT_FILENAME


def decision_log_path(runtime_root: Path, task_id: str) -> Path:
    return runtime_root / "reports" / task_id / DECISION_LOG_FILENAME


def build_criteria_packet(
    task: dict,
    task_spec: dict,
    *,
    task_spec_path: str,
    frozen_spec_path: str = "",
    draft_spec_path: str = "",
    plan_review_artifact: dict | None = None,
    criteria_alignment_artifact: dict | None = None,
    taskization_artifact: dict | None = None,
    taskization_draft_artifact: dict | None = None,
    taskization_commit_artifact: dict | None = None,
    validation_artifact: dict | None = None,
    decision_log_path: str = "",
) -> dict:
    plan_review_artifact = plan_review_artifact or {}
    criteria_alignment_artifact = criteria_alignment_artifact or {}
    taskization_artifact = taskization_artifact or {}
    taskization_draft_artifact = taskization_draft_artifact or {}
    taskization_commit_artifact = taskization_commit_artifact or {}
    validation_artifact = validation_artifact or {}

    artifact_kind = str(taskization_artifact.get("artifact_kind") or "").strip()
    if not taskization_draft_artifact and artifact_kind in {"taskization", "taskization_draft"}:
        taskization_draft_artifact = taskization_artifact
    if not taskization_commit_artifact and artifact_kind == "taskization_commit":
        taskization_commit_artifact = taskization_artifact
    latest_taskization_artifact = taskization_commit_artifact or taskization_draft_artifact or taskization_artifact
    latest_taskization_stage = str(
        latest_taskization_artifact.get("artifact_kind") or latest_taskization_artifact.get("report_kind") or ""
    ).strip()

    open_questions = _dedupe_strings(
        [
            *(plan_review_artifact.get("open_questions") or []),
            *(criteria_alignment_artifact.get("open_questions") or []),
            *(taskization_draft_artifact.get("open_questions") or []),
            *(taskization_commit_artifact.get("open_questions") or []),
            *(taskization_artifact.get("open_questions") or []),
        ]
    )
    source_artifact_paths = _dedupe_strings(
        [
            plan_review_artifact.get("_path") or plan_review_artifact.get("artifact_path") or "",
            criteria_alignment_artifact.get("_path") or criteria_alignment_artifact.get("artifact_path") or "",
            taskization_draft_artifact.get("_path") or taskization_draft_artifact.get("artifact_path") or "",
            taskization_commit_artifact.get("_path") or taskization_commit_artifact.get("artifact_path") or "",
            taskization_artifact.get("_path") or taskization_artifact.get("artifact_path") or "",
            validation_artifact.get("report_path") or validation_artifact.get("_path") or "",
        ]
    )
    return {
        "artifact_kind": "criteria_packet",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or task_spec.get("title") or ""),
        "spec_version": str(task_spec.get("spec_version") or DEFAULT_SPEC_VERSION),
        "spec_status": str(task_spec.get("spec_status") or DEFAULT_SPEC_STATUS),
        "professional_role": str(task_spec.get("professional_role") or "Software Engineer"),
        "task_spec_path": str(task_spec_path).strip(),
        "frozen_spec_path": str(frozen_spec_path).strip(),
        "draft_spec_path": str(draft_spec_path).strip(),
        "decision_log_path": str(decision_log_path).strip(),
        "risk": {
            "risk_level": str((task_spec.get("risk") or {}).get("risk_level") or "medium"),
            "tripwire_sensitive": bool((task_spec.get("risk") or {}).get("tripwire_sensitive")),
            "assessment_confidence": str((task_spec.get("risk") or {}).get("assessment_confidence") or "medium"),
            "risk_drivers": _string_list((task_spec.get("risk") or {}).get("risk_drivers")),
            "required_controls": _string_list((task_spec.get("risk") or {}).get("required_controls")),
        },
        "acceptance_criteria": _string_list(task_spec.get("acceptance_criteria")),
        "rejection_criteria": _string_list(task_spec.get("rejection_criteria")),
        "review_checklist": normalize_review_checklist(task_spec.get("review_checklist") or []),
        "evidence_required": _string_list(task_spec.get("evidence_required")),
        "non_goals": _string_list(task_spec.get("non_goals")),
        "assumptions": _string_list(task_spec.get("assumptions")),
        "remediation_policy": dict(task_spec.get("remediation_policy") or {}),
        "ralph_task_ids": [
            str(item.get("id")).strip()
            for item in task_spec.get("ralph_tasks", [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        ],
        "plan_review_summary": str(plan_review_artifact.get("summary") or "").strip(),
        "plan_review_findings": _string_list(plan_review_artifact.get("findings")),
        "criteria_alignment_summary": str(criteria_alignment_artifact.get("summary") or "").strip(),
        "criteria_alignment_decisions": _string_list(criteria_alignment_artifact.get("decisions")),
        "taskization_stage": latest_taskization_stage,
        "taskization_summary": str(latest_taskization_artifact.get("summary") or "").strip(),
        "taskization_decisions": _string_list(latest_taskization_artifact.get("taskization_decisions")),
        "taskization_draft": {
            "artifact_path": str(
                taskization_draft_artifact.get("_path") or taskization_draft_artifact.get("artifact_path") or ""
            ).strip(),
            "summary": str(taskization_draft_artifact.get("summary") or "").strip(),
            "taskization_decisions": _string_list(taskization_draft_artifact.get("taskization_decisions")),
            "open_questions": _string_list(taskization_draft_artifact.get("open_questions")),
        },
        "taskization_commit": {
            "artifact_path": str(
                taskization_commit_artifact.get("_path") or taskization_commit_artifact.get("artifact_path") or ""
            ).strip(),
            "summary": str(taskization_commit_artifact.get("summary") or "").strip(),
            "taskization_decisions": _string_list(taskization_commit_artifact.get("taskization_decisions")),
            "open_questions": _string_list(taskization_commit_artifact.get("open_questions")),
        },
        "open_questions": open_questions,
        "validation": {
            "report_path": str(validation_artifact.get("report_path") or "").strip(),
            "outcome": str(validation_artifact.get("outcome") or "").strip(),
            "summary": str(validation_artifact.get("summary") or "").strip(),
            "recommended_route": str(validation_artifact.get("recommended_route") or "").strip(),
        },
        "source_artifact_paths": source_artifact_paths,
        "generated_at": _utc_now(),
    }


def build_validation_report(
    *,
    task_id: str,
    ralph_task_id: str,
    spec_version: str,
    report_path: str,
    validator_report: dict,
) -> dict:
    return {
        "artifact_kind": "validation_report",
        "task_id": str(task_id).strip(),
        "ralph_task_id": str(ralph_task_id).strip(),
        "spec_version": _normalize_spec_version(spec_version),
        "outcome": str(validator_report.get("outcome") or "").strip(),
        "summary": str(validator_report.get("summary") or "").strip(),
        "recommended_route": str(
            validator_report.get("recommended_route") or validator_report.get("recommended_action") or ""
        ).strip(),
        "failure_scope": str(validator_report.get("failure_scope") or "").strip(),
        "review_dimensions": _string_list(validator_report.get("review_dimensions")),
        "independent_validation_done": bool(validator_report.get("independent_validation_done")),
        "triggered_rejections": _string_list(validator_report.get("triggered_rejections")),
        "report_path": str(report_path).strip(),
        "generated_at": _utc_now(),
    }


def build_plan_review_artifact(
    task: dict,
    draft_spec: dict,
    draft_path: Path,
    *,
    base_spec_version: str,
    summary: str,
    source_artifact_paths: list[str] | None = None,
    invalidated_reason: str = "",
    open_questions: list[str] | None = None,
    boundary_reconsidered: bool = False,
) -> dict:
    return {
        "artifact_kind": "plan_review",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or draft_spec.get("title") or ""),
        "base_spec_version": _normalize_spec_version(base_spec_version),
        "draft_spec_path": str(draft_path),
        "summary": str(summary or "").strip(),
        "invalidated_reason": str(invalidated_reason or "").strip(),
        "boundary_reconsidered": bool(boundary_reconsidered),
        "source_artifact_paths": _dedupe_strings(source_artifact_paths or []),
        "open_questions": _dedupe_strings(open_questions or []),
        "generated_at": _utc_now(),
    }


def build_criteria_alignment_artifact(
    task: dict,
    draft_spec: dict,
    draft_path: Path,
    *,
    base_spec_version: str,
    summary: str,
    source_artifact_paths: list[str] | None = None,
    open_questions: list[str] | None = None,
) -> dict:
    risk = draft_spec.get("risk") or {}
    return {
        "artifact_kind": "criteria_alignment",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or draft_spec.get("title") or ""),
        "base_spec_version": _normalize_spec_version(base_spec_version),
        "draft_spec_path": str(draft_path),
        "summary": str(summary or "").strip(),
        "source_artifact_paths": _dedupe_strings(source_artifact_paths or []),
        "risk": {
            "risk_level": str(risk.get("risk_level") or "medium"),
            "tripwire_sensitive": bool(risk.get("tripwire_sensitive")),
            "assessment_confidence": str(risk.get("assessment_confidence") or "medium"),
            "risk_drivers": _string_list(risk.get("risk_drivers")),
            "required_controls": _string_list(risk.get("required_controls")),
        },
        "acceptance_criteria": _string_list(draft_spec.get("acceptance_criteria")),
        "rejection_criteria": _string_list(draft_spec.get("rejection_criteria")),
        "review_checklist": normalize_review_checklist(draft_spec.get("review_checklist") or []),
        "evidence_required": _string_list(draft_spec.get("evidence_required")),
        "non_goals": _string_list(draft_spec.get("non_goals")),
        "assumptions": _string_list(draft_spec.get("assumptions")),
        "remediation_policy": dict(draft_spec.get("remediation_policy") or {}),
        "open_questions": _dedupe_strings(open_questions or []),
        "generated_at": _utc_now(),
    }


def build_taskization_artifact(
    task: dict,
    draft_spec: dict,
    draft_path: Path,
    *,
    base_spec_version: str,
    summary: str,
    source_artifact_paths: list[str] | None = None,
    open_questions: list[str] | None = None,
) -> dict:
    return {
        "artifact_kind": "taskization_draft",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or draft_spec.get("title") or ""),
        "base_spec_version": _normalize_spec_version(base_spec_version),
        "draft_spec_path": str(draft_path),
        "summary": str(summary or "").strip(),
        "source_artifact_paths": _dedupe_strings(source_artifact_paths or []),
        "ralph_task_ids": [
            str(item.get("id")).strip()
            for item in draft_spec.get("ralph_tasks", [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        ],
        "taskization_decisions": [],
        "open_questions": _dedupe_strings(open_questions or []),
        "generated_at": _utc_now(),
    }


def build_taskization_commit_artifact(
    task: dict,
    draft_spec: dict,
    draft_path: Path,
    *,
    base_spec_version: str,
    summary: str,
    source_artifact_paths: list[str] | None = None,
    open_questions: list[str] | None = None,
) -> dict:
    return {
        "artifact_kind": "taskization_commit",
        "task_id": str(task["id"]),
        "title": str(task.get("title") or draft_spec.get("title") or ""),
        "base_spec_version": _normalize_spec_version(base_spec_version),
        "draft_spec_path": str(draft_path),
        "summary": str(summary or "").strip(),
        "source_artifact_paths": _dedupe_strings(source_artifact_paths or []),
        "ralph_task_ids": [
            str(item.get("id")).strip()
            for item in draft_spec.get("ralph_tasks", [])
            if isinstance(item, dict) and str(item.get("id") or "").strip()
        ],
        "taskization_decisions": [],
        "open_questions": _dedupe_strings(open_questions or []),
        "generated_at": _utc_now(),
    }


def load_freeze_artifact(task: dict, task_state: dict | None, runtime_root: Path) -> dict:
    state = task_state or {}
    candidates: list[Path] = []
    explicit = str(state.get("last_freeze_artifact_path") or "").strip()
    if explicit:
        candidates.append(Path(explicit))
    spec_version = str(state.get("spec_version") or DEFAULT_SPEC_VERSION).strip() or DEFAULT_SPEC_VERSION
    candidates.append(freeze_artifact_path(runtime_root, str(task["id"]), spec_version))
    candidates.append(freeze_artifact_path(runtime_root, str(task["id"]), DEFAULT_SPEC_VERSION))
    for path in candidates:
        if path.exists():
            payload = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(payload, dict):
                raise ValueError(f"freeze artifact must be a JSON object: {path}")
            payload.setdefault("artifact_kind", "spec_freeze")
            payload.setdefault("task_id", str(task["id"]))
            payload.setdefault("spec_version", spec_version)
            payload.setdefault("frozen_spec_path", str(state.get("frozen_spec_path") or ""))
            payload.setdefault("_path", str(path))
            return payload
    return {
        "artifact_kind": "spec_freeze",
        "task_id": str(task["id"]),
        "spec_version": spec_version,
        "frozen_spec_path": str(state.get("frozen_spec_path") or ""),
        "review_artifact_paths": [],
        "risk_level": "",
        "tripwire_sensitive": False,
        "user_confirmed": False,
        "confirmed_at": "",
        "confirmation_source": "",
        "confirmation_note": "",
        "summary": "",
        "resolved_open_questions": [],
        "carried_assumptions": [],
        "_path": "",
    }


def validate_task_spec(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("task spec must be a JSON object")
    missing = sorted(TASK_SPEC_REQUIRED_FIELDS - set(spec))
    if missing:
        raise ValueError(f"task spec missing required keys: {', '.join(missing)}")
    if str(spec.get("artifact_kind") or "").strip() != "task_spec":
        raise ValueError("artifact_kind must be 'task_spec'")

    spec_status = str(spec.get("spec_status") or "").strip().lower()
    if spec_status not in SPEC_STATUSES:
        raise ValueError(f"spec_status must be one of {sorted(SPEC_STATUSES)}")

    risk = spec.get("risk")
    if not isinstance(risk, dict):
        raise ValueError("risk must be an object")
    risk_level = str(risk.get("risk_level") or "").strip().lower()
    if risk_level not in ALLOWED_RISK_LEVELS:
        raise ValueError(f"risk.risk_level must be one of {sorted(ALLOWED_RISK_LEVELS)}")
    confidence = str(risk.get("assessment_confidence") or "medium").strip().lower()
    if confidence not in ALLOWED_ASSESSMENT_CONFIDENCE:
        raise ValueError(
            "risk.assessment_confidence must be one of "
            + ", ".join(sorted(ALLOWED_ASSESSMENT_CONFIDENCE))
        )
    tripwire_sensitive = risk.get("tripwire_sensitive")
    if not isinstance(tripwire_sensitive, bool):
        raise ValueError("risk.tripwire_sensitive must be a boolean")

    normalized_ralph_tasks: list[dict] = []
    seen_ralph_ids: set[str] = set()
    ralph_tasks = spec.get("ralph_tasks")
    if not isinstance(ralph_tasks, list) or not ralph_tasks:
        raise ValueError("ralph_tasks must be a non-empty list")
    for index, item in enumerate(ralph_tasks, start=1):
        if not isinstance(item, dict):
            raise ValueError(f"ralph_tasks[{index}] must be an object")
        missing = sorted(RALPH_SPEC_REQUIRED_FIELDS - set(item))
        if missing:
            raise ValueError(f"ralph_tasks[{index}] missing required keys: {', '.join(missing)}")
        ralph_id = _require_string(item.get("id"), f"ralph_tasks[{index}].id")
        if ralph_id in seen_ralph_ids:
            raise ValueError(f"duplicate Ralph task id in spec: {ralph_id}")
        seen_ralph_ids.add(ralph_id)
        normalized_ralph_tasks.append(
            {
                "id": ralph_id,
                "title": _require_string(item.get("title"), f"ralph_tasks[{index}].title"),
                "source_ref": item.get("source_ref"),
                "gates": _require_string_list(item.get("gates"), f"ralph_tasks[{index}].gates"),
                "acceptance_criteria": _require_string_list(
                    item.get("acceptance_criteria"),
                    f"ralph_tasks[{index}].acceptance_criteria",
                ),
                "evidence_required": _require_string_list(
                    item.get("evidence_required"),
                    f"ralph_tasks[{index}].evidence_required",
                ),
                "stop_conditions": _require_string_list(
                    item.get("stop_conditions"),
                    f"ralph_tasks[{index}].stop_conditions",
                ),
            }
        )

    return {
        "artifact_kind": "task_spec",
        "task_id": _require_string(spec.get("task_id"), "task_id"),
        "title": _require_string(spec.get("title"), "title"),
        "professional_role": _require_string(spec.get("professional_role"), "professional_role"),
        "spec_version": _normalize_spec_version(spec.get("spec_version")),
        "spec_status": spec_status,
        "source_ref": spec.get("source_ref"),
        "risk": {
            "risk_level": risk_level,
            "tripwire_sensitive": tripwire_sensitive,
            "assessment_confidence": confidence,
            "risk_drivers": _require_string_list(risk.get("risk_drivers") or [], "risk.risk_drivers")
            if "risk_drivers" in risk
            else [],
            "required_controls": _require_string_list(
                risk.get("required_controls") or [],
                "risk.required_controls",
            )
            if "required_controls" in risk
            else [],
        },
        "acceptance_criteria": _require_string_list(spec.get("acceptance_criteria"), "acceptance_criteria"),
        "rejection_criteria": _require_string_list(spec.get("rejection_criteria"), "rejection_criteria"),
        "review_checklist": normalize_review_checklist(spec.get("review_checklist") or []),
        "evidence_required": _require_string_list(spec.get("evidence_required"), "evidence_required"),
        "non_goals": _require_string_list(spec.get("non_goals"), "non_goals"),
        "assumptions": _require_string_list(spec.get("assumptions"), "assumptions"),
        "remediation_policy": dict(spec.get("remediation_policy") or {}),
        "ralph_tasks": normalized_ralph_tasks,
    }


def merge_task_spec(
    base_spec: dict,
    proposal: dict,
    *,
    spec_version: str,
    spec_status: str = DEFAULT_SPEC_STATUS,
) -> dict:
    if not isinstance(base_spec, dict):
        raise ValueError("base_spec must be a JSON object")
    if not isinstance(proposal, dict):
        raise ValueError("proposal must be a JSON object")

    allowed_fields = {
        "title",
        "professional_role",
        "source_ref",
        "risk",
        "acceptance_criteria",
        "rejection_criteria",
        "review_checklist",
        "evidence_required",
        "non_goals",
        "assumptions",
        "remediation_policy",
        "ralph_tasks",
    }
    unknown_fields = sorted(
        set(proposal) - allowed_fields - {"artifact_kind", "task_id", "spec_version", "spec_status", "_path"}
    )
    if unknown_fields:
        raise ValueError(f"proposal contains unknown task-spec fields: {', '.join(unknown_fields)}")

    merged = deepcopy(base_spec)
    for field in allowed_fields:
        if field not in proposal:
            continue
        if field == "risk":
            base_risk = merged.get("risk")
            if base_risk is None:
                base_risk = {}
            if not isinstance(base_risk, dict) or not isinstance(proposal[field], dict):
                raise ValueError("risk proposal must be an object")
            merged[field] = {**deepcopy(base_risk), **deepcopy(proposal[field])}
            continue
        merged[field] = deepcopy(proposal[field])

    merged["artifact_kind"] = "task_spec"
    merged["task_id"] = _require_string(base_spec.get("task_id"), "base_spec.task_id")
    merged["spec_version"] = _normalize_spec_version(spec_version)
    merged["spec_status"] = str(spec_status).strip().lower() or DEFAULT_SPEC_STATUS
    return validate_task_spec(merged)


def _load_task_spec_from_candidates(task: dict, task_state: dict | None, candidates: list[Path]) -> dict:
    state = task_state or {}
    spec_status = str(state.get("spec_status") or DEFAULT_SPEC_STATUS).strip() or DEFAULT_SPEC_STATUS
    for path in candidates:
        if path.exists():
            spec = validate_task_spec(json.loads(path.read_text(encoding="utf-8")))
            spec.setdefault("spec_version", path.stem)
            spec.setdefault("spec_status", spec_status)
            spec.setdefault("_path", str(path))
            return spec

    spec = validate_task_spec(build_task_spec(task))
    spec["_path"] = ""
    return spec


def load_effective_task_spec(task: dict, task_state: dict | None, runtime_root: Path) -> dict:
    state = task_state or {}
    candidates: list[Path] = []
    frozen_spec_path = str(state.get("frozen_spec_path") or "").strip()
    if frozen_spec_path:
        candidates.append(Path(frozen_spec_path))

    spec_version = str(state.get("spec_version") or DEFAULT_SPEC_VERSION).strip() or DEFAULT_SPEC_VERSION
    candidates.append(runtime_root / "specs" / str(task["id"]) / f"{spec_version}.json")
    candidates.append(runtime_root / "specs" / str(task["id"]) / f"{DEFAULT_SPEC_VERSION}.json")
    return _load_task_spec_from_candidates(task, task_state, candidates)


def load_working_task_spec(task: dict, task_state: dict | None, runtime_root: Path) -> dict:
    state = task_state or {}
    candidates: list[Path] = []
    spec_status = str(state.get("spec_status") or "").strip().lower()
    if spec_status in {"draft", "alignment_pending"}:
        explicit_draft_path = str(state.get("draft_spec_path") or "").strip()
        if explicit_draft_path:
            candidates.append(Path(explicit_draft_path))
        candidates.append(draft_spec_path(runtime_root, str(task["id"])))
    candidates.extend(
        [
            Path(str(state.get("frozen_spec_path") or "").strip()) if str(state.get("frozen_spec_path") or "").strip() else None,
            runtime_root / "specs" / str(task["id"]) / f"{str(state.get('spec_version') or DEFAULT_SPEC_VERSION).strip() or DEFAULT_SPEC_VERSION}.json",
            runtime_root / "specs" / str(task["id"]) / f"{DEFAULT_SPEC_VERSION}.json",
        ]
    )
    filtered = [path for path in candidates if path is not None]
    return _load_task_spec_from_candidates(task, task_state, filtered)


def find_ralph_spec(task_spec: dict, ralph_id: str) -> dict:
    for ralph_task in task_spec.get("ralph_tasks", []):
        if ralph_task.get("id") == ralph_id:
            return ralph_task
    raise KeyError(f"Unknown Ralph task id in spec: {ralph_id}")
