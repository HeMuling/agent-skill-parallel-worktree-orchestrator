#!/usr/bin/env python3
"""Materialize a standard repo-local `.orchestrator` runtime."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from spec_contract import (
    DEFAULT_SPEC_STATUS,
    DEFAULT_SPEC_VERSION,
    build_criteria_packet,
    build_freeze_artifact,
    build_task_spec,
    criteria_packet_path,
    current_task_spec_path,
    decision_log_path,
)
from role_contract import resolve_roles_root
from validate_manifest import (
    apply_manifest_defaults,
    build_manifest_review_items,
    build_manifest_review_notes,
    validate_manifest,
)


SCRIPT_FILES = [
    "bootstrap_runtime.py",
    "validate_manifest.py",
    "validate_report.py",
    "apply_supervisor_updates.py",
    "classify_merge_conflicts.py",
    "merge_surface.py",
    "route_repair.py",
    "role_contract.py",
    "render_supervisor_prompt.py",
    "render_status_snapshot.py",
    "render_manifest_review.py",
    "render_confirmation_request.py",
    "render_direction_change_request.py",
    "render_task_prompt.py",
    "manage_task_spec.py",
    "confirm_manifest_review.py",
    "confirm_task_spec.py",
    "confirm_direction_change.py",
    "tmux_codex_session.py",
    "cleanup_runtime.py",
    "spec_contract.py",
]
TEMPLATE_FILES = [
    "worker_prompt.md.tmpl",
    "validator_prompt.md.tmpl",
    "repair_prompt.md.tmpl",
    "semantic_replay_prompt.md.tmpl",
    "resolution_prompt.md.tmpl",
    "plan_review_prompt.md.tmpl",
    "criteria_alignment_prompt.md.tmpl",
    "taskization_prompt.md.tmpl",
    "taskization_commit_prompt.md.tmpl",
    "supervisor_prompt.md.tmpl",
]
NAME_REGISTRY_FILENAME = "name-registry.json"


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_text(path: Path, content: str, *, overwrite: bool) -> bool:
    if path.exists() and not overwrite:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return True


def _copy_text(src: Path, dst: Path, *, overwrite: bool) -> bool:
    return _write_text(dst, src.read_text(encoding="utf-8"), overwrite=overwrite)


def _materialize_role_files(assets_root: Path, roles_root: Path, *, overwrite: bool) -> list[str]:
    copied: list[str] = []
    role_assets_root = assets_root / "roles"
    if not role_assets_root.exists():
        return copied
    for src in sorted(role_assets_root.rglob("*.md")):
        dst = roles_root / src.relative_to(role_assets_root)
        if _copy_text(src, dst, overwrite=overwrite):
            copied.append(str(dst))
    return copied


def _render_template(template: str, values: dict[str, object]) -> str:
    rendered = template
    for key, value in values.items():
        rendered = rendered.replace(f"{{{{{key}}}}}", str(value))
    return rendered


def _task_runtime_names(task: dict, runtime_root: Path) -> dict[str, str]:
    semantic_name = str(task["semantic_name"])
    worktree_root = runtime_root / "worktrees"
    return {
        "semantic_name": semantic_name,
        "worktree": str(worktree_root / semantic_name),
        "repair_worktree": str(worktree_root / f"repair-{semantic_name}"),
        "replay_worktree": str(worktree_root / f"replay-{semantic_name}"),
        "branch": semantic_name,
        "repair_branch": f"repair-{semantic_name}",
        "replay_branch": f"replay-{semantic_name}",
        "session": f"task-{semantic_name}",
        "repair_session": f"repair-{semantic_name}",
        "replay_session": f"replay-{semantic_name}",
        "resolution_session": f"resolution-{semantic_name}",
    }


def _initial_task_state(task: dict, runtime_root: Path) -> dict:
    task_id = task["id"]
    first_ralph = task["ralph_tasks"][0]["id"]
    names = _task_runtime_names(task, runtime_root)
    prompt_dir = runtime_root / "prompts" / task_id
    report_dir = runtime_root / "reports" / task_id
    spec_dir = runtime_root / "specs" / task_id
    spec_path = spec_dir / f"{DEFAULT_SPEC_VERSION}.json"
    return {
        "status": "pending",
        "summary": "",
        "semantic_name": names["semantic_name"],
        "session": names["session"],
        "repair_session": names["repair_session"],
        "replay_session": names["replay_session"],
        "resolution_session": names["resolution_session"],
        "worktree": names["worktree"],
        "repair_worktree": names["repair_worktree"],
        "replay_worktree": names["replay_worktree"],
        "prompt_dir": str(prompt_dir),
        "report_dir": str(report_dir),
        "allowed_write_roots": [names["worktree"]],
        "current_ralph_task": first_ralph,
        "completed_ralph_tasks": [],
        "current_prompt_path": "",
        "current_prompt_mode": "",
        "current_prompt_fingerprint": "",
        "last_report_path": "",
        "last_report_mtime_ns": 0,
        "last_parent_report_path": "",
        "last_parent_report_mtime_ns": 0,
        "last_repair_report_path": "",
        "last_repair_report_mtime_ns": 0,
        "last_replay_report_path": "",
        "last_replay_report_mtime_ns": 0,
        "last_attempt": {
            "summary": "",
            "validation": [],
        },
        "needs_shared_fix": False,
        "blocker_summary": "",
        "branch": names["branch"],
        "repair_branch": names["repair_branch"],
        "replay_branch": names["replay_branch"],
        "conflicted_paths": [],
        "aligned_overlapping_paths": [],
        "shared_conflict_class": "",
        "supervisor_notes": "",
        "last_decision_id": "",
        "last_supervisor_report_path": "",
        "last_supervisor_report_mtime_ns": 0,
        "resolution_case_id": "",
        "resolution_case_fingerprint": "",
        "resolution_attempt_count": 0,
        "resolution_attempts": [],
        "last_resolution_report_path": "",
        "last_resolution_report_mtime_ns": 0,
        "last_plan_review_report_mtime_ns": 0,
        "last_criteria_alignment_report_mtime_ns": 0,
        "last_taskization_report_mtime_ns": 0,
        "last_taskization_draft_report_mtime_ns": 0,
        "last_taskization_commit_report_mtime_ns": 0,
        "spec_status": DEFAULT_SPEC_STATUS,
        "spec_version": DEFAULT_SPEC_VERSION,
        "frozen_spec_path": str(spec_path),
        "current_task_spec_path": str(spec_dir / "task_spec.json"),
        "draft_spec_path": "",
        "planning_stage": "",
        "last_freeze_artifact_path": str(spec_dir / f"{DEFAULT_SPEC_VERSION}.freeze.json"),
        "last_plan_review_artifact_path": "",
        "last_criteria_alignment_artifact_path": "",
        "last_taskization_artifact_path": "",
        "last_taskization_draft_artifact_path": "",
        "last_taskization_commit_artifact_path": "",
        "last_criteria_packet_path": str(report_dir / "criteria_packet.json"),
        "last_validation_report_path": str(report_dir / "validation_report.json"),
        "decision_log_path": str(report_dir / "decision_log.md"),
        "spec_user_confirmed": False,
        "confirmation_required": True,
        "confirmation_reason": "initial_frozen_spec",
        "last_confirmation_at": "",
        "last_confirmation_note": "",
        "last_confirmation_request_json_path": "",
        "last_confirmation_request_md_path": "",
        "last_confirmation_request_fingerprint": "",
        "direction_change_confirmation_required": False,
        "direction_change_reason": "",
        "pending_direction_change_action": "",
        "pending_direction_change_source": "",
        "pending_direction_change_summary": "",
        "pending_direction_change_report_path": "",
        "last_direction_change_request_json_path": "",
        "last_direction_change_request_md_path": "",
        "last_direction_change_request_fingerprint": "",
        "direction_change_confirmed_at": "",
        "direction_change_confirmation_source": "",
        "direction_change_confirmation_note": "",
        "spec_invalidated_reason": "",
        "resolution_scope": "execution",
        "last_validator_report_path": "",
        "last_validator_report_mtime_ns": 0,
        "last_validator_outcome": "",
        "inconclusive_count": 0,
        "validator_pending": False,
        "pending_commit": "",
        "candidate_actions": [],
        "supervisor_updates_pending": [],
        "last_supervisor_apply_path": "",
        "last_supervisor_apply_commit": "",
        "local_remediation_sequence": 0,
        "active_local_remediation": {},
        "local_remediation_history": [],
        "last_local_remediation_report_path": "",
        "last_merge_report_path": "",
        "merge_commit": "",
        "fresh_worktree_generation": 0,
        "fresh_worktree_history": [],
        "last_fresh_worktree_report_path": "",
        "ralph_commits": {},
        "parent_ready_to_merge": False,
        "merged_at": "",
        "complete_at": "",
        "last_dispatched_prompt_path": "",
        "last_dispatched_prompt_mode": "",
        "last_dispatched_prompt_fingerprint": "",
    }


def _initial_state(manifest: dict, runtime_root: Path, manifest_review: dict) -> dict:
    review_required = bool(manifest_review.get("required", True))
    return {
        "project": manifest["project"],
        "runtime_root": str(runtime_root),
        "name_registry_path": str(runtime_root / NAME_REGISTRY_FILENAME),
        "supervisor_session": "orch-supervisor",
        "repo_root_dirty": False,
        "supervisor_notes": "",
        "manifest_review_required": review_required,
        "manifest_review_items": manifest_review.get("items") or [],
        "manifest_review_notes": manifest_review.get("notes") or [],
        "manifest_review_completed_at": "",
        "manifest_review_confirmation_source": "",
        "manifest_review_confirmation_note": "",
        "last_manifest_review_request_json_path": "",
        "last_manifest_review_request_md_path": "",
        "last_manifest_review_request_fingerprint": "",
        "manifest_review": {
            "emitted": False,
            "resolution": "pending" if review_required else "explicit_continue",
            "window_closed": not review_required,
            "request_json_path": "",
            "request_md_path": "",
            "fingerprint": "",
            "emitted_at": "",
            "resolved_at": "",
            "confirmation_source": "",
            "confirmation_note": "",
        },
        "tasks": {
            task["id"]: _initial_task_state(task, runtime_root) for task in manifest.get("tasks", [])
        },
    }


def _name_registry(manifest: dict, runtime_root: Path) -> dict:
    tasks: dict[str, dict[str, str]] = {}
    semantic_to_task_id: dict[str, str] = {}
    for task in manifest.get("tasks", []):
        names = _task_runtime_names(task, runtime_root)
        task_id = str(task["id"])
        semantic_name = names["semantic_name"]
        semantic_to_task_id[semantic_name] = task_id
        tasks[task_id] = {
            "task_id": task_id,
            "semantic_name": semantic_name,
            "task_title": str(task.get("title") or ""),
            "parent_worktree_path": names["worktree"],
            "parent_branch": names["branch"],
            "session": names["session"],
            "repair_worktree_path": names["repair_worktree"],
            "repair_branch": names["repair_branch"],
            "repair_session": names["repair_session"],
            "replay_worktree_path": names["replay_worktree"],
            "replay_branch": names["replay_branch"],
            "replay_session": names["replay_session"],
            "resolution_session": names["resolution_session"],
        }
    return {
        "runtime_root": str(runtime_root),
        "tasks": tasks,
        "semantic_to_task_id": semantic_to_task_id,
    }


def _background_markdown(manifest: dict) -> str:
    background = manifest.get("background") or []
    if background:
        lines = ["# Project Background", ""]
        lines.extend(f"- {item}" for item in background)
        lines.append("")
        return "\n".join(lines)
    return "# Project Background\n\nAdd repo-wide context that every rendered prompt should inherit.\n"


def _supervisor_notes_markdown() -> str:
    return "# Supervisor Notes\n\nAdd control-plane guidance that should be injected into rendered prompts.\n"


def _materialize_initial_specs(manifest: dict, runtime_root: Path) -> list[str]:
    written: list[str] = []
    specs_root = runtime_root / "specs"
    for task in manifest.get("tasks", []):
        spec_dir = specs_root / task["id"]
        spec_dir.mkdir(parents=True, exist_ok=True)
        spec_path = spec_dir / f"{DEFAULT_SPEC_VERSION}.json"
        current_spec_path = current_task_spec_path(runtime_root, task["id"])
        freeze_path = spec_dir / f"{DEFAULT_SPEC_VERSION}.freeze.json"
        if not spec_path.exists():
            spec = build_task_spec(task, spec_version=DEFAULT_SPEC_VERSION, spec_status=DEFAULT_SPEC_STATUS)
            _write_text(
                spec_path,
                json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
                overwrite=False,
            )
            written.append(str(spec_path))
        else:
            spec = _load_json(spec_path)
        if not current_spec_path.exists():
            _write_text(
                current_spec_path,
                json.dumps(spec, ensure_ascii=False, indent=2) + "\n",
                overwrite=False,
            )
            written.append(str(current_spec_path))
        if not freeze_path.exists():
            freeze_artifact = build_freeze_artifact(task, spec, spec_path)
            _write_text(
                freeze_path,
                json.dumps(freeze_artifact, ensure_ascii=False, indent=2) + "\n",
                overwrite=False,
            )
            written.append(str(freeze_path))
        criteria_packet = build_criteria_packet(
            task,
            spec,
            task_spec_path=str(current_spec_path),
            frozen_spec_path=str(spec_path),
            decision_log_path=str(decision_log_path(runtime_root, task["id"])),
        )
        criteria_packet_file = criteria_packet_path(runtime_root, task["id"])
        if not criteria_packet_file.exists():
            _write_text(
                criteria_packet_file,
                json.dumps(criteria_packet, ensure_ascii=False, indent=2) + "\n",
                overwrite=False,
            )
            written.append(str(criteria_packet_file))
        log_path = decision_log_path(runtime_root, task["id"])
        if not log_path.exists():
            _write_text(
                log_path,
                "\n".join(
                    [
                        f"# Decision Log: {task['id']}",
                        "",
                        "- bootstrap: initialized task-spec and criteria packet artifacts",
                        "",
                    ]
                ),
                overwrite=False,
            )
            written.append(str(log_path))
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Path to manifest.json")
    parser.add_argument(
        "--refresh-assets",
        action="store_true",
        help="Overwrite materialized runtime scripts/templates/supervisor loop with the latest skill versions",
    )
    args = parser.parse_args()

    validate_manifest(args.manifest)
    original_manifest = _load_json(args.manifest)
    manifest = apply_manifest_defaults(original_manifest)
    runtime_root = Path(manifest["workdir"])
    runtime_root.mkdir(parents=True, exist_ok=True)

    dirs = [
        runtime_root / "prompts",
        runtime_root / "prompts" / "supervisor",
        runtime_root / "reports",
        runtime_root / "reports" / "supervisor",
        runtime_root / "logs",
        runtime_root / "worktrees",
        runtime_root / "specs",
        runtime_root / "templates",
        runtime_root / "scripts",
        runtime_root / "context",
    ]
    for directory in dirs:
        directory.mkdir(parents=True, exist_ok=True)

    for task in manifest.get("tasks", []):
        (runtime_root / "prompts" / task["id"]).mkdir(parents=True, exist_ok=True)
        (runtime_root / "reports" / task["id"]).mkdir(parents=True, exist_ok=True)

    skill_root = Path(__file__).resolve().parent.parent
    scripts_root = skill_root / "scripts"
    assets_root = skill_root / "assets"

    copied_scripts = []
    for name in SCRIPT_FILES:
        src = scripts_root / name
        dst = runtime_root / "scripts" / name
        if _copy_text(src, dst, overwrite=args.refresh_assets):
            copied_scripts.append(str(dst))

    copied_templates = []
    for name in TEMPLATE_FILES:
        src = assets_root / name
        dst = runtime_root / "templates" / name
        if _copy_text(src, dst, overwrite=args.refresh_assets):
            copied_templates.append(str(dst))
    roles_root = resolve_roles_root(manifest, runtime_root)
    copied_role_files = _materialize_role_files(assets_root, roles_root, overwrite=args.refresh_assets)

    supervisor_template = (scripts_root / "supervisor_loop.py.tmpl").read_text(encoding="utf-8")
    supervisor_text = _render_template(
        supervisor_template,
        {
            "manifest_path": str(runtime_root / "manifest.json"),
            "state_path": str(runtime_root / "runtime-state.json"),
            "runtime_root": str(runtime_root),
            "socket_path": str(runtime_root / "tmux.sock"),
            "interval_seconds": int(manifest["supervisor"]["interval_seconds"]),
        },
    )
    supervisor_written = _write_text(
        runtime_root / "supervisor_loop.py",
        supervisor_text,
        overwrite=args.refresh_assets,
    )

    manifest_written = _write_text(
        runtime_root / "manifest.json",
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        overwrite=True,
    )
    written_specs = _materialize_initial_specs(manifest, runtime_root)
    _write_text(
        runtime_root / NAME_REGISTRY_FILENAME,
        json.dumps(_name_registry(manifest, runtime_root), ensure_ascii=False, indent=2) + "\n",
        overwrite=True,
    )

    state_path = runtime_root / "runtime-state.json"
    state_initialized = False
    if not state_path.exists():
        manifest_review = {
            "required": True,
            "items": build_manifest_review_items(original_manifest, manifest),
            "notes": build_manifest_review_notes(manifest),
        }
        state = _initial_state(manifest, runtime_root, manifest_review)
        _write_text(state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n", overwrite=False)
        state_initialized = True

    _write_text(
        runtime_root / "context" / "project_background.md",
        _background_markdown(manifest),
        overwrite=False,
    )
    _write_text(
        runtime_root / "context" / "supervisor_notes.md",
        _supervisor_notes_markdown(),
        overwrite=False,
    )

    result = {
        "runtime_root": str(runtime_root),
        "roles_root": str(roles_root),
        "standard_root": runtime_root.name == ".orchestrator",
        "name_registry_path": str(runtime_root / NAME_REGISTRY_FILENAME),
        "manifest_written": manifest_written,
        "state_initialized": state_initialized,
        "specs_initialized": written_specs,
        "scripts_updated": copied_scripts,
        "templates_updated": copied_templates,
        "role_files_updated": copied_role_files,
        "supervisor_loop_updated": supervisor_written,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
