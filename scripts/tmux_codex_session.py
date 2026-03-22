#!/usr/bin/env python3
"""Manage tmux-backed interactive Codex sessions for parallel-worktree-orchestrator."""

from __future__ import annotations

import argparse
import json
import math
import re
import shlex
import subprocess
import time
from pathlib import Path


DEFAULT_MODEL = "gpt-5.4"
DEFAULT_REASONING_EFFORT = "xhigh"
DEFAULT_CAPTURE_LINES = 200
DEFAULT_READY_TIMEOUT_SECONDS = 30.0
DEFAULT_SUBMIT_CONFIRMATION_TIMEOUT_SECONDS = 2.0
POLL_INTERVAL_SECONDS = 0.25
MODEL_STATUS_RE = re.compile(r"model:\s+(?P<status>\S+)", re.IGNORECASE)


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


def _capture_pane_text(socket_path: Path, target: str, *, lines: int = DEFAULT_CAPTURE_LINES) -> str:
    result = _run(
        [
            "tmux",
            "-S",
            str(socket_path),
            "capture-pane",
            "-p",
            "-t",
            target,
            "-S",
            f"-{lines}",
        ],
        capture_output=True,
    )
    return result.stdout


def _resolve_active_pane(socket_path: Path, session: str) -> tuple[str, str]:
    result = _run(
        [
            "tmux",
            "-S",
            str(socket_path),
            "display-message",
            "-p",
            "-t",
            session,
            "#{pane_id}\t#{pane_current_command}",
        ],
        capture_output=True,
    )
    pane_id, _, pane_command = result.stdout.strip().partition("\t")
    if not pane_id:
        raise SystemExit(f"Could not resolve active pane for session {session}")
    return pane_id, pane_command.strip()


def _is_codex_pane_command(pane_command: str) -> bool:
    return "codex" in pane_command.lower()


def _is_codex_loading(pane_text: str) -> bool:
    statuses = [match.group("status").lower() for match in MODEL_STATUS_RE.finditer(pane_text)]
    if not statuses:
        return False
    return statuses[-1] == "loading"


def _poll_attempts(timeout_seconds: float) -> int:
    return max(1, int(math.ceil(timeout_seconds / POLL_INTERVAL_SECONDS)))


def _wait_for_codex_ready(
    socket_path: Path,
    session: str,
    *,
    timeout_seconds: float,
    capture_lines: int,
) -> tuple[str, str, bool]:
    pane_target, pane_command = _resolve_active_pane(socket_path, session)
    if not _is_codex_pane_command(pane_command):
        return pane_target, pane_command, False

    attempts = _poll_attempts(timeout_seconds)
    for attempt in range(attempts):
        pane_text = _capture_pane_text(socket_path, pane_target, lines=capture_lines)
        if pane_text.strip() and not _is_codex_loading(pane_text):
            return pane_target, pane_command, True
        if attempt + 1 < attempts:
            time.sleep(POLL_INTERVAL_SECONDS)

    raise SystemExit(
        f"Codex pane {pane_target} in session {session} did not become ready within {timeout_seconds:.1f}s"
    )


def _send_enter(socket_path: Path, target: str) -> None:
    _run(["tmux", "-S", str(socket_path), "send-keys", "-t", target, "Enter"])


def _confirm_prompt_submission(
    socket_path: Path,
    target: str,
    *,
    after_paste_snapshot: str,
    timeout_seconds: float,
    capture_lines: int,
) -> bool:
    attempts = _poll_attempts(timeout_seconds)
    retry_used = False
    for send_attempt in range(2):
        for attempt in range(attempts):
            pane_text = _capture_pane_text(socket_path, target, lines=capture_lines)
            if pane_text != after_paste_snapshot:
                return retry_used
            if attempt + 1 < attempts:
                time.sleep(POLL_INTERVAL_SECONDS)
        if send_attempt == 0:
            _send_enter(socket_path, target)
            retry_used = True

    raise SystemExit(
        f"Prompt submission for pane {target} was not confirmed within {timeout_seconds:.1f}s after retry"
    )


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
    pane_target, pane_command, ready_waited = _wait_for_codex_ready(
        args.socket_path,
        args.session,
        timeout_seconds=args.ready_timeout_seconds,
        capture_lines=args.capture_lines,
    )
    buffer_name = args.buffer_name or f"{args.session}-prompt"
    _run(["tmux", "-S", str(args.socket_path), "load-buffer", "-b", buffer_name, str(args.prompt_file)])
    _run(["tmux", "-S", str(args.socket_path), "paste-buffer", "-b", buffer_name, "-t", pane_target])
    _run(["tmux", "-S", str(args.socket_path), "delete-buffer", "-b", buffer_name])
    after_paste_snapshot = ""
    submission_retry_used = False
    if _is_codex_pane_command(pane_command):
        after_paste_snapshot = _capture_pane_text(args.socket_path, pane_target, lines=args.capture_lines)
    _send_enter(args.socket_path, pane_target)
    if _is_codex_pane_command(pane_command):
        submission_retry_used = _confirm_prompt_submission(
            args.socket_path,
            pane_target,
            after_paste_snapshot=after_paste_snapshot,
            timeout_seconds=args.submit_confirmation_timeout_seconds,
            capture_lines=args.capture_lines,
        )
    print(
        json.dumps(
            {
                "socket_path": str(args.socket_path),
                "session": args.session,
                "prompt_file": str(args.prompt_file),
                "buffer_name": buffer_name,
                "pane_target": pane_target,
                "pane_command": pane_command,
                "ready_waited": ready_waited,
                "submission_retry_used": submission_retry_used,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


def capture_pane(args: argparse.Namespace) -> None:
    print(_capture_pane_text(args.socket_path, args.session, lines=args.lines), end="")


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
    push.add_argument("--ready-timeout-seconds", type=float, default=DEFAULT_READY_TIMEOUT_SECONDS)
    push.add_argument(
        "--submit-confirmation-timeout-seconds",
        type=float,
        default=DEFAULT_SUBMIT_CONFIRMATION_TIMEOUT_SECONDS,
    )
    push.add_argument("--capture-lines", type=int, default=DEFAULT_CAPTURE_LINES)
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
