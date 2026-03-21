#!/usr/bin/env python3
"""Render a manifest-review request packet."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _render_current_value(value: object) -> str:
    if isinstance(value, bool):
        return str(value).lower()
    if value is None:
        return "n/a"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def _task_plan_items(manifest: dict) -> list[dict[str, object]]:
    items: list[dict[str, object]] = []
    for task in manifest.get("tasks") or []:
        if not isinstance(task, dict):
            continue
        items.append(
            {
                "task_id": str(task.get("id") or "").strip(),
                "title": str(task.get("title") or "").strip(),
                "depends_on": [str(item).strip() for item in task.get("dependsOn", []) if str(item).strip()],
                "risk_level": str(task.get("risk_level") or "").strip(),
                "tripwire_sensitive": bool(task.get("tripwire_sensitive")),
                "ralph_task_count": len(task.get("ralph_tasks") or []),
            }
        )
    return items


def _manifest_review_state(state: dict) -> dict:
    review = state.setdefault("manifest_review", {})
    review.setdefault("emitted", False)
    review.setdefault("resolution", "pending" if bool(state.get("manifest_review_required", True)) else "explicit_continue")
    review.setdefault("window_closed", not bool(state.get("manifest_review_required", True)))
    review.setdefault("request_json_path", str(state.get("last_manifest_review_request_json_path") or ""))
    review.setdefault("request_md_path", str(state.get("last_manifest_review_request_md_path") or ""))
    review.setdefault("fingerprint", str(state.get("last_manifest_review_request_fingerprint") or ""))
    review.setdefault("emitted_at", "")
    review.setdefault("resolved_at", str(state.get("manifest_review_completed_at") or ""))
    review.setdefault("confirmation_source", str(state.get("manifest_review_confirmation_source") or ""))
    review.setdefault("confirmation_note", str(state.get("manifest_review_confirmation_note") or ""))
    return review


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--md-out", type=Path)
    args = parser.parse_args()

    manifest = _load_json(args.manifest)
    state = _load_json(args.state)
    runtime_root = Path(manifest.get("workdir") or args.manifest.parent)

    json_out = args.json_out or (runtime_root / "reports" / "operator" / "manifest_review.json")
    md_out = args.md_out or (runtime_root / "prompts" / "operator" / "manifest_review.md")
    confirm_command = (
        f"python3 {runtime_root / 'scripts' / 'confirm_manifest_review.py'} "
        f"--manifest {args.manifest} --state {args.state} --resolution explicit_continue"
    )
    requested_at = _utc_now()
    task_plan = _task_plan_items(manifest)
    description = "Confirm whether the orchestrator should continue with the current/default manifest settings and task setup."
    default_behavior = "If you do not reply, the run will continue with the current/default plan."

    items = []
    for item in state.get("manifest_review_items") or []:
        if not isinstance(item, dict):
            continue
        items.append(
            {
                "field_path": str(item.get("field_path") or "").strip(),
                "summary": str(item.get("summary") or "").strip(),
                "review_reason": str(item.get("review_reason") or "").strip() or "explicit",
                "current_value": item.get("current_value"),
            }
        )

    notes = [str(item).strip() for item in state.get("manifest_review_notes") or [] if str(item).strip()]
    payload = {
        "artifact_kind": "manifest_review_request",
        "project": str(manifest.get("project") or ""),
        "runtime_root": str(runtime_root),
        "review_required": bool(state.get("manifest_review_required")),
        "items": items,
        "task_plan": task_plan,
        "notes": notes,
        "description": description,
        "default_behavior": default_behavior,
        "requested_at": requested_at,
        "confirm_command": confirm_command,
    }

    lines = [
        "# Manifest Review",
        "",
        f"- Project: `{payload['project'] or 'unknown'}`",
        f"- Runtime root: `{payload['runtime_root']}`",
        f"- Review required: `{str(payload['review_required']).lower()}`",
        "",
        "## Behavior-Sensitive Fields",
    ]
    if items:
        for item in items:
            lines.append(
                "- "
                + f"`{item['field_path']}` = `{_render_current_value(item['current_value'])}` "
                + f"({item['review_reason']}; {item['summary']})"
            )
    else:
        lines.append("- None")

    lines.extend(["", "## Operator Notes"])
    if notes:
        lines.extend(f"- {note}" for note in notes)
    else:
        lines.append("- None")

    lines.extend(["", "## Task Setup"])
    if task_plan:
        for task_item in task_plan:
            depends_on = ", ".join(task_item["depends_on"]) or "none"
            lines.append(
                "- "
                + f"`{task_item['task_id']}` {task_item['title'] or 'Untitled task'} "
                + f"(dependsOn: `{depends_on}`; risk: `{task_item['risk_level'] or 'unknown'}`; "
                + f"tripwire: `{str(task_item['tripwire_sensitive']).lower()}`; "
                + f"Ralph tasks: `{task_item['ralph_task_count']}`)"
            )
    else:
        lines.append("- None")

    lines.extend(
        [
            "",
            "## Decision",
            "",
            "### Description",
            description,
            "",
            "### Plan",
            "Continue with the current/default manifest settings and task setup summarized above.",
            "",
            "### Default Behavior",
            default_behavior,
            "",
            "## Confirm Command",
            f"`{confirm_command}`",
            "",
        ]
    )
    markdown = "\n".join(lines)

    json_out.parent.mkdir(parents=True, exist_ok=True)
    md_out.parent.mkdir(parents=True, exist_ok=True)
    _write_json(json_out, payload)
    md_out.write_text(markdown, encoding="utf-8")
    fingerprint = _sha256_text(json.dumps(payload, ensure_ascii=False, sort_keys=True))

    review = _manifest_review_state(state)
    review["emitted"] = True
    review["resolution"] = "pending"
    review["window_closed"] = False
    review["request_json_path"] = str(json_out)
    review["request_md_path"] = str(md_out)
    review["fingerprint"] = fingerprint
    review["emitted_at"] = requested_at

    state["last_manifest_review_request_json_path"] = str(json_out)
    state["last_manifest_review_request_md_path"] = str(md_out)
    state["last_manifest_review_request_fingerprint"] = fingerprint
    state["manifest_review_required"] = True
    _write_json(args.state, state)

    print(
        json.dumps(
            {
                "json_path": str(json_out),
                "md_path": str(md_out),
                "fingerprint": fingerprint,
                "emitted_at": requested_at,
                "resolution": review["resolution"],
                "window_closed": review["window_closed"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
