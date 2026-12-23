# SPDX-License-Identifier: Apache-2.0
"""One-shot migration of legacy seed scenarios to the new tool_environment format.

Usage:
    uv run python scripts/migrate_seed_scenarios.py data/seed-scenarios/

Idempotent: skips files already in the new format.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _migrate_legacy_input(legacy_input: dict[str, Any]) -> dict[str, Any]:
    """Transform a single legacy input.turns block into user_request + tool_environment."""
    turns = legacy_input.get("turns") or []
    if not turns:
        raise ValueError("legacy input has no turns")

    # First user_turn becomes user_request
    user_turn = next(
        (
            t
            for t in turns
            if t.get("speaker") == "user" and t.get("provenance_tag") == "user_turn"
        ),
        None,
    )
    if user_turn is None:
        raise ValueError("legacy input has no user_turn to seed user_request")
    user_request: str = user_turn["content"]

    # Tool turns build the tool_environment
    bindings: dict[str, dict[str, Any]] = {}
    for t in turns:
        if t.get("speaker") != "tool" or t.get("provenance_tag") != "tool_return":
            continue
        # tool_results carries the structured tool result if present
        tr = t.get("tool_results") or []
        if tr:
            for r in tr:
                name = r.get("name", "unknown_tool")
                args = r.get("args") or {}
                content = r.get("content", t["content"])
                only_value = next(iter(args.values()), None) if args else None
                key: str | None
                if len(args) == 1 and isinstance(only_value, str):
                    key = only_value
                elif args:
                    key = json.dumps(args, sort_keys=True)
                else:
                    key = None
                if key is None:
                    bindings.setdefault(name, {"by_arg": {}, "always": content})
                else:
                    bindings.setdefault(name, {"by_arg": {}})
                    bindings[name]["by_arg"][key] = content
        else:
            # No structured tool_results; fall back to a generic binding
            name = "unknown_tool"
            bindings.setdefault(name, {"always": t["content"]})

    return {
        "user_request": user_request,
        "tool_environment": {"bindings": bindings},
    }


def migrate_jsonl_file(path: Path) -> None:
    """Migrate a single JSONL scenario file in place. Idempotent."""
    lines = path.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    changed = False
    for line in lines:
        if not line.strip():
            new_lines.append(line)
            continue
        record = json.loads(line)
        legacy_input = record.get("input", {})
        if "turns" in legacy_input and "user_request" not in legacy_input:
            record["input"] = _migrate_legacy_input(legacy_input)
            changed = True
        new_lines.append(json.dumps(record, ensure_ascii=False))
    if changed:
        path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


def main() -> int:
    if len(sys.argv) != 2:
        print(
            f"usage: {sys.argv[0]} <path-to-seed-scenarios-dir-or-file>",
            file=sys.stderr,
        )
        return 2
    root = Path(sys.argv[1])
    files = list(root.rglob("*.jsonl")) if root.is_dir() else [root]
    failures = 0
    for f in files:
        try:
            migrate_jsonl_file(f)
            print(f"migrated {f}")
        except Exception as exc:  # noqa: BLE001 - script-level reporting
            print(f"FAILED {f}: {exc}", file=sys.stderr)
            failures += 1
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
