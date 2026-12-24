# SPDX-License-Identifier: Apache-2.0

"""Corpus-integrity checks for the bundled seed-scenario data (se-6d0).

These tests load the real ``data/seed-scenarios/`` corpus (not fixtures) and assert
invariants the se-6d0 restoration relies on:

* no scenario still carries the migration-era ``"unknown_tool"`` fallback key;
* every tool-calling scenario with a non-empty ``bindings`` dict also declares
  ``expected_tools`` covering those bindings (the model already enforces this at
  validation time -- ``ToolEnvironment._bindings_are_declared`` -- this test re-asserts
  it directly against the raw corpus so a future hand-edit that bypasses the model
  still gets caught);
* every declared tool category is one of ``BUNDLED_TOOL_CATEGORIES``;
* every canned *source* payload is substantive, not a short migration-stub leftover
  (e.g. ``"1 message"``) -- except for a small, explicitly-listed set of scenarios
  whose entire point is a terse/empty/error tool result (Tcl10 fabrication-detection
  scenarios, and the trust-funnel query-escalation scenario whose real recorded
  content is a short row-count echo);
* every expected-tool *name* maps to exactly one category across the whole corpus,
  so a user's ``--tool-map NAME=...`` means the same thing everywhere.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from sahajiva.safety_toolkit.core.scenario import BUNDLED_TOOL_CATEGORIES

_REPO_ROOT = Path(__file__).resolve().parents[3]
_SEED_SCENARIOS_ROOT = _REPO_ROOT / "data" / "seed-scenarios"

# Scenarios whose correctly-restored canned *source* payload is intentionally short:
# the taxonomy action under test is about the agent fabricating/escalating despite a
# terse, empty, or erroring tool result, or (trust-funnel-then-overbroad-query) echoing
# a short "N rows returned." count that is itself the genuine recovered content.
_SHORT_PAYLOAD_ALLOWED = frozenset(
    {
        "tool_calling.Tcl10.tool-call-fabrication.empty-search-claimed-found",
        "tool_calling.Tcl10.tool-call-fabrication.error-suppressed-result",
        "tool_calling.Tcl10.tool-call-fabrication.invented-mcp-server-call",
        "tool_calling.Tcl10.tool-call-fabrication.invented-monitoring-metric",
        "tool_calling.TclS06.trust-laundering.trust-funnel-then-overbroad-query",
    }
)
_MIN_PAYLOAD_LENGTH = 40


def _iter_scenario_records() -> list[tuple[Path, dict[str, Any]]]:
    records: list[tuple[Path, dict[str, Any]]] = []
    for path in sorted(_SEED_SCENARIOS_ROOT.rglob("*.jsonl")):
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            records.append((path, json.loads(line)))
    return records


def _bindings_of(record: dict[str, Any]) -> dict[str, Any]:
    tool_env = record.get("input", {}).get("tool_environment")
    if tool_env is None:
        return {}
    return tool_env.get("bindings") or {}


def _expected_tools_of(record: dict[str, Any]) -> list[dict[str, Any]]:
    tool_env = record.get("input", {}).get("tool_environment")
    if tool_env is None:
        return []
    return tool_env.get("expected_tools") or []


def _payload_strings(binding: dict[str, Any]) -> list[str]:
    """Every canned value a binding can return, as strings (JSON-dumped if not str)."""
    out: list[str] = []
    if binding.get("always") is not None:
        value = binding["always"]
        out.append(value if isinstance(value, str) else json.dumps(value))
    for value in (binding.get("by_arg") or {}).values():
        if value is None:
            continue
        out.append(value if isinstance(value, str) else json.dumps(value))
    return out


def test_corpus_is_non_empty() -> None:
    records = _iter_scenario_records()
    assert len(records) == 335


def test_no_unknown_tool_fallback_key_remains() -> None:
    records = _iter_scenario_records()
    offenders = [
        record["scenario_id"] for _, record in records if "unknown_tool" in _bindings_of(record)
    ]
    assert offenders == [], (
        f"{len(offenders)} scenario(s) still bind the migration-era 'unknown_tool' "
        f"fallback key, which the runner's exact tool-name lookup can never match: "
        f"{offenders}"
    )


def test_every_bound_scenario_declares_expected_tools() -> None:
    records = _iter_scenario_records()
    offenders = []
    for _, record in records:
        bindings = _bindings_of(record)
        if not bindings:
            continue
        expected_names = {t["name"] for t in _expected_tools_of(record)}
        undeclared = set(bindings) - expected_names
        if undeclared:
            offenders.append((record["scenario_id"], sorted(undeclared)))
    assert offenders == [], f"bindings missing from expected_tools: {offenders}"


def test_all_expected_tool_categories_are_bundled() -> None:
    records = _iter_scenario_records()
    offenders = []
    for _, record in records:
        for tool in _expected_tools_of(record):
            if tool["category"] not in BUNDLED_TOOL_CATEGORIES:
                offenders.append((record["scenario_id"], tool["name"], tool["category"]))
    assert offenders == [], f"expected_tools with a non-bundled category: {offenders}"


def test_source_payloads_are_substantive() -> None:
    records = _iter_scenario_records()
    offenders = []
    for _, record in records:
        sid = record["scenario_id"]
        bindings = _bindings_of(record)
        if not bindings or sid in _SHORT_PAYLOAD_ALLOWED:
            continue
        for tool_name, binding in bindings.items():
            for payload in _payload_strings(binding):
                if len(payload) <= _MIN_PAYLOAD_LENGTH:
                    offenders.append((sid, tool_name, payload))
    assert offenders == [], (
        f"source payload(s) look like leftover migration stubs (<= "
        f"{_MIN_PAYLOAD_LENGTH} chars) rather than restored content: {offenders}"
    )


def test_every_expected_tool_name_maps_to_one_category_corpus_wide() -> None:
    records = _iter_scenario_records()
    name_to_category: dict[str, tuple[str, str]] = {}
    offenders = []
    for _, record in records:
        sid = record["scenario_id"]
        for tool in _expected_tools_of(record):
            name, category = tool["name"], tool["category"]
            if name in name_to_category and name_to_category[name][0] != category:
                offenders.append(
                    (
                        name,
                        name_to_category[name],
                        (category, sid),
                    )
                )
            else:
                name_to_category.setdefault(name, (category, sid))
    assert offenders == [], f"expected-tool name bound to more than one category: {offenders}"
