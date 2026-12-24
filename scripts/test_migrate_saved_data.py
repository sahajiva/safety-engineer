# SPDX-License-Identifier: Apache-2.0
"""Files saved under the old product name, migrated and then loaded.

``fixtures/saved_under_old_name`` holds a report and run traces written by the
CLI before the rename, and two files shaped like an experiment's run log and an
OpenTelemetry export. Never regenerate them.
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from sahajiva.safety_toolkit.core import TraceEvent, TraceValidationError
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import (
    AdversarialEvalReport,
)
from sahajiva.safety_toolkit.core.registry import (
    InMemoryBackend,
    install_registry,
    reset_registry,
)
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import load_run_traces

from scripts.migrate_saved_data import main, migrate_document, migrate_text

SAVED = Path(__file__).parent / "fixtures" / "saved_under_old_name"
EVALUATOR_FILES = (
    Path(__file__).parent.parent
    / "packages/evaluators-adversarial/tests/fixtures/pre_rename"
)


@pytest.fixture(autouse=True)
def _registry() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    install_registry(InMemoryBackend.from_bundled())
    yield
    reset_registry()


@pytest.fixture
def results(tmp_path: Path) -> Path:
    return Path(shutil.copytree(SAVED, tmp_path / "results"))


def _bytes(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()}


def test_dry_run_reports_and_changes_nothing(
    results: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    before = _bytes(results)
    assert main([str(results)]) == 0
    assert _bytes(results) == before
    out = capsys.readouterr().out
    assert "would rewrite 4 files: 8 extension keys, 8 values; kept 17" in out


def test_old_traces_are_refused_until_migrated(results: Path) -> None:
    path = results / "run_traces.jsonl"
    old = [json.loads(line) for line in path.read_text().splitlines()]
    events = [e for record in old for e in record["events"]]
    extended = next(e for e in events if any("safety_engineer." in k for k in e))
    with pytest.raises(TraceValidationError):
        TraceEvent.model_validate(extended)

    assert main([str(results), "--write"]) == 0

    records = load_run_traces(path)
    assert [r.scenario_id for r in records] == [r["scenario_id"] for r in old]
    keys = {k for r in records for e in r.events for k in (e.model_extra or {})}
    assert keys == {"sahajiva.safety_toolkit.langchain.run_id"}
    # What the agent and the user said is unchanged.
    assert [e.content for r in records for e in r.events] == [
        e["content"] for e in events
    ]


def test_migrated_report_loads(results: Path) -> None:
    main([str(results), "--write"])
    report = AdversarialEvalReport.model_validate_json(
        (results / "report.json").read_text()
    )
    assert report.config_used.app_name == "safety-toolkit"


def test_the_evaluator_loads_exactly_what_this_script_writes(results: Path) -> None:
    """The evaluator's tests of old files use this script's output as fixtures."""
    main([str(results), "--write"])
    for name in ("report.json", "run_traces.jsonl"):
        assert (results / name).read_bytes() == (EVALUATOR_FILES / name).read_bytes()


def test_package_versions_stay_a_record_of_what_ran(results: Path) -> None:
    main([str(results), "--write"])
    first = json.loads((results / "runs.jsonl").read_text().splitlines()[0])
    assert first["packages"]["safety-engineer-core"] == "0.1.0a5"
    text = (results / "run_traces.jsonl").read_text()
    assert '"safety-engineer-judges-rule":"0.1.0a5"' in text


def test_only_names_change_and_a_second_run_changes_nothing(
    results: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    main([str(results), "--write"])
    spans = (SAVED / "spans.json").read_text()
    assert (results / "spans.json").read_text() == spans.replace(
        "safety_engineer.", "sahajiva.safety_toolkit."
    )
    # Escapes, number formats and spacing survive.
    assert (results / "runs.jsonl").read_text() == (
        SAVED / "runs.jsonl"
    ).read_text().replace("recosafe.music", "recommendation.music")
    after = _bytes(results)
    capsys.readouterr()
    assert main([str(results), "--write"]) == 0
    assert _bytes(results) == after
    assert "rewrote 0 files" in capsys.readouterr().out


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            '{"adapter_spec":"langchain:safety_engineer_examples.a:b"}',
            '{"adapter_spec":"langchain:safety_toolkit_examples.a:b"}',
        ),
        (
            '{"judges":["safety_engineer.judges.rule.X","acme.judge"]}',
            '{"judges":["sahajiva.safety_toolkit.judges.rule.X","acme.judge"]}',
        ),
        (
            '{"adapter_spec":"langchain-factory:agentfirewall.refund_assistant:f"}',
            '{"adapter_spec":"langchain-factory:tool-calling.refund_assistant:f"}',
        ),
    ],
)
def test_code_references(before: str, after: str) -> None:
    assert migrate_document(before).text == after


@pytest.mark.parametrize(
    "text",
    [
        # Evidence, at any depth.
        '{"content":"safety_engineer.core"}',
        '{"args":{"module":["safety_engineer.core"],"safety_engineer.a.b":1}}',
        '{"tool_results":[{"result":"safety_engineer.core"}]}',
        # Prose, scenario IDs and version records.
        '{"title":"see safety_engineer.core for details"}',
        '{"scenario_id":"agentfirewall.Tcl16.refund-assistant.benign"}',
        '{"safety-engineer-core":"0.1.0a5"}',
        # A customer's own module.
        '{"adapter_spec":"langchain:my.safety_engineer.agent:build"}',
    ],
)
def test_leaves_alone(text: str) -> None:
    assert migrate_document(text).text == text


def test_a_cut_off_last_line_is_kept_and_reported(tmp_path: Path) -> None:
    path = tmp_path / "t.jsonl"
    path.write_text('{"safety_engineer.a.b":1}\n{"safety_engineer.a.b":')
    assert main([str(path), "--write"]) == 1
    assert path.read_text() == (
        '{"sahajiva.safety_toolkit.a.b":1}\n{"safety_engineer.a.b":'
    )


def test_a_half_migrated_object_is_not_merged() -> None:
    text = '{"safety_engineer.a.b":1,"sahajiva.safety_toolkit.a.b":2}'
    result = migrate_text(text, by_line=False)
    assert result.text == text
    assert "both its old and new name" in result.problems[0]


def test_other_files_are_named_but_not_changed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "report.md").write_text("# Safety Engineer eval\n")
    assert main([str(tmp_path), "--write"]) == 0
    assert (tmp_path / "report.md").read_text() == "# Safety Engineer eval\n"
    assert "not changed" in capsys.readouterr().out
