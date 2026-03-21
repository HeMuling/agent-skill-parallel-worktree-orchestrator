#!/usr/bin/env python3
"""Apply supervisor-owned shared-doc updates on the integration surface."""

from __future__ import annotations

import argparse
import fnmatch
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path


VALID_OPERATIONS = {"append_markdown", "replace_text"}


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def _match_pattern(path: str, pattern: str) -> bool:
    if any(ch in pattern for ch in "*?[]"):
        return fnmatch.fnmatch(path, pattern)
    prefix = pattern.rstrip("/")
    return path == prefix or path.startswith(prefix + "/")


def _allowed_class_a_path(path: str, manifest: dict) -> bool:
    for pattern in manifest.get("file_classes", {}).get("class_a", []):
        if _match_pattern(path, str(pattern)):
            return True
    return False


def _resolve_target(repo_root: Path, target_path: str) -> Path:
    if not target_path or Path(target_path).is_absolute():
        raise ValueError("target_path must be a non-empty repo-relative path")
    resolved = (repo_root / target_path).resolve()
    try:
        resolved.relative_to(repo_root.resolve())
    except ValueError as exc:
        raise ValueError(f"target_path escapes repo root: {target_path}") from exc
    return resolved


def _validated_updates(payload: object, manifest: dict) -> list[dict]:
    if not isinstance(payload, list):
        raise ValueError("updates payload must be a list")
    validated: list[dict] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"updates[{index}] must be an object")
        update_id = str(item.get("update_id") or "").strip()
        if not update_id:
            raise ValueError(f"updates[{index}].update_id must be a non-empty string")
        if update_id in seen_ids:
            raise ValueError(f"duplicate update_id: {update_id}")
        seen_ids.add(update_id)
        target_path = str(item.get("target_path") or "").strip()
        if not _allowed_class_a_path(target_path, manifest):
            raise ValueError(f"updates[{index}].target_path must match manifest.file_classes.class_a")
        operation = str(item.get("operation") or "").strip()
        if operation not in VALID_OPERATIONS:
            raise ValueError(f"updates[{index}].operation must be one of {sorted(VALID_OPERATIONS)}")
        summary = str(item.get("summary") or "").strip()
        if not summary:
            raise ValueError(f"updates[{index}].summary must be a non-empty string")
        validated_item = {
            "update_id": update_id,
            "target_path": target_path,
            "operation": operation,
            "summary": summary,
        }
        if operation == "append_markdown":
            content = str(item.get("content") or "")
            if not content.strip():
                raise ValueError(f"updates[{index}].content must be a non-empty string for append_markdown")
            validated_item["content"] = content
        else:
            match_text = str(item.get("match_text") or "")
            replacement_text = str(item.get("replacement_text") or "")
            if not match_text:
                raise ValueError(f"updates[{index}].match_text must be a non-empty string for replace_text")
            if replacement_text == "":
                raise ValueError(f"updates[{index}].replacement_text must be provided for replace_text")
            validated_item["match_text"] = match_text
            validated_item["replacement_text"] = replacement_text
        validated.append(validated_item)
    return validated


def _apply_update(current_text: str, update: dict) -> str:
    operation = update["operation"]
    if operation == "append_markdown":
        content = str(update["content"])
        base = current_text
        if base and not base.endswith("\n"):
            base += "\n"
        if base and not base.endswith("\n\n"):
            base += "\n"
        return base + content.rstrip() + "\n"
    match_text = str(update["match_text"])
    replacement_text = str(update["replacement_text"])
    if match_text not in current_text:
        raise ValueError(f"replace_text could not find match_text for update {update['update_id']}")
    return current_text.replace(match_text, replacement_text, 1)


def _git(repo_root: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        check=check,
        text=True,
        capture_output=True,
    )


def _git_lines(repo_root: Path, *args: str) -> list[str]:
    result = _git(repo_root, *args, check=False)
    if result.returncode != 0:
        return []
    return [line.strip() for line in result.stdout.splitlines() if line.strip()]


def _repo_dirty(repo_root: Path) -> bool:
    status_lines = _git_lines(repo_root, "status", "--porcelain")
    for line in status_lines:
        path = line[3:] if len(line) > 3 else ""
        if path == ".orchestrator" or path.startswith(".orchestrator/"):
            continue
        return True
    return False


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--updates-file", required=True, type=Path)
    parser.add_argument("--result-path", type=Path)
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    repo_root = args.repo_root.resolve()
    updates_payload = _load_json(args.updates_file)
    updates = _validated_updates(updates_payload, manifest)
    task = next(task for task in manifest.get("tasks", []) if task.get("id") == args.task_id)
    semantic_name = str(task.get("semantic_name") or args.task_id)

    desired_by_target: dict[str, str] = {}
    changed_paths: list[str] = []
    for update in updates:
        target_path = str(update["target_path"])
        target = _resolve_target(repo_root, target_path)
        if target_path in desired_by_target:
            current_text = desired_by_target[target_path]
        elif target.exists():
            current_text = target.read_text(encoding="utf-8")
        else:
            current_text = ""
        desired_text = _apply_update(current_text, update)
        desired_by_target[target_path] = desired_text

    for target_path, desired_text in desired_by_target.items():
        target = _resolve_target(repo_root, target_path)
        existing_text = target.read_text(encoding="utf-8") if target.exists() else ""
        if existing_text == desired_text:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(desired_text, encoding="utf-8")
        changed_paths.append(target_path)

    commit = ""
    status = "noop"
    if changed_paths:
        _git(repo_root, "add", "--", *changed_paths)
        cached = _git(repo_root, "diff", "--cached", "--name-only", check=False)
        staged_paths = [line.strip() for line in cached.stdout.splitlines() if line.strip()]
        if staged_paths:
            status = "applied"
            commit_message = f"docs(supervisor): apply shared updates for {args.task_id}"
            _git(repo_root, "commit", "-m", commit_message)
            commit = _git(repo_root, "rev-parse", "--short", "HEAD").stdout.strip()

    result = {
        "task_id": args.task_id,
        "semantic_name": semantic_name,
        "status": status,
        "applied_at": _utc_now(),
        "changed_paths": changed_paths,
        "applied_update_ids": [update["update_id"] for update in updates],
        "commit": commit,
        "repo_root_dirty": _repo_dirty(repo_root),
    }
    if args.result_path:
        args.result_path.parent.mkdir(parents=True, exist_ok=True)
        args.result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        result["result_path"] = str(args.result_path)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
