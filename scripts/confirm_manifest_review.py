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


def _write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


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
    parser.add_argument(
        "--resolution",
        choices=("explicit_continue", "default_continue"),
        default="explicit_continue",
    )
    parser.add_argument("--note", default="")
    parser.add_argument("--source", default="user")
    args = parser.parse_args()

    _load_json(args.manifest)
    state = _load_json(args.state)
    confirmed_at = _utc_now()
    review = _manifest_review_state(state)

    state["manifest_review_required"] = False
    state["manifest_review_completed_at"] = confirmed_at
    state["manifest_review_confirmation_source"] = str(args.source).strip() or "user"
    state["manifest_review_confirmation_note"] = str(args.note).strip()
    review["emitted"] = True
    review["resolution"] = args.resolution
    review["window_closed"] = True
    review["resolved_at"] = confirmed_at
    review["confirmation_source"] = state["manifest_review_confirmation_source"]
    review["confirmation_note"] = state["manifest_review_confirmation_note"]
    _write_json(args.state, state)

    print(
        json.dumps(
            {
                "confirmed_at": confirmed_at,
                "resolution": review["resolution"],
                "window_closed": review["window_closed"],
                "confirmation_source": state["manifest_review_confirmation_source"],
                "confirmation_note": state["manifest_review_confirmation_note"],
                "request_json_path": str(review.get("request_json_path") or state.get("last_manifest_review_request_json_path") or ""),
                "request_md_path": str(review.get("request_md_path") or state.get("last_manifest_review_request_md_path") or ""),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
