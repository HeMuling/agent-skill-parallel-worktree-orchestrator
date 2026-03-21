import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Union


REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def run_script(script_name: str, *args: object, parse_json: bool = True) -> Union[dict, str]:
    command = [sys.executable, str(SCRIPTS_DIR / script_name), *[str(arg) for arg in args]]
    result = subprocess.run(
        command,
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"{script_name} failed with exit code {result.returncode}: {result.stderr}")
    if not parse_json:
        return result.stdout
    return json.loads(result.stdout)


def run_git(repo_root: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo_root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


def bootstrap_manifest_payload(runtime_root: Path) -> dict:
    return {
        "project": "demo",
        "repo": "example/demo",
        "base_branch": "main",
        "workdir": str(runtime_root),
        "supervisor": {
            "interval_seconds": 30,
            "max_parallel_tasks": 2,
            "allow_manual_review": False,
            "status_snapshot": True,
            "notifications": True,
        },
        "file_classes": {
            "class_a": ["notes/"],
            "class_b": ["scripts/"],
            "class_c": ["tests/"],
        },
        "merge_policy": {
            "task_commit_policy": "one_commit_per_ralph_task",
            "stale_branch_ttl_minutes": 120,
            "dirty_repo_root": "defer",
            "shared_doc_resolution": "supervisor_prefer",
            "shared_infra_conflict": "semantic_replay",
        },
        "repair_policy": {
            "task_local_retry_limit": 1,
            "shared_fix_mode": "dedicated_repair_worktree",
            "repair_consume_mode": "supervisor_required",
        },
        "tasks": [
            {
                "id": "t1",
                "title": "Demo task",
                "semantic_name": "demo-task",
                "dependsOn": [],
                "acceptance_criteria": ["Task is implemented"],
                "rejection_criteria": ["Task changes unrelated subsystems"],
                "review_checklist": [{"item": "Check behavior", "level": "required"}],
                "evidence_required": ["Test output"],
                "non_goals": ["Rewrite the whole system"],
                "assumptions": ["Main branch is current"],
                "remediation_policy": {"implementation_defect": "same_worktree_remediation_ralph"},
                "risk_level": "medium",
                "tripwire_sensitive": False,
                "completion_criteria": ["Worktree is clean"],
                "ralph_tasks": [
                    {
                        "id": "t1-r1",
                        "title": "Implement demo task",
                        "gates": ["tests"],
                        "acceptance_criteria": ["Feature works"],
                        "evidence_required": ["Passing test output"],
                        "stop_conditions": ["Spec invalidated"],
                    }
                ],
            }
        ],
    }


class RouteRepairScriptTests(unittest.TestCase):
    def test_invalidated_structural_failure_launches_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            task_state = tmp / "task-state.json"
            validator_report = tmp / "validator-report.json"

            write_json(manifest, {"merge_policy": {"task_commit_policy": "one_commit_per_ralph_task"}})
            write_json(task_state, {"status": "blocked", "resolution_scope": "execution"})
            write_json(validator_report, {"outcome": "invalidated", "failure_scope": "structural"})

            result = run_script(
                "route_repair.py",
                "--manifest",
                manifest,
                "--task-state",
                task_state,
                "--validator-report",
                validator_report,
            )

        self.assertEqual(result["next_action"], "launch_resolution")
        self.assertIn("invalidated result requires spec or structural resolution", result["reasons"])

    def test_review_failed_shared_infra_launches_semantic_replay(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            task_state = tmp / "task-state.json"
            validator_report = tmp / "validator-report.json"

            write_json(manifest, {"merge_policy": {"task_commit_policy": "one_commit_per_ralph_task"}})
            write_json(task_state, {"status": "blocked", "blocker_scope": "shared_infra"})
            write_json(validator_report, {"outcome": "review_failed"})

            result = run_script(
                "route_repair.py",
                "--manifest",
                manifest,
                "--task-state",
                task_state,
                "--validator-report",
                validator_report,
            )

        self.assertEqual(result["next_action"], "launch_semantic_replay")
        self.assertIn("shared infra conflict requires semantic replay", result["reasons"])

    def test_ready_repair_report_is_consumed_before_other_routes(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            task_state = tmp / "task-state.json"
            repair_report = tmp / "repair-report.json"

            write_json(manifest, {"merge_policy": {"task_commit_policy": "one_commit_per_ralph_task"}})
            write_json(task_state, {"status": "blocked", "needs_shared_fix": True})
            write_json(repair_report, {"status": "ready_to_retry"})

            result = run_script(
                "route_repair.py",
                "--manifest",
                manifest,
                "--task-state",
                task_state,
                "--repair-report",
                repair_report,
            )

        self.assertEqual(result["next_action"], "consume_repair")
        self.assertIn("repair report is ready to consume", result["reasons"])

    def test_retry_local_without_commit_is_follow_up_same_session(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            task_state = tmp / "task-state.json"
            validator_report = tmp / "validator-report.json"

            write_json(manifest, {"merge_policy": {"task_commit_policy": "one_commit_per_ralph_task"}})
            write_json(task_state, {"status": "blocked"})
            write_json(validator_report, {"outcome": "review_failed", "failure_scope": "local"})

            result = run_script(
                "route_repair.py",
                "--manifest",
                manifest,
                "--task-state",
                task_state,
                "--validator-report",
                validator_report,
            )

        self.assertEqual(result["next_action"], "retry_local")
        self.assertEqual(result["local_remediation_mode"], "follow_up_same_session")

    def test_retry_local_with_pending_commit_is_same_worktree_remediation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            task_state = tmp / "task-state.json"
            validator_report = tmp / "validator-report.json"

            write_json(manifest, {"merge_policy": {"task_commit_policy": "one_commit_per_ralph_task"}})
            write_json(task_state, {"status": "blocked", "pending_commit": "abc1234"})
            write_json(validator_report, {"outcome": "review_failed", "failure_scope": "local"})

            result = run_script(
                "route_repair.py",
                "--manifest",
                manifest,
                "--task-state",
                task_state,
                "--validator-report",
                validator_report,
            )

        self.assertEqual(result["next_action"], "retry_local")
        self.assertEqual(result["local_remediation_mode"], "same_worktree_remediation")


class ClassifyMergeConflictsScriptTests(unittest.TestCase):
    def test_class_a_conflict_prefers_auto_resolve_doc(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"

            write_json(
                manifest,
                {
                    "supervisor": {"allow_manual_review": False},
                    "file_classes": {
                        "class_a": ["notes/"],
                        "class_b": ["scripts/"],
                        "class_c": ["tests/"],
                    },
                },
            )

            result = run_script(
                "classify_merge_conflicts.py",
                "--manifest",
                manifest,
                "notes/sub-designs/05-remediation-and-merge-surface.md",
                "tests/test_control_plane_scripts.py",
            )

        self.assertEqual(result["overall_action"], "auto_resolve_doc")
        self.assertEqual(result["conflicts"][0]["class"], "class_a")
        self.assertEqual(result["conflicts"][0]["action"], "auto_resolve_doc")

    def test_unknown_conflict_without_manual_review_launches_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"

            write_json(
                manifest,
                {
                    "supervisor": {"allow_manual_review": False},
                    "file_classes": {
                        "class_a": ["notes/"],
                        "class_b": ["scripts/"],
                        "class_c": ["tests/"],
                    },
                },
            )

            result = run_script(
                "classify_merge_conflicts.py",
                "--manifest",
                manifest,
                "unknown/path.txt",
            )

        self.assertEqual(result["overall_action"], "launch_resolution")
        self.assertEqual(result["conflicts"][0]["action"], "launch_resolution")

    def test_dirty_repo_root_forces_defer(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"

            write_json(
                manifest,
                {
                    "supervisor": {"allow_manual_review": True},
                    "file_classes": {"class_c": ["src/"]},
                },
            )

            result = run_script(
                "classify_merge_conflicts.py",
                "--manifest",
                manifest,
                "--repo-root-dirty",
                "src/example.py",
            )

        self.assertEqual(result["overall_action"], "defer_dirty_root")
        self.assertTrue(result["repo_root_dirty"])


class MergeSurfaceScriptTests(unittest.TestCase):
    def _init_repo(self, repo_root: Path) -> None:
        run_git(repo_root, "init")
        run_git(repo_root, "config", "user.name", "Codex Test")
        run_git(repo_root, "config", "user.email", "codex@example.com")
        run_git(repo_root, "checkout", "-b", "main")

    def test_merge_surface_marks_aligned_overlap_as_non_conflicting(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            repo.mkdir()
            self._init_repo(repo)
            doc_path = repo / "notes" / "shared.md"
            doc_path.parent.mkdir(parents=True, exist_ok=True)
            doc_path.write_text("base\n", encoding="utf-8")
            run_git(repo, "add", "notes/shared.md")
            run_git(repo, "commit", "-m", "base")

            run_git(repo, "checkout", "-b", "feature")
            doc_path.write_text("aligned update\n", encoding="utf-8")
            run_git(repo, "commit", "-am", "feature update")

            run_git(repo, "checkout", "main")
            doc_path.write_text("aligned update\n", encoding="utf-8")
            run_git(repo, "commit", "-am", "main update")

            result = run_script(
                "merge_surface.py",
                "--repo-root",
                repo,
                "--left-ref",
                "HEAD",
                "--right-ref",
                "feature",
                "notes/shared.md",
            )

        self.assertEqual(result["aligned_paths"], ["notes/shared.md"])
        self.assertEqual(result["conflicted_paths"], [])

    def test_merge_surface_keeps_real_content_conflicts(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            repo = Path(tmpdir) / "repo"
            repo.mkdir()
            self._init_repo(repo)
            doc_path = repo / "notes" / "shared.md"
            doc_path.parent.mkdir(parents=True, exist_ok=True)
            doc_path.write_text("base\n", encoding="utf-8")
            run_git(repo, "add", "notes/shared.md")
            run_git(repo, "commit", "-m", "base")

            run_git(repo, "checkout", "-b", "feature")
            doc_path.write_text("feature update\n", encoding="utf-8")
            run_git(repo, "commit", "-am", "feature update")

            run_git(repo, "checkout", "main")
            doc_path.write_text("main update\n", encoding="utf-8")
            run_git(repo, "commit", "-am", "main update")

            result = run_script(
                "merge_surface.py",
                "--repo-root",
                repo,
                "--left-ref",
                "HEAD",
                "--right-ref",
                "feature",
                "notes/shared.md",
            )

        self.assertEqual(result["aligned_paths"], [])
        self.assertEqual(result["conflicted_paths"], ["notes/shared.md"])


class BootstrapRuntimeScriptTests(unittest.TestCase):
    def test_bootstrap_places_default_roles_root_under_runtime_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            runtime_root = tmp / ".orchestrator"
            manifest = tmp / "manifest.json"
            write_json(manifest, bootstrap_manifest_payload(runtime_root))

            result = run_script("bootstrap_runtime.py", "--manifest", manifest)

            expected_roles_root = runtime_root / "orchestrator_roles"
            self.assertEqual(result["roles_root"], str(expected_roles_root))
            self.assertTrue(expected_roles_root.exists())
            self.assertTrue((expected_roles_root / "professional").exists())
            self.assertTrue((expected_roles_root / "functional").exists())
            self.assertTrue(result["role_files_updated"])
            self.assertTrue(
                all(Path(path).is_relative_to(expected_roles_root) for path in result["role_files_updated"])
            )


class ConfirmationScriptTests(unittest.TestCase):
    def test_render_manifest_review_and_confirm_manifest_review(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"

            write_json(
                manifest,
                {
                    "project": "demo",
                    "workdir": str(tmp),
                    "tasks": [{"id": "task-1", "risk_level": "high", "tripwire_sensitive": True}],
                },
            )
            write_json(
                state,
                {
                    "manifest_review_required": True,
                    "manifest_review_items": [
                        {
                            "field_path": "model",
                            "summary": "Default agent model for the orchestration run",
                            "current_value": "gpt-5.4",
                            "review_reason": "defaulted",
                        }
                    ],
                    "manifest_review_notes": ["Tripwire-sensitive tasks are present: task-1"],
                },
            )

            rendered = run_script(
                "render_manifest_review.py",
                "--manifest",
                manifest,
                "--state",
                state,
            )
            request_json = Path(rendered["json_path"])
            request_md = Path(rendered["md_path"])
            packet = json.loads(request_json.read_text(encoding="utf-8"))
            rendered_state = json.loads(state.read_text(encoding="utf-8"))

            confirmed = run_script(
                "confirm_manifest_review.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--note",
                "reviewed defaults",
                "--source",
                "operator-session",
            )
            updated_state = json.loads(state.read_text(encoding="utf-8"))
            self.assertTrue(request_json.exists())
            self.assertTrue(request_md.exists())
            self.assertEqual(packet["artifact_kind"], "manifest_review_request")
            self.assertEqual(packet["items"][0]["field_path"], "model")
            self.assertEqual(packet["description"], "Confirm whether the orchestrator should continue with the current/default manifest settings and task setup.")
            self.assertEqual(packet["task_plan"][0]["task_id"], "task-1")
            self.assertEqual(rendered_state["last_manifest_review_request_json_path"], str(request_json))
            self.assertEqual(rendered_state["last_manifest_review_request_md_path"], str(request_md))
            self.assertEqual(rendered_state["last_manifest_review_request_fingerprint"], rendered["fingerprint"])
            self.assertTrue(rendered_state["manifest_review"]["emitted"])
            self.assertEqual(rendered_state["manifest_review"]["resolution"], "pending")
            self.assertFalse(rendered_state["manifest_review"]["window_closed"])
            self.assertFalse(updated_state["manifest_review_required"])
            self.assertEqual(updated_state["manifest_review"]["resolution"], "explicit_continue")
            self.assertTrue(updated_state["manifest_review"]["window_closed"])
            self.assertEqual(updated_state["manifest_review_confirmation_note"], "reviewed defaults")
            self.assertEqual(confirmed["confirmation_source"], "operator-session")

    def test_confirm_manifest_review_supports_default_continue_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"

            write_json(manifest, {"project": "demo", "workdir": str(tmp), "tasks": []})
            write_json(
                state,
                {
                    "manifest_review_required": True,
                    "manifest_review": {
                        "emitted": True,
                        "resolution": "pending",
                        "window_closed": False,
                        "request_json_path": str(tmp / "reports" / "operator" / "manifest_review.json"),
                        "request_md_path": str(tmp / "prompts" / "operator" / "manifest_review.md"),
                        "fingerprint": "abc123",
                        "emitted_at": "2026-03-22T00:00:00Z",
                        "resolved_at": "",
                        "confirmation_source": "",
                        "confirmation_note": "",
                    },
                },
            )

            result = run_script(
                "confirm_manifest_review.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--resolution",
                "default_continue",
                "--source",
                "runtime-default",
            )

            updated_state = json.loads(state.read_text(encoding="utf-8"))

        self.assertFalse(updated_state["manifest_review_required"])
        self.assertEqual(updated_state["manifest_review"]["resolution"], "default_continue")
        self.assertTrue(updated_state["manifest_review"]["window_closed"])
        self.assertEqual(updated_state["manifest_review_confirmation_source"], "runtime-default")
        self.assertEqual(result["resolution"], "default_continue")

    def test_render_confirmation_request_updates_task_state_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            payload = bootstrap_manifest_payload(tmp)
            write_json(manifest, payload)
            write_json(
                state,
                {
                    "tasks": {
                        "t1": {
                            "status": "blocked",
                            "spec_status": "frozen",
                            "spec_version": "v0001",
                            "confirmation_required": True,
                            "confirmation_reason": "initial_frozen_spec",
                        }
                    }
                },
            )

            rendered = run_script(
                "render_confirmation_request.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--task-id",
                "t1",
            )

            updated_state = json.loads(state.read_text(encoding="utf-8"))
            task_state = updated_state["tasks"]["t1"]

        self.assertEqual(task_state["last_confirmation_request_json_path"], rendered["json_path"])
        self.assertEqual(task_state["last_confirmation_request_md_path"], rendered["md_path"])
        self.assertEqual(task_state["last_confirmation_request_fingerprint"], rendered["fingerprint"])

    def test_render_direction_change_request_updates_task_state_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            payload = bootstrap_manifest_payload(tmp)
            write_json(manifest, payload)
            write_json(
                state,
                {
                    "tasks": {
                        "t1": {
                            "status": "blocked",
                            "spec_status": "frozen",
                            "spec_version": "v0001",
                            "direction_change_confirmation_required": True,
                            "pending_direction_change_action": "require_fresh_worktree",
                            "pending_direction_change_source": "validator",
                            "pending_direction_change_summary": "Fresh worktree required after invalidation",
                        }
                    }
                },
            )

            rendered = run_script(
                "render_direction_change_request.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--task-id",
                "t1",
            )

            updated_state = json.loads(state.read_text(encoding="utf-8"))
            task_state = updated_state["tasks"]["t1"]

        self.assertEqual(task_state["last_direction_change_request_json_path"], rendered["json_path"])
        self.assertEqual(task_state["last_direction_change_request_md_path"], rendered["md_path"])
        self.assertEqual(task_state["last_direction_change_request_fingerprint"], rendered["fingerprint"])

    def test_confirm_task_spec_marks_freeze_artifact_and_unblocks_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            freeze_path = tmp / "specs" / "task-1" / "v0002.freeze.json"

            write_json(
                manifest,
                {
                    "workdir": str(tmp),
                    "tasks": [{"id": "task-1", "title": "Task 1", "ralph_tasks": []}],
                },
            )
            write_json(
                state,
                {
                    "tasks": {
                        "task-1": {
                            "status": "blocked",
                            "candidate_actions": ["confirm_frozen_spec"],
                            "spec_version": "v0002",
                            "confirmation_required": True,
                            "last_freeze_artifact_path": str(freeze_path),
                        }
                    }
                },
            )
            write_json(
                freeze_path,
                {
                    "artifact_kind": "spec_freeze",
                    "task_id": "task-1",
                    "spec_version": "v0002",
                    "frozen_spec_path": str(tmp / "specs" / "task-1" / "task_spec.json"),
                    "user_confirmed": False,
                },
            )

            result = run_script(
                "confirm_task_spec.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--task-id",
                "task-1",
                "--note",
                "approved for execution",
                "--source",
                "operator-session",
            )

            updated_state = json.loads(state.read_text(encoding="utf-8"))
            updated_freeze = json.loads(freeze_path.read_text(encoding="utf-8"))

        task_state = updated_state["tasks"]["task-1"]
        self.assertEqual(result["task_id"], "task-1")
        self.assertTrue(updated_freeze["user_confirmed"])
        self.assertEqual(updated_freeze["confirmation_note"], "approved for execution")
        self.assertEqual(updated_freeze["confirmation_source"], "operator-session")
        self.assertFalse(task_state["confirmation_required"])
        self.assertTrue(task_state["spec_user_confirmed"])
        self.assertEqual(task_state["status"], "pending")
        self.assertEqual(task_state["candidate_actions"], [])

    def test_confirm_direction_change_clears_gate_and_unblocks_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"

            write_json(manifest, {"tasks": [{"id": "task-1"}]})
            write_json(
                state,
                {
                    "tasks": {
                        "task-1": {
                            "status": "blocked",
                            "candidate_actions": ["confirm_direction_change"],
                            "direction_change_confirmation_required": True,
                            "pending_direction_change_action": "require_fresh_worktree",
                        }
                    }
                },
            )

            result = run_script(
                "confirm_direction_change.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--task-id",
                "task-1",
                "--note",
                "take the fresh worktree path",
                "--source",
                "operator-session",
            )

            updated_state = json.loads(state.read_text(encoding="utf-8"))

        task_state = updated_state["tasks"]["task-1"]
        self.assertEqual(result["task_id"], "task-1")
        self.assertEqual(result["pending_direction_change_action"], "require_fresh_worktree")
        self.assertFalse(task_state["direction_change_confirmation_required"])
        self.assertEqual(task_state["direction_change_confirmation_note"], "take the fresh worktree path")
        self.assertEqual(task_state["direction_change_confirmation_source"], "operator-session")
        self.assertEqual(task_state["status"], "pending")
        self.assertEqual(task_state["candidate_actions"], [])


class StatusSnapshotScriptTests(unittest.TestCase):
    def test_status_snapshot_sees_manifest_review_packet_after_manual_render(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            json_out = tmp / "status_snapshot.json"
            md_out = tmp / "status_snapshot.md"

            write_json(
                manifest,
                {
                    "project": "demo",
                    "workdir": str(tmp),
                    "tasks": [{"id": "task-1", "risk_level": "high", "tripwire_sensitive": True}],
                },
            )
            write_json(
                state,
                {
                    "manifest_review_required": True,
                    "manifest_review_items": [
                        {
                            "field_path": "model",
                            "summary": "Default agent model for the orchestration run",
                            "current_value": "gpt-5.4",
                            "review_reason": "defaulted",
                        }
                    ],
                    "manifest_review_notes": ["Tripwire-sensitive tasks are present: task-1"],
                    "tasks": {},
                },
            )

            rendered = run_script(
                "render_manifest_review.py",
                "--manifest",
                manifest,
                "--state",
                state,
            )
            run_script(
                "render_status_snapshot.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--json-out",
                json_out,
                "--md-out",
                md_out,
                parse_json=False,
            )
            snapshot = json.loads(json_out.read_text(encoding="utf-8"))

        gate = snapshot["operator_gates"][0]
        self.assertEqual(gate["kind"], "manifest_review")
        self.assertEqual(gate["request_json_path"], rendered["json_path"])
        self.assertEqual(gate["request_md_path"], rendered["md_path"])

    def test_status_snapshot_hides_downstream_gates_while_manifest_review_pending(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            json_out = tmp / "status_snapshot.json"
            md_out = tmp / "status_snapshot.md"

            write_json(
                manifest,
                {
                    "project": "demo",
                    "tasks": [{"id": "task-1", "title": "Task 1", "ralph_tasks": []}],
                },
            )
            write_json(
                state,
                {
                    "manifest_review_required": True,
                    "manifest_review": {
                        "emitted": True,
                        "resolution": "pending",
                        "window_closed": False,
                        "request_json_path": str(tmp / "reports" / "operator" / "manifest_review.json"),
                        "request_md_path": str(tmp / "prompts" / "operator" / "manifest_review.md"),
                        "fingerprint": "abc123",
                        "emitted_at": "2026-03-22T00:00:00Z",
                        "resolved_at": "",
                        "confirmation_source": "",
                        "confirmation_note": "",
                    },
                    "tasks": {
                        "task-1": {
                            "status": "blocked",
                            "spec_status": "frozen",
                            "spec_version": "v0001",
                            "confirmation_required": True,
                            "last_confirmation_request_json_path": str(
                                tmp / "reports" / "task-1" / "confirmation_request.json"
                            ),
                            "last_confirmation_request_md_path": str(
                                tmp / "prompts" / "task-1" / "confirmation_request.md"
                            ),
                            "direction_change_confirmation_required": True,
                            "last_direction_change_request_json_path": str(
                                tmp / "reports" / "task-1" / "direction_change_request.json"
                            ),
                            "last_direction_change_request_md_path": str(
                                tmp / "prompts" / "task-1" / "direction_change_request.md"
                            ),
                        }
                    },
                },
            )

            run_script(
                "render_status_snapshot.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--json-out",
                json_out,
                "--md-out",
                md_out,
                parse_json=False,
            )
            snapshot = json.loads(json_out.read_text(encoding="utf-8"))

        self.assertEqual([gate["kind"] for gate in snapshot["operator_gates"]], ["manifest_review"])

    def test_status_snapshot_lists_operator_gates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            manifest = tmp / "manifest.json"
            state = tmp / "runtime-state.json"
            json_out = tmp / "status_snapshot.json"
            md_out = tmp / "status_snapshot.md"

            write_json(
                manifest,
                {
                    "project": "demo",
                    "tasks": [{"id": "task-1", "title": "Task 1", "ralph_tasks": []}],
                },
            )
            write_json(
                state,
                {
                    "manifest_review_required": False,
                    "manifest_review_completed_at": "2026-03-22T00:00:00Z",
                    "manifest_review": {
                        "emitted": True,
                        "resolution": "default_continue",
                        "window_closed": True,
                        "request_json_path": str(tmp / "reports" / "operator" / "manifest_review.json"),
                        "request_md_path": str(tmp / "prompts" / "operator" / "manifest_review.md"),
                        "fingerprint": "abc123",
                        "emitted_at": "2026-03-22T00:00:00Z",
                        "resolved_at": "2026-03-22T00:00:10Z",
                        "confirmation_source": "runtime-default",
                        "confirmation_note": "",
                    },
                    "tasks": {
                        "task-1": {
                            "status": "blocked",
                            "spec_status": "frozen",
                            "spec_version": "v0001",
                            "confirmation_required": True,
                            "last_confirmation_request_json_path": str(
                                tmp / "reports" / "task-1" / "confirmation_request.json"
                            ),
                            "last_confirmation_request_md_path": str(
                                tmp / "prompts" / "task-1" / "confirmation_request.md"
                            ),
                            "direction_change_confirmation_required": True,
                            "last_direction_change_request_json_path": str(
                                tmp / "reports" / "task-1" / "direction_change_request.json"
                            ),
                            "last_direction_change_request_md_path": str(
                                tmp / "prompts" / "task-1" / "direction_change_request.md"
                            ),
                            "active_local_remediation": {
                                "mode": "same_worktree_remediation",
                                "remediation_id": "ralph-1-remediation-01",
                            },
                            "last_local_remediation_report_path": str(
                                tmp / "reports" / "task-1" / "local_remediation.json"
                            ),
                        }
                    },
                },
            )

            run_script(
                "render_status_snapshot.py",
                "--manifest",
                manifest,
                "--state",
                state,
                "--json-out",
                json_out,
                "--md-out",
                md_out,
                parse_json=False,
            )
            snapshot = json.loads(json_out.read_text(encoding="utf-8"))
            markdown = md_out.read_text(encoding="utf-8")

        gate_kinds = [gate["kind"] for gate in snapshot["operator_gates"]]
        self.assertIn("spec_confirmation", gate_kinds)
        self.assertIn("direction_change", gate_kinds)
        self.assertEqual(
            snapshot["operator_gates"][0]["request_json_path"],
            str(tmp / "reports" / "task-1" / "confirmation_request.json"),
        )
        self.assertEqual(
            snapshot["operator_gates"][1]["request_json_path"],
            str(tmp / "reports" / "task-1" / "direction_change_request.json"),
        )
        self.assertIn("Operator Gates", markdown)
        self.assertIn("same_worktree_remediation", markdown)


if __name__ == "__main__":
    unittest.main()
