#!/usr/bin/env python3
"""Mark manifest review as user-confirmed."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, type=Path)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--note", default="")
    parser.add_argument("--source", default="user")
    args = parser.parse_args()

    _load_json(args.manifest)
    state = _load_json(args.state)
    confirmed_at = _utc_now()

    state["manifest_review_required"] = False
    state["manifest_review_completed_at"] = confirmed_at
    state["manifest_review_confirmation_source"] = str(args.source).strip() or "user"
    state["manifest_review_confirmation_note"] = str(args.note).strip()
    args.state.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(
        json.dumps(
            {
                "confirmed_at": confirmed_at,
                "confirmation_source": state["manifest_review_confirmation_source"],
                "confirmation_note": state["manifest_review_confirmation_note"],
                "request_json_path": str(state.get("last_manifest_review_request_json_path") or ""),
                "request_md_path": str(state.get("last_manifest_review_request_md_path") or ""),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
