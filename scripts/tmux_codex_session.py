#!/usr/bin/env python3
"""Manage tmux-backed interactive Codex sessions for parallel-worktree-orchestrator."""

from __future__ import annotations

import argparse
import json
import shlex
import subprocess
from pathlib import Path


DEFAULT_MODEL = "gpt-5.4"
DEFAULT_REASONING_EFFORT = "xhigh"


def _run(cmd: list[str], *, capture_output: bool = False) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, check=True, text=True, capture_output=capture_output)


def _session_exists(socket_path: Path, session: str) -> bool:
    result = subprocess.run(
        ["tmux", "-S", str(socket_path), "has-session", "-t", session],
        check=False,
        text=True,
        capture_output=True,
    )
    return result.returncode == 0


def _launch_command(cwd: Path, model: str, reasoning_effort: str) -> str:
    codex_args = [
        "codex",
        "--dangerously-bypass-approvals-and-sandbox",
        "--no-alt-screen",
        "-m",
        model,
        "-c",
        f'model_reasoning_effort="{reasoning_effort}"',
    ]
    return f"cd {shlex.quote(str(cwd))} && {shlex.join(codex_args)}"


def ensure_session(args: argparse.Namespace) -> None:
    command = _launch_command(args.cwd, args.model, args.reasoning_effort)
    existed = _session_exists(args.socket_path, args.session)
    if not existed and not args.dry_run:
        _run(
            [
                "tmux",
                "-S",
                str(args.socket_path),
                "new-session",
                "-d",
                "-s",
                args.session,
                command,
            ]
        )
    print(
        json.dumps(
            {
                "socket_path": str(args.socket_path),
                "session": args.session,
                "cwd": str(args.cwd),
                "created": (not existed) and (not args.dry_run),
                "exists": existed or (not args.dry_run),
                "launch_command": command,
                "dry_run": args.dry_run,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def push_prompt(args: argparse.Namespace) -> None:
    if not args.prompt_file.exists():
        raise SystemExit(f"Prompt file not found: {args.prompt_file}")
    buffer_name = args.buffer_name or f"{args.session}-prompt"
    _run(["tmux", "-S", str(args.socket_path), "load-buffer", "-b", buffer_name, str(args.prompt_file)])
    _run(["tmux", "-S", str(args.socket_path), "paste-buffer", "-b", buffer_name, "-t", args.session])
    _run(["tmux", "-S", str(args.socket_path), "delete-buffer", "-b", buffer_name])
    _run(["tmux", "-S", str(args.socket_path), "send-keys", "-t", args.session, "Enter"])
    print(
        json.dumps(
            {
                "socket_path": str(args.socket_path),
                "session": args.session,
                "prompt_file": str(args.prompt_file),
                "buffer_name": buffer_name,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def capture_pane(args: argparse.Namespace) -> None:
    result = _run(
        [
            "tmux",
            "-S",
            str(args.socket_path),
            "capture-pane",
            "-p",
            "-t",
            args.session,
            "-S",
            f"-{args.lines}",
        ],
        capture_output=True,
    )
    print(result.stdout, end="")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    ensure = subparsers.add_parser("ensure-session")
    ensure.add_argument("--socket-path", required=True, type=Path)
    ensure.add_argument("--session", required=True)
    ensure.add_argument("--cwd", required=True, type=Path)
    ensure.add_argument("--model", default=DEFAULT_MODEL)
    ensure.add_argument("--reasoning-effort", default=DEFAULT_REASONING_EFFORT)
    ensure.add_argument("--dry-run", action="store_true")
    ensure.set_defaults(func=ensure_session)

    push = subparsers.add_parser("push-prompt")
    push.add_argument("--socket-path", required=True, type=Path)
    push.add_argument("--session", required=True)
    push.add_argument("--prompt-file", required=True, type=Path)
    push.add_argument("--buffer-name")
    push.set_defaults(func=push_prompt)

    capture = subparsers.add_parser("capture-pane")
    capture.add_argument("--socket-path", required=True, type=Path)
    capture.add_argument("--session", required=True)
    capture.add_argument("--lines", type=int, default=30)
    capture.set_defaults(func=capture_pane)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
