#!/usr/bin/env python3
"""Helpers for versioned task specs in parallel-worktree-orchestrator."""

from __future__ import annotations

import json
from pathlib import Path


DEFAULT_SPEC_VERSION = "v0001"
DEFAULT_SPEC_STATUS = "frozen"
ALLOWED_RISK_LEVELS = {"low", "medium", "high"}
ALLOWED_ASSESSMENT_CONFIDENCE = {"low", "medium", "high"}
REVIEW_LEVELS = {"required", "advisory"}


def _string_list(items: object) -> list[str]:
    if not isinstance(items, list):
        return []
    return [str(item).strip() for item in items if str(item).strip()]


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


def build_freeze_artifact(task: dict, spec: dict, spec_path: Path) -> dict:
    risk = spec.get("risk") or {}
    return {
        "artifact_kind": "spec_freeze",
        "task_id": str(task["id"]),
        "spec_version": str(spec.get("spec_version") or DEFAULT_SPEC_VERSION),
        "frozen_spec_path": str(spec_path),
        "review_artifact_paths": [],
        "risk_level": str(risk.get("risk_level") or "medium"),
        "tripwire_sensitive": bool(risk.get("tripwire_sensitive")),
        "user_confirmed": False,
        "summary": "Bootstrap-generated initial frozen spec from manifest seed fields.",
        "resolved_open_questions": [],
        "carried_assumptions": _string_list(spec.get("assumptions")),
    }


def load_effective_task_spec(task: dict, task_state: dict | None, runtime_root: Path) -> dict:
    state = task_state or {}
    candidates: list[Path] = []
    frozen_spec_path = str(state.get("frozen_spec_path") or "").strip()
    if frozen_spec_path:
        candidates.append(Path(frozen_spec_path))

    spec_version = str(state.get("spec_version") or DEFAULT_SPEC_VERSION).strip() or DEFAULT_SPEC_VERSION
    candidates.append(runtime_root / "specs" / str(task["id"]) / f"{spec_version}.json")
    candidates.append(runtime_root / "specs" / str(task["id"]) / f"{DEFAULT_SPEC_VERSION}.json")

    for path in candidates:
        if path.exists():
            spec = json.loads(path.read_text(encoding="utf-8"))
            spec.setdefault("spec_version", path.stem)
            spec.setdefault("spec_status", str(state.get("spec_status") or DEFAULT_SPEC_STATUS))
            spec.setdefault("_path", str(path))
            return spec

    spec = build_task_spec(task)
    spec["_path"] = ""
    return spec


def find_ralph_spec(task_spec: dict, ralph_id: str) -> dict:
    for ralph_task in task_spec.get("ralph_tasks", []):
        if ralph_task.get("id") == ralph_id:
            return ralph_task
    raise KeyError(f"Unknown Ralph task id in spec: {ralph_id}")
