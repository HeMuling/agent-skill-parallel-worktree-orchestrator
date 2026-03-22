import argparse
import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


REPO_ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = REPO_ROOT / "scripts" / "tmux_codex_session.py"
SPEC = importlib.util.spec_from_file_location("tmux_codex_session", MODULE_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError(f"Could not load module from {MODULE_PATH}")
TMUX_CODEX_SESSION = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(TMUX_CODEX_SESSION)


def build_args(prompt_file: Path, **overrides: object) -> argparse.Namespace:
    payload = {
        "socket_path": Path("/tmp/test.sock"),
        "session": "test-session",
        "prompt_file": prompt_file,
        "buffer_name": None,
        "ready_timeout_seconds": 0.5,
        "submit_confirmation_timeout_seconds": 0.5,
        "capture_lines": 80,
    }
    payload.update(overrides)
    return argparse.Namespace(**payload)


class TmuxCodexSessionTests(unittest.TestCase):
    def test_push_prompt_waits_for_ready_and_retries_submit_once(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "prompt.txt"
            prompt_file.write_text("Reply with exactly: ROOTCAUSE_OK\n", encoding="utf-8")
            args = build_args(prompt_file)
            commands: list[list[str]] = []

            def fake_run(cmd: list[str], *, capture_output: bool = False) -> SimpleNamespace:
                del capture_output
                commands.append(cmd)
                return SimpleNamespace(stdout="")

            with (
                patch.object(TMUX_CODEX_SESSION, "_resolve_active_pane", return_value=("%7", "codex-x86_64-ap")),
                patch.object(
                    TMUX_CODEX_SESSION,
                    "_capture_pane_text",
                    side_effect=[
                        "model:     loading",
                        "model:     loading\nmodel:     gpt-5.4 xhigh",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "◦ Working (1s • esc to interrupt)",
                    ],
                ),
                patch.object(TMUX_CODEX_SESSION, "_run", side_effect=fake_run),
                patch.object(TMUX_CODEX_SESSION.time, "sleep"),
            ):
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    TMUX_CODEX_SESSION.push_prompt(args)

        result = json.loads(stdout.getvalue())
        self.assertEqual(result["pane_target"], "%7")
        self.assertEqual(result["pane_command"], "codex-x86_64-ap")
        self.assertTrue(result["ready_waited"])
        self.assertTrue(result["submission_retry_used"])
        self.assertEqual(
            commands,
            [
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "load-buffer",
                    "-b",
                    "test-session-prompt",
                    str(prompt_file),
                ],
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "paste-buffer",
                    "-b",
                    "test-session-prompt",
                    "-t",
                    "%7",
                ],
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "delete-buffer",
                    "-b",
                    "test-session-prompt",
                ],
                ["tmux", "-S", "/tmp/test.sock", "send-keys", "-t", "%7", "Enter"],
                ["tmux", "-S", "/tmp/test.sock", "send-keys", "-t", "%7", "Enter"],
            ],
        )

    def test_push_prompt_does_not_wait_for_non_codex_pane(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "prompt.txt"
            prompt_file.write_text("echo hi\n", encoding="utf-8")
            args = build_args(prompt_file)
            commands: list[list[str]] = []

            def fake_run(cmd: list[str], *, capture_output: bool = False) -> SimpleNamespace:
                del capture_output
                commands.append(cmd)
                return SimpleNamespace(stdout="")

            with (
                patch.object(TMUX_CODEX_SESSION, "_resolve_active_pane", return_value=("%9", "bash")),
                patch.object(TMUX_CODEX_SESSION, "_capture_pane_text") as capture_mock,
                patch.object(TMUX_CODEX_SESSION, "_run", side_effect=fake_run),
            ):
                stdout = io.StringIO()
                with redirect_stdout(stdout):
                    TMUX_CODEX_SESSION.push_prompt(args)

        result = json.loads(stdout.getvalue())
        self.assertEqual(result["pane_target"], "%9")
        self.assertEqual(result["pane_command"], "bash")
        self.assertFalse(result["ready_waited"])
        self.assertFalse(result["submission_retry_used"])
        capture_mock.assert_not_called()
        self.assertEqual(
            commands,
            [
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "load-buffer",
                    "-b",
                    "test-session-prompt",
                    str(prompt_file),
                ],
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "paste-buffer",
                    "-b",
                    "test-session-prompt",
                    "-t",
                    "%9",
                ],
                [
                    "tmux",
                    "-S",
                    "/tmp/test.sock",
                    "delete-buffer",
                    "-b",
                    "test-session-prompt",
                ],
                ["tmux", "-S", "/tmp/test.sock", "send-keys", "-t", "%9", "Enter"],
            ],
        )

    def test_push_prompt_errors_when_codex_never_becomes_ready(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "prompt.txt"
            prompt_file.write_text("Reply with exactly: ROOTCAUSE_OK\n", encoding="utf-8")
            args = build_args(prompt_file)

            with (
                patch.object(TMUX_CODEX_SESSION, "_resolve_active_pane", return_value=("%5", "codex")),
                patch.object(
                    TMUX_CODEX_SESSION,
                    "_capture_pane_text",
                    side_effect=["", "model:     loading"],
                ),
                patch.object(TMUX_CODEX_SESSION.time, "sleep"),
                self.assertRaises(SystemExit) as raised,
            ):
                TMUX_CODEX_SESSION.push_prompt(args)

        self.assertIn("did not become ready", str(raised.exception))

    def test_push_prompt_errors_when_submit_stays_stuck_after_retry(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            prompt_file = Path(tmpdir) / "prompt.txt"
            prompt_file.write_text("Reply with exactly: ROOTCAUSE_OK\n", encoding="utf-8")
            args = build_args(prompt_file)
            commands: list[list[str]] = []

            def fake_run(cmd: list[str], *, capture_output: bool = False) -> SimpleNamespace:
                del capture_output
                commands.append(cmd)
                return SimpleNamespace(stdout="")

            with (
                patch.object(TMUX_CODEX_SESSION, "_resolve_active_pane", return_value=("%3", "codex")),
                patch.object(
                    TMUX_CODEX_SESSION,
                    "_capture_pane_text",
                    side_effect=[
                        "model:     gpt-5.4 xhigh",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                        "› Reply with exactly: ROOTCAUSE_OK",
                    ],
                ),
                patch.object(TMUX_CODEX_SESSION, "_run", side_effect=fake_run),
                patch.object(TMUX_CODEX_SESSION.time, "sleep"),
                self.assertRaises(SystemExit) as raised,
            ):
                TMUX_CODEX_SESSION.push_prompt(args)

        self.assertIn("was not confirmed", str(raised.exception))
        self.assertEqual(
            commands[-2:],
            [
                ["tmux", "-S", "/tmp/test.sock", "send-keys", "-t", "%3", "Enter"],
                ["tmux", "-S", "/tmp/test.sock", "send-keys", "-t", "%3", "Enter"],
            ],
        )


if __name__ == "__main__":
    unittest.main()
