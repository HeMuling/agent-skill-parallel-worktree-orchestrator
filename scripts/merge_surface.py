#!/usr/bin/env python3
"""Helpers for distinguishing aligned overlaps from real merge conflicts."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path


def _git(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_root), *args],
        text=True,
        capture_output=True,
        check=False,
    )


def _object_id(repo_root: Path, ref: str, path: str) -> str:
    result = _git(repo_root, "rev-parse", f"{ref}:{path}")
    if result.returncode != 0:
        return ""
    return result.stdout.strip()


def split_aligned_overlaps(repo_root: Path, left_ref: str, right_ref: str, paths: list[str]) -> dict[str, list[str]]:
    aligned_paths: list[str] = []
    conflicted_paths: list[str] = []
    for path in paths:
        normalized = str(path).strip()
        if not normalized:
            continue
        if _object_id(repo_root, left_ref, normalized) == _object_id(repo_root, right_ref, normalized):
            aligned_paths.append(normalized)
        else:
            conflicted_paths.append(normalized)
    return {
        "aligned_paths": aligned_paths,
        "conflicted_paths": conflicted_paths,
    }


def _collect_paths(args: argparse.Namespace) -> list[str]:
    paths: list[str] = []
    if args.paths_file:
        paths.extend(
            line.strip()
            for line in args.paths_file.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    paths.extend(path for path in args.paths if str(path).strip())
    if not paths and not sys.stdin.isatty():
        paths.extend(line.strip() for line in sys.stdin if line.strip())
    return paths


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", required=True, type=Path)
    parser.add_argument("--left-ref", required=True)
    parser.add_argument("--right-ref", required=True)
    parser.add_argument("--paths-file", type=Path)
    parser.add_argument("paths", nargs="*")
    args = parser.parse_args()

    paths = _collect_paths(args)
    if not paths:
        raise SystemExit("No overlap paths provided")

    result = split_aligned_overlaps(args.repo_root.resolve(), args.left_ref, args.right_ref, paths)
    result.update(
        {
            "repo_root": str(args.repo_root.resolve()),
            "left_ref": args.left_ref,
            "right_ref": args.right_ref,
        }
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
