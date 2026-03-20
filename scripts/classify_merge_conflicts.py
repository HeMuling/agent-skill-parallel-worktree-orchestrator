#!/usr/bin/env python3
"""Classify conflicted paths using manifest file classes."""

from __future__ import annotations

import argparse
import fnmatch
import json
import sys
from pathlib import Path


ACTION_BY_CLASS = {
    "class_a": "auto_resolve_doc",
    "class_b": "semantic_replay",
    "class_c": "normal_merge",
    "unknown": "manual_review",
}
ACTION_PRIORITY = {
    "defer_dirty_root": 4,
    "manual_review": 3,
    "launch_resolution": 3,
    "semantic_replay": 2,
    "auto_resolve_doc": 1,
    "normal_merge": 0,
}


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _match_pattern(path: str, pattern: str) -> bool:
    if any(ch in pattern for ch in "*?[]"):
        return fnmatch.fnmatch(path, pattern)
    prefix = pattern.rstrip("/")
    return path == prefix or path.startswith(prefix + "/")


def _classify_path(path: str, file_classes: dict[str, list[str]]) -> str:
    for class_name in ("class_a", "class_b", "class_c"):
        for pattern in file_classes.get(class_name, []):
            if _match_pattern(path, pattern):
                return class_name
    return "unknown"


def _collect_paths(args: argparse.Namespace) -> list[str]:
    paths: list[str] = []
    if args.paths_file:
        paths.extend(
            line.strip()
            for line in args.paths_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    paths.extend(path for path in args.paths if path.strip())
    if not paths and not sys.stdin.isatty():
        paths.extend(line.strip() for line in sys.stdin if line.strip())
    return paths


def _allow_manual_review(manifest: dict) -> bool:
    return bool(manifest.get("supervisor", {}).get("allow_manual_review", False))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path, help="Path to manifest.json")
    parser.add_argument("--paths-file", type=Path, help="File containing one conflicted path per line")
    parser.add_argument("--repo-root-dirty", action="store_true", help="Force overall action to defer")
    parser.add_argument("paths", nargs="*", help="Conflicted paths")
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    file_classes = manifest.get("file_classes", {})
    allow_manual_review = _allow_manual_review(manifest)
    paths = _collect_paths(args)
    if not paths:
        raise SystemExit("No conflicted paths provided")

    conflicts = []
    overall = "defer_dirty_root" if args.repo_root_dirty else "normal_merge"
    for path in paths:
        class_name = _classify_path(path, file_classes)
        action = ACTION_BY_CLASS[class_name]
        if action == "manual_review" and not allow_manual_review:
            action = "launch_resolution"
        conflicts.append({"path": path, "class": class_name, "action": action})
        if ACTION_PRIORITY[action] > ACTION_PRIORITY[overall]:
            overall = action

    result = {
        "repo_root_dirty": args.repo_root_dirty,
        "manual_review_allowed": allow_manual_review,
        "overall_action": overall,
        "conflicts": conflicts,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
