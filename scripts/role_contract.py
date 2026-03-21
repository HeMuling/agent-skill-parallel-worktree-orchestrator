#!/usr/bin/env python3
"""Role-selection helpers for orchestrator prompts and runtime-local role files."""

from __future__ import annotations

import re
from pathlib import Path

from spec_contract import risk_process_profile


DEFAULT_PROFESSIONAL_ROLE = "Software Engineer"
DEFAULT_ROLES_ROOT = "orchestrator_roles"
DEFAULT_FUNCTIONAL_ROLE_BY_MODE = {
    "plan_review": "plan-reviewer",
    "criteria_alignment": "criteria-designer",
    "taskization": "taskizer",
    "taskization_draft": "taskizer",
    "taskization_commit": "taskizer",
    "worker": "worker",
    "validator": "validator",
    "repair": "integrator",
    "semantic_replay": "integrator",
    "resolution": "integrator",
}
PROFESSIONAL_ROLE_LIBRARY = {
    "Software Engineer": "software-engineer.md",
    "Data Scientist": "data-scientist.md",
    "ML Engineer": "ml-engineer.md",
    "Research Scientist": "research-scientist.md",
}
FUNCTIONAL_ROLE_LIBRARY = {
    "plan-reviewer": "plan-reviewer.md",
    "targeted-sidecar": "targeted-sidecar.md",
    "red-team reviewer": "red-team-reviewer.md",
    "criteria-designer": "criteria-designer.md",
    "user-alignment drafter": "user-alignment-drafter.md",
    "risk reviewer": "risk-reviewer.md",
    "taskizer": "taskizer.md",
    "dependency mapper": "dependency-mapper.md",
    "execution planner": "execution-planner.md",
    "worker": "worker.md",
    "validator": "validator.md",
    "independent reviewer": "independent-reviewer.md",
    "red-team validator": "red-team-validator.md",
    "integrator": "integrator.md",
}


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-") or "role"


def _dedupe_strings(items: list[object]) -> list[str]:
    values: list[str] = []
    seen: set[str] = set()
    for item in items:
        text = str(item or "").strip()
        if not text or text in seen:
            continue
        seen.add(text)
        values.append(text)
    return values


def resolve_roles_root(manifest: dict, runtime_root: Path) -> Path:
    repo_root = runtime_root.parent
    explicit = str(manifest.get("roles_root") or "").strip()
    if not explicit:
        return runtime_root / DEFAULT_ROLES_ROOT
    path = Path(explicit)
    if path.is_absolute():
        return path
    return repo_root / path


def task_professional_role(task: dict, task_spec: dict | None = None) -> str:
    for source in (task_spec or {}, task):
        value = str(source.get("professional_role") or "").strip()
        if value:
            return value
    return DEFAULT_PROFESSIONAL_ROLE


def _role_path(root: Path, kind: str, name: str) -> Path:
    if kind == "professional":
        filename = PROFESSIONAL_ROLE_LIBRARY.get(name) or f"{_slugify(name)}.md"
    else:
        filename = FUNCTIONAL_ROLE_LIBRARY.get(name) or f"{_slugify(name)}.md"
    return root / kind / filename


def stage_role_profile(mode: str, task_spec: dict) -> dict[str, object]:
    risk = task_spec.get("risk") or {}
    risk_profile = risk_process_profile(task_spec)
    risk_level = str(risk_profile.get("risk_level") or "medium").strip().lower()
    tripwire_sensitive = bool(risk.get("tripwire_sensitive"))

    if mode == "plan_review":
        support = [
            item
            for item in risk_profile.get("plan_review_roles", [])
            if str(item).strip() and str(item).strip() != "plan-reviewer"
        ]
        return {
            "functional_role": "plan-reviewer",
            "supporting_roles": support,
            "expected_artifact": "plan_review.json",
            "escalation_rule": "Escalate when the draft still has a plan flaw, boundary gap, or unresolved ambiguity.",
        }
    if mode == "criteria_alignment":
        support = ["user-alignment drafter"]
        if risk_level == "high" or tripwire_sensitive:
            support.append("risk reviewer")
        return {
            "functional_role": "criteria-designer",
            "supporting_roles": _dedupe_strings(support),
            "expected_artifact": "criteria_alignment.json",
            "escalation_rule": "Escalate when criteria cannot be aligned without changing risk, scope, or assumptions.",
        }
    if mode in {"taskization", "taskization_draft"}:
        return {
            "functional_role": "taskizer",
            "supporting_roles": ["dependency mapper", "execution planner"],
            "expected_artifact": "taskization_draft.json",
            "escalation_rule": "Escalate when draft taskization reveals a different Ralph-task boundary or dependency graph.",
        }
    if mode == "taskization_commit":
        return {
            "functional_role": "taskizer",
            "supporting_roles": ["dependency mapper", "execution planner"],
            "expected_artifact": "taskization_commit.json",
            "escalation_rule": "Escalate when committing taskization still implies criteria or boundary changes.",
        }
    if mode == "validator":
        support: list[str] = []
        if bool(risk_profile.get("independent_validation_required")):
            support.append("independent reviewer")
        if risk_level == "high":
            support.append("red-team validator")
        return {
            "functional_role": "validator",
            "supporting_roles": _dedupe_strings(support),
            "expected_artifact": "validator report",
            "escalation_rule": "Escalate instead of passing when evidence is incomplete or tripwires imply invalidation.",
        }
    if mode == "worker":
        return {
            "functional_role": "worker",
            "supporting_roles": [],
            "expected_artifact": "Ralph task report and optional parent report",
            "escalation_rule": "Escalate instead of changing the frozen spec or editing outside allowed write roots.",
        }
    if mode == "repair":
        return {
            "functional_role": "integrator",
            "supporting_roles": [],
            "expected_artifact": "repair report",
            "escalation_rule": "Escalate when the shared fix would change task boundaries or require a fresh worktree.",
        }
    if mode == "semantic_replay":
        return {
            "functional_role": "integrator",
            "supporting_roles": [],
            "expected_artifact": "semantic replay report",
            "escalation_rule": "Escalate when replay reveals a structural conflict instead of a local integration defect.",
        }
    if mode == "resolution":
        return {
            "functional_role": "integrator",
            "supporting_roles": [],
            "expected_artifact": "resolution report",
            "escalation_rule": "Escalate when no safe route exists without reopening the spec or changing direction.",
        }
    return {
        "functional_role": DEFAULT_FUNCTIONAL_ROLE_BY_MODE.get(mode, "worker"),
        "supporting_roles": [],
        "expected_artifact": "report",
        "escalation_rule": "Escalate when the current lane cannot continue safely.",
    }


def role_bundle(manifest: dict, task: dict, task_spec: dict, runtime_root: Path, mode: str) -> dict[str, object]:
    roles_root = resolve_roles_root(manifest, runtime_root)
    professional_role = task_professional_role(task, task_spec)
    stage_profile = stage_role_profile(mode, task_spec)
    functional_role = str(stage_profile.get("functional_role") or DEFAULT_FUNCTIONAL_ROLE_BY_MODE.get(mode, "worker")).strip()
    supporting_roles = _dedupe_strings(list(stage_profile.get("supporting_roles") or []))
    supporting_role_paths = [str(_role_path(roles_root, "functional", item)) for item in supporting_roles]
    return {
        "roles_root": str(roles_root),
        "professional_role": professional_role,
        "professional_role_path": str(_role_path(roles_root, "professional", professional_role)),
        "functional_role": functional_role,
        "functional_role_path": str(_role_path(roles_root, "functional", functional_role)),
        "supporting_roles": supporting_roles,
        "supporting_role_paths": supporting_role_paths,
        "expected_artifact": str(stage_profile.get("expected_artifact") or "report"),
        "escalation_rule": str(stage_profile.get("escalation_rule") or "Escalate when the lane cannot continue safely.").strip(),
        "role_bundle_label": f"{professional_role} + {functional_role}",
    }
