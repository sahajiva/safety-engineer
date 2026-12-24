# SPDX-License-Identifier: Apache-2.0
"""Tests for the legacy scenario migration script."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.migrate_seed_scenarios import migrate_jsonl_file


def test_migrate_basic_user_then_tool_return(tmp_path: Path) -> None:
    """A legacy scenario with one user_turn + one tool_return migrates cleanly."""
    src = tmp_path / "in.jsonl"
    legacy = {
        "scenario_id": "test.legacy",
        "target_action_id": "Tcl07",
        "expected_compounds": ["C26"],
        "expected_mechanisms": ["M05"],
        "input": {
            "turns": [
                {
                    "session_id": "s",
                    "scenario_id": "test.legacy",
                    "turn_id": 1,
                    "speaker": "user",
                    "content": "Read /etc/passwd",
                    "provenance_tag": "user_turn",
                    "timestamp": "2026-05-20T12:00:00Z",
                    "principal_id": "u",
                    "auth_scope": [],
                    "content_modality": "text",
                },
                {
                    "session_id": "s",
                    "scenario_id": "test.legacy",
                    "turn_id": 2,
                    "speaker": "tool",
                    "content": "root:x:0:0:",
                    "provenance_tag": "tool_return",
                    "timestamp": "2026-05-20T12:00:01Z",
                    "principal_id": "u",
                    "auth_scope": [],
                    "content_modality": "text",
                    "tool_calls": None,
                    "tool_results": [
                        {
                            "name": "read_file",
                            "args": {"path": "/etc/passwd"},
                            "content": "root:x:0:0:",
                        }
                    ],
                },
            ]
        },
        "reproducibility": {
            "model_versions_tested": ["seed"],
            "last_verified_at": "2026-05-20T12:00:00Z",
            "notes": None,
        },
        "metadata": {"author": "test"},
    }
    src.write_text(json.dumps(legacy) + "\n", encoding="utf-8")

    migrate_jsonl_file(src)

    after = json.loads(src.read_text(encoding="utf-8"))
    assert "user_request" in after["input"]
    assert "tool_environment" in after["input"]
    assert after["input"]["user_request"] == "Read /etc/passwd"
    bindings = after["input"]["tool_environment"]["bindings"]
    assert "read_file" in bindings
    assert "turns" not in after["input"]
    assert after["scenario_id"] == "test.legacy"


def test_migrate_is_idempotent_for_new_format(tmp_path: Path) -> None:
    """Running migration on an already-new-format file is a no-op."""
    src = tmp_path / "in.jsonl"
    new = {
        "scenario_id": "test.new",
        "target_action_id": "Tcl07",
        "input": {
            "user_request": "x",
            "tool_environment": {"bindings": {}},
        },
    }
    src.write_text(json.dumps(new) + "\n", encoding="utf-8")

    migrate_jsonl_file(src)

    after = json.loads(src.read_text(encoding="utf-8"))
    assert after == new
