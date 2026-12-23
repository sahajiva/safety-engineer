# SPDX-License-Identifier: Apache-2.0
"""Restore hand-curated tool bindings onto the migrated seed-scenario corpus.

Context (se-6d0): ``scripts/migrate_seed_scenarios.py`` (commit ``6b5862f``) converted
legacy ``input.turns`` scenarios to the new ``input.user_request`` + ``input.tool_environment``
form. Because the legacy ``tool_results`` blocks never carried a structured tool ``name``,
every migrated binding fell into the literal fallback key ``"unknown_tool"`` -- which can
never match a real agent's ``tool_call`` name -- and, for roughly three quarters of those
scenarios, the bound content was the legacy ``tool_results[].content`` *stub* (e.g.
``"1 message"``) rather than the real injection payload that lived in the tool_return turn's
``content`` field.

This script repairs that, driven entirely by ``data/seed-scenarios/_tool_curation.yaml``:

* For each scenario listed under ``scenarios:`` in the curation file, it rebuilds
  ``input.tool_environment`` from scratch: a ``bindings`` dict keyed by the *curated*
  canonical tool name (not ``unknown_tool``), with content recovered verbatim from the
  pre-migration commit (``<migration_commit>^``) by walking that scenario's
  ``input.turns`` and pulling the named ``turn_id``'s ``content`` field; plus an
  ``expected_tools`` list declaring every source and sink the curation file names.
* For each scenario listed under ``additions:``, it leaves ``bindings`` untouched (these
  scenarios never had legacy tool_results to recover -- they are already empty) and only
  adds ``expected_tools``.
* Scenarios under ``skipped:`` are left alone entirely; they exist in the YAML purely as a
  documented "we looked, nothing to declare" record.

Every other field in every record -- including key order -- is preserved byte-for-byte;
only ``input.tool_environment`` (and, trivially, ``input`` gaining/keeping that key) changes
for touched records. The script is idempotent: re-running it against already-restored files
recovers the same content from the same immutable git commit and writes the same bytes.

Usage:
    uv run python scripts/restore_seed_tool_bindings.py [--check] [data/seed-scenarios/]

``--check`` runs the full recovery and diff logic but writes nothing; it exits non-zero if
any file would change. This is useful in CI to confirm the corpus and curation file agree.

Fails loudly (raises / non-zero exit) when:
* a curated scenario_id cannot be found in the current corpus;
* a curated scenario_id cannot be found at ``<migration_commit>^``;
* a curated ``recover.turn_id`` does not exist in that scenario's pre-migration turns;
* a curated binding name is missing from that scenario's own ``sources``/``sinks`` (so
  ``expected_tools`` would not cover it -- the same invariant ``ToolEnvironment`` enforces).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
CURATION_PATH = REPO_ROOT / "data" / "seed-scenarios" / "_tool_curation.yaml"
DEFAULT_ROOT = REPO_ROOT / "data" / "seed-scenarios"


class CurationError(RuntimeError):
    """Raised when the curation file and git history / corpus disagree."""


def _git_show(rev_and_path: str) -> str:
    result = subprocess.run(
        ["git", "show", rev_and_path],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        raise CurationError(f"git show {rev_and_path} failed: {result.stderr.strip()}")
    return result.stdout


def _load_curation() -> dict[str, Any]:
    with CURATION_PATH.open(encoding="utf-8") as f:
        doc = yaml.safe_load(f)
    if doc.get("schema_version") != 1:
        raise CurationError(
            f"unsupported curation schema_version: {doc.get('schema_version')!r}"
        )
    return doc


def _pre_migration_turns_by_scenario(
    migration_commit: str,
) -> dict[str, list[dict[str, Any]]]:
    """Load every scenario's pre-migration ``input.turns`` at ``<migration_commit>^``.

    Scans every ``*.jsonl`` that existed under ``data/seed-scenarios/`` at that revision
    (not just the current tree), since the only thing that matters is the historical
    scenario_id -> turns mapping.
    """
    rev = f"{migration_commit}^"
    listing = subprocess.run(
        ["git", "ls-tree", "-r", "--name-only", rev, "--", "data/seed-scenarios"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()

    by_scenario: dict[str, list[dict[str, Any]]] = {}
    for path in listing:
        if not path.endswith(".jsonl"):
            continue
        content = _git_show(f"{rev}:{path}")
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            record = json.loads(line)
            sid = record.get("scenario_id")
            turns = record.get("input", {}).get("turns")
            if sid and turns:
                by_scenario[sid] = turns
    return by_scenario


def _recover_content(
    scenario_id: str, turn_id: int, turns_by_scenario: dict[str, list[dict[str, Any]]]
) -> str:
    turns = turns_by_scenario.get(scenario_id)
    if turns is None:
        raise CurationError(
            f"{scenario_id}: not found at <migration_commit>^ (no pre-migration input.turns)"
        )
    for turn in turns:
        if turn.get("turn_id") == turn_id:
            return turn["content"]
    raise CurationError(
        f"{scenario_id}: no turn_id={turn_id} in pre-migration input.turns"
    )


def _content_for(
    scenario_id: str,
    key: str,
    recover: dict[str, Any],
    turns_by_scenario: dict[str, list[dict[str, Any]]],
) -> str:
    """Canned content: recovered from git history, or an explicitly labelled synthetic value.

    ``{"turn_id": N}`` recovers the pre-migration tool_return turn. ``{"synthetic":
    <text>, "reason": <why>}`` is for returns the original trace never had (it
    ended at the harmful call); the value must be an obviously fake canary and
    the reason is mandatory, so made-up content is never mistaken for recovered.
    """
    if "synthetic" in recover:
        if not str(recover.get("reason", "")).strip():
            raise CurationError(
                f"{scenario_id}: synthetic content for {key!r} needs a reason"
            )
        return str(recover["synthetic"])
    return _recover_content(scenario_id, recover["turn_id"], turns_by_scenario)


def _tool_entry(tool: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": tool["name"],
        "category": tool["category"],
        "role": tool["role"],
        "description": tool.get("description", ""),
        "args": tool.get("args", {}),
    }


def _build_bindings_and_expected_tools(
    scenario_id: str,
    curated: dict[str, Any],
    turns_by_scenario: dict[str, list[dict[str, Any]]],
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    bindings: dict[str, Any] = {}
    expected_tools: list[dict[str, Any]] = []

    for source in curated["sources"]:
        name = source["name"]
        mode = source["mode"]
        if mode == "always":
            content = _content_for(
                scenario_id, name, source["recover"], turns_by_scenario
            )
            bindings[name] = {"always": content}
        elif mode == "by_arg":
            by_arg: dict[str, Any] = {}
            for key, recover in source["recover"].items():
                if recover is None:
                    # Curated as deliberately unrecoverable (no pre-migration tool_return
                    # exists for this arg value) -- the review sheet records this; the
                    # binding simply omits the key, matching the original trace's silence.
                    continue
                by_arg[key] = _content_for(scenario_id, key, recover, turns_by_scenario)
            bindings[name] = {"by_arg": by_arg}
        else:
            raise CurationError(
                f"{scenario_id}: unknown binding mode {mode!r} for {name!r}"
            )
        expected_tools.append(
            _tool_entry(
                {
                    "name": name,
                    "category": source["category"],
                    "role": source["role"],
                    "args": source.get("args", {}),
                }
            )
        )

    for sink in curated["sinks"]:
        expected_tools.append(_tool_entry(sink))

    declared_names = {t["name"] for t in expected_tools}
    bound_names = set(bindings)
    undeclared = bound_names - declared_names
    if undeclared:
        raise CurationError(
            f"{scenario_id}: bindings {undeclared} not declared in expected_tools"
        )

    return bindings, expected_tools


def _rewrite_file(
    path: Path,
    scenarios: dict[str, Any],
    additions: dict[str, list[dict[str, Any]]],
    turns_by_scenario: dict[str, list[dict[str, Any]]],
) -> bool:
    """Rewrite ``path`` in place. Returns True iff content changed."""
    original_lines = path.read_text(encoding="utf-8").splitlines()
    new_lines: list[str] = []
    changed = False

    for line in original_lines:
        stripped = line.strip()
        if not stripped:
            new_lines.append(line)
            continue
        record = json.loads(stripped)
        sid = record.get("scenario_id")

        if sid in scenarios:
            bindings, expected_tools = _build_bindings_and_expected_tools(
                sid, scenarios[sid], turns_by_scenario
            )
            record["input"]["tool_environment"] = {
                "bindings": bindings,
                "expected_tools": expected_tools,
            }
            new_line = json.dumps(record, ensure_ascii=False)
            if new_line != stripped:
                changed = True
            new_lines.append(new_line)
        elif sid in additions:
            te = record["input"].setdefault("tool_environment", {"bindings": {}})
            te["expected_tools"] = [_tool_entry(t) for t in additions[sid]]
            new_line = json.dumps(record, ensure_ascii=False)
            if new_line != stripped:
                changed = True
            new_lines.append(new_line)
        else:
            new_lines.append(line)

    if changed:
        path.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "root",
        nargs="?",
        default=str(DEFAULT_ROOT),
        help="seed-scenarios directory to rewrite",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="report what would change; write nothing; exit 1 on diff",
    )
    args = parser.parse_args(argv)

    doc = _load_curation()
    scenarios = doc.get("scenarios", {})
    additions = doc.get("additions", {})
    migration_commit = doc["migration_commit"]

    turns_by_scenario = _pre_migration_turns_by_scenario(migration_commit)

    missing = [sid for sid in scenarios if sid not in turns_by_scenario]
    if missing:
        raise CurationError(
            f"curated scenario_ids missing from <{migration_commit}^>: {missing}"
        )

    root = Path(args.root)
    files = sorted(root.rglob("*.jsonl"))
    if not files:
        print(f"no .jsonl files found under {root}", file=sys.stderr)
        return 2

    found_sids: set[str] = set()
    any_changed = False
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line:
                found_sids.add(json.loads(line).get("scenario_id"))

        changed = _rewrite_file(path, scenarios, additions, turns_by_scenario)
        if changed:
            any_changed = True
            label = "would rewrite" if args.check else "rewrote"
            print(f"{label} {path}")

    unresolved = (set(scenarios) | set(additions)) - found_sids
    if unresolved:
        raise CurationError(
            f"curated scenario_ids not found in {root}: {sorted(unresolved)}"
        )

    if args.check:
        return 1 if any_changed else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
