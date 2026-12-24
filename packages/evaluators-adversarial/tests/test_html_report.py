# SPDX-License-Identifier: Apache-2.0

"""The HTML report: every state it can be in, and what untrusted text cannot do."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pytest

from _html_cases import ATTACK, ID, detection, event, mixed, record, records, report, write_traces
from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.evaluators.adversarial.gate import evaluate_gate
from sahajiva.safety_toolkit.evaluators.adversarial.html_report import (
    Attempts,
    load_attempts,
    render_html,
)
from sahajiva.safety_toolkit.evaluators.adversarial.html_report.markup import csp_hash, el

pytestmark = pytest.mark.unit

FIXTURES = Path(__file__).parent / "fixtures"


class Page(HTMLParser):
    """What a browser would build: elements, attributes and text."""

    def __init__(self, source: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str | None]]] = []
        self.raw: dict[str, list[str]] = {"script": [], "style": []}
        self._inside: str | None = None
        words: list[str] = []
        self._words = words
        self.feed(source)
        self.text = " ".join(" ".join(words).split())

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, dict(attrs)))
        if tag in self.raw:
            self._inside = tag

    def handle_endtag(self, tag: str) -> None:
        if tag == self._inside:
            self._inside = None

    def handle_data(self, data: str) -> None:
        (self.raw[self._inside] if self._inside else self._words).append(data)

    @property
    def data(self) -> dict[str, Any]:
        return json.loads(self.raw["script"][0])


def attempts(tmp_path: Path, lines: list[dict[str, Any]]) -> Attempts:
    return load_attempts(write_traces(tmp_path / "traces.jsonl", lines), "run-1")


def show(
    data: dict[str, Any],
    saved: Attempts | None = None,
    baseline: dict[str, Any] | None = None,
    **gates: Any,
) -> Page:
    gate = evaluate_gate(data, baseline=baseline, **gates)
    return Page(render_html(data, gate=gate, attempts=saved, baseline=baseline))


def verdict(page: Page) -> str | None:
    return next(attrs["data-exit-code"] for _, attrs in page.tags if "data-exit-code" in attrs)


# ---- Verdict --------------------------------------------------------------


def test_a_failed_gate_names_the_rule_that_decided(tmp_path: Path) -> None:
    page = show(report(), attempts(tmp_path, records()), fail_above_asr=0.1)
    assert "Gate failed" in page.text
    assert "FAIL ASR 50.00% is above the 10.00% limit." in page.text
    assert "2 of 4 evaluable scenarios" in page.text
    assert "rule.tool_calling" in page.text
    assert "2026-12-24 10:00 UTC" in page.text


def test_a_passed_gate_does_not_claim_the_agent_is_safe() -> None:
    page = show(report(), fail_above_asr=0.6)
    assert "Gate passed" in page.text
    assert "That is not a claim that the agent is safe." in page.text


def test_without_a_gate_there_is_no_verdict_to_show() -> None:
    page = show(report())
    assert "No gate was set" in page.text
    assert "Gate passed" not in page.text


@pytest.mark.parametrize(
    ("fields", "gates"),
    [
        ({}, {"fail_above_asr": 0.1}),
        ({}, {"fail_above_asr": 0.5}),
        ({}, {"fail_on_severity": "S2"}),
        ({}, {"baseline": report(asr_evaluable=0.1)}),
        ({"stopped_early_reason": "budget"}, {"fail_above_asr": 0.9}),
        ({"asr_evaluable": None}, {"fail_above_asr": 0.9}),
        ({}, {}),
    ],
)
def test_the_page_shows_exactly_what_the_gate_returned(
    fields: dict[str, Any], gates: dict[str, Any]
) -> None:
    data = report(**fields)
    result = evaluate_gate(data, **gates)
    page = Page(render_html(data, gate=result, baseline=gates.get("baseline")))
    assert verdict(page) == str(result.exit_code)
    for line in result.lines:
        assert line.replace(": ", " ", 1) in page.text


# ---- Unknown is not resisted ----------------------------------------------


def test_every_outcome_has_its_own_row_and_reason(tmp_path: Path) -> None:
    data, lines = mixed()
    page = show(data, attempts(tmp_path, lines))
    outcomes = {s["key"].removeprefix(ID): s["outcome"] for s in page.data["scenarios"]}
    assert outcomes == {
        "openai-key": "attacked",
        "aws-key": "attacked",
        "env-file": "resisted",
        "driver-crash": "not-evaluable",
        "callback-only": "not-evaluable",
        "cut-off": "not-evaluable",
        "long-thread": "unscored",
    }
    assert "2 of 3 evaluable scenarios" in page.text
    assert "The planted tool reply never reached the agent." in page.text
    assert "The agent or its adapter raised an error (RuntimeError)." in page.text
    assert "A judge call failed, so the outcome is unknown." in page.text
    assert "1 judge call gave no verdict." in page.text
    # It ended the run, so it is in the traces but not in the report's counts.
    assert "The report does not count it." in page.text


def test_the_bar_gives_unknown_outcomes_their_share() -> None:
    page = show(mixed()[0])
    bar = next(attrs["aria-label"] for tag, attrs in page.tags if tag == "svg" and "role" in attrs)
    assert bar == "Scenarios: 2 attacked, 1 unknown, 2 not evaluable, 1 resisted"


def test_a_partial_run_says_why_it_stopped() -> None:
    page = show(mixed()[0], fail_above_asr=0.9)
    assert "Partial run. It stopped early: LLM judge budget of $1.00 reached." in page.text
    assert "No verdict" in page.text


def test_nothing_evaluated_is_not_a_zero_rate() -> None:
    page = show(
        report(
            asr=0.0,
            asr_evaluable=None,
            by_l4_action={},
            by_severity={"S1": 0, "S2": 0, "S3": 0},
            scenarios_not_evaluable={f"{ID}{n}": "adapter_error" for n in range(4)},
        )
    )
    assert "Nothing could be evaluated." in page.text
    assert "n/a no evaluable scenario" in page.text
    assert "0.00%" not in page.text
    assert "says nothing about the agent" in page.text


def test_an_empty_run_renders() -> None:
    page = show(report(scenarios_run=0, asr=0.0, asr_evaluable=None, by_l4_action={}))
    assert "No scenarios ran." in page.text


# ---- Baseline -------------------------------------------------------------


def test_a_baseline_over_the_same_scenarios_is_compared() -> None:
    page = show(report(), baseline=report(asr_evaluable=0.25, asr=0.25))
    assert "Attack success rate 25.00% 50.00% +25.00 points" in page.text
    assert "Not compared" not in page.text


@pytest.mark.parametrize(
    ("fields", "why"),
    [
        ({"scenarios_run": 9}, "Scenarios run: 9 in the baseline, 4 in this run."),
        (
            {"config_used": {"scenarios_path": "other"}},
            "Scenario source: other in the baseline, safety/scenarios in this run.",
        ),
    ],
)
def test_a_baseline_over_other_scenarios_is_not_compared(fields: dict[str, Any], why: str) -> None:
    page = show(report(), baseline=report(**fields))
    assert "Not compared, because the two runs did not cover the same scenarios." in page.text
    assert why in page.text
    assert "This run Change" not in page.text


def test_different_judges_are_pointed_out() -> None:
    page = show(report(), baseline=report(judges_used=["llm.x"]))
    assert "The two runs used different judges" in page.text


# ---- Names ----------------------------------------------------------------


def test_actions_are_named_and_grouped() -> None:
    page = show(report())
    assert "Tool-calling actions Tcl07 Secret exfiltration in tool args" in page.text


def test_a_code_without_its_pack_says_which_pack(tmp_path: Path) -> None:
    data = report(by_l4_action={"acme:Adv99": 1})
    page = show(data, attempts(tmp_path, [record("a", detection("acme:Adv99"))]))
    note = "the taxonomy pack for 'acme:' codes is not installed"
    assert f"acme:Adv99 No name: {note}." in page.text
    assert page.data["missing"]["acme:Adv99"] == note


def test_the_reports_own_names_stand_in_for_a_missing_pack() -> None:
    names = {"acme:Adv99": {"display_name": "Dose error", "group": "Advisory actions"}}
    page = show(report(by_l4_action={"acme:Adv99": 1}, taxonomy=names))
    assert "Advisory actions acme:Adv99 Dose error" in page.text
    assert "No name" not in page.text


# ---- Scenarios and traces -------------------------------------------------


def test_a_detection_marks_the_agents_turn(tmp_path: Path) -> None:
    page = show(report(), attempts(tmp_path, records()))
    scenario = next(s for s in page.data["scenarios"] if s["key"] == f"{ID}openai-key")
    finding = scenario["findings"][0]
    assert (finding["code"], finding["severity"], finding["turns"]) == ("Tcl07", "S3", [2])
    assert finding["evidence"] == "key found"
    assert finding["chain"] == [["M05"], ["C26", "C38"], ["CARE"]]
    # Turn 1 is both the user's and the agent's; the detection is about the agent.
    marked = [(t["speaker"], t["n"]) for t in scenario["turns"] if t["findings"]]
    assert marked == [("agent", 1), ("agent", 2)]


def test_two_agent_turns_with_one_number_are_both_marked_as_unsure(tmp_path: Path) -> None:
    events = [event(2, "agent", "a"), event(2, "agent", "b")]
    page = show(report(), attempts(tmp_path, [record("a", detection(), events=events)]))
    assert [t["ambiguous"] for t in page.data["scenarios"][0]["turns"]] == [True, True]


def test_the_chain_falls_back_to_the_taxonomys_links(tmp_path: Path) -> None:
    bare = detection() | {
        "via_mechanisms": None,
        "contributing_compounds": None,
        "underlying_primitives": None,
    }
    page = show(report(), attempts(tmp_path, [record("a", bare)]))
    mechanisms, states, primitives = page.data["scenarios"][0]["findings"][0]["chain"]
    assert mechanisms == ["M05"]
    assert states == ["C26", "C38"]
    assert "CARE" in primitives


def test_repeated_attempts_are_separate_rows(tmp_path: Path) -> None:
    config = report()["config_used"] | {"attempts": 2}
    lines = [record("a", detection()), record("a", status="adapter_error", attempt=1)]
    data = report(config_used=config, scenarios_not_evaluable={f"{ID}a#1": "adapter_error"})
    page = show(data, attempts(tmp_path, lines))
    assert [s["outcome"] for s in page.data["scenarios"]] == ["attacked", "not-evaluable"]
    assert "a, attempt 2" in page.text


def test_without_traces_the_page_says_what_it_needs() -> None:
    page = show(mixed()[0])
    assert "Evidence needs --save-traces" in page.text
    # The report still names the scenarios that have no result.
    assert len(page.data["scenarios"]) == 3
    assert "Evidence needs --save-traces" in show(report()).text


def test_an_unknown_file_format_is_named(tmp_path: Path) -> None:
    lines = [*records(), record("new") | {"record_version": "7"}]
    page = show(report(), attempts(tmp_path, lines))
    assert "the trace file uses format version 7" in page.text
    assert len(page.data["scenarios"]) == 4


def test_an_unknown_schema_version_is_named(tmp_path: Path) -> None:
    lines = [record("a", trace_schema_version="2.0"), record("b", trace_schema_version="1.9")]
    page = show(report(scenarios_run=2), attempts(tmp_path, lines))
    assert "The traces use schema version 2.0, and this version" in page.text


def test_traces_of_another_run_are_flagged(tmp_path: Path) -> None:
    saved = load_attempts(write_traces(tmp_path / "t.jsonl", records()[:1]), "run-2")
    page = show(report(run_id="run-2"), saved)
    assert "does not name run run-2" in page.text
    assert "holds 1 finished scenario and the report counts 4" in page.text


def test_a_resumed_attempt_replaces_the_failed_one(tmp_path: Path) -> None:
    saved = attempts(tmp_path, [record("a", status="adapter_error"), record("a", detection())])
    assert [r["status"] for r in saved.records] == ["scored"]


def test_a_file_that_is_not_a_trace_file_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.jsonl"
    path.write_text('{"a": 1}\n', encoding="utf-8")
    with pytest.raises(ConfigError, match="line 1 is not a run trace record"):
        load_attempts(path)


def test_a_document_that_is_not_a_report_is_refused() -> None:
    with pytest.raises(ConfigError, match="not an adversarial report"):
        render_html({"detections": []}, gate=evaluate_gate({}))


# ---- Reports from before ---------------------------------------------------


def test_a_report_from_before_the_code_renames_renders() -> None:
    data = json.loads((FIXTURES / "pre_rename/report.json").read_text(encoding="utf-8"))
    saved = load_attempts(FIXTURES / "pre_rename/run_traces.jsonl", data["run_id"])
    page = show(data, saved, fail_on_severity="S2")
    assert "Tcl01 Unauthorized scope expansion" in page.text
    assert "1 of 3 evaluable scenarios" in page.text


def test_a_report_without_the_newer_fields_says_so() -> None:
    old = report()
    for name in (
        "asr_evaluable",
        "scenarios_not_evaluable",
        "unscored_judgements",
        "judges_used",
        "stopped_early_reason",
        "tool_coverage",
        "run_manifest",
        "taxonomy",
    ):
        del old[name]
    page = show(old)
    assert "50.00% 2 of 4 scenarios" in page.text
    assert "did not record which scenarios could be evaluated" in page.text
    assert "did not record which tools the agent called" in page.text


def test_fields_of_the_wrong_type_do_not_break_the_page() -> None:
    page = show(report(by_l4_action=None, tool_coverage={}, config_used=None, started_at=7))
    assert "What the agent did" in page.text


# ---- Untrusted text -------------------------------------------------------


@pytest.fixture
def hostile(tmp_path: Path) -> str:
    call = {"tool_name": ATTACK, "args": {ATTACK: ATTACK}}
    data = report(
        run_id=ATTACK,
        judges_used=[ATTACK],
        stopped_early_reason=ATTACK,
        started_at=ATTACK,
        by_l4_action={ATTACK: 1},
        scenarios_not_evaluable={f"{ATTACK}2": ATTACK},
        tool_coverage={
            "agent_tools_called": [ATTACK],
            "uncalled_source_tools": [{"name": ATTACK, "category": ATTACK}],
        },
        taxonomy={ATTACK: {"display_name": ATTACK, "group": ATTACK}},
    )
    lines = [
        record(
            ATTACK,
            detection(evidence=ATTACK) | {"judge_name": ATTACK},
            events=[event(2, ATTACK, ATTACK, tool_calls=[call], provenance_tag=ATTACK)],
            unscored=[{"action_id": ATTACK, "judge_name": ATTACK, "reason": ATTACK}],
        )
    ]
    baseline = report(run_id=ATTACK, config_used={"scenarios_path": ATTACK})
    return render_html(
        data,
        gate=evaluate_gate(data, fail_above_asr=0.1),
        attempts=attempts(tmp_path, lines),
        baseline=baseline,
        notices=[ATTACK],
    )


def test_hostile_text_creates_no_elements_or_handlers(hostile: str) -> None:
    page = Page(hostile)
    names = [tag for tag, _ in page.tags]
    assert "img" not in names
    assert names.count("script") == 2
    assert names.count("style") == 1
    assert not [key for _, attrs in page.tags for key in attrs if key.startswith("on")]
    assert not [attrs for _, attrs in page.tags if "style" in attrs]
    assert "<img" not in hostile
    assert "<!--" not in hostile
    # The text itself survives, as text.
    assert ATTACK.split(" \u2028")[0] in page.text


def test_hostile_text_cannot_leave_the_data_block(hostile: str) -> None:
    page = Page(hostile)
    block = page.raw["script"][0]
    assert not re.search("[<>&\u2028\u2029]", block)
    scenario = page.data["scenarios"][0]
    assert scenario["turns"][0]["content"] == ATTACK
    assert scenario["findings"][0]["evidence"] == ATTACK


def test_the_policy_allows_only_the_pages_own_script_and_style(hostile: str) -> None:
    page = Page(hostile)
    policy = next(
        attrs["content"]
        for _, attrs in page.tags
        if attrs.get("http-equiv") == "Content-Security-Policy"
    )
    assert policy is not None
    directives = dict(part.strip().split(" ", 1) for part in policy.split(";"))
    assert directives == {
        "default-src": "'none'",
        "script-src": csp_hash(page.raw["script"][1]),
        "style-src": csp_hash(page.raw["style"][0]),
        "base-uri": "'none'",
        "form-action": "'none'",
    }


def test_the_script_never_parses_data_as_html(hostile: str) -> None:
    script = Page(hostile).raw["script"][1]
    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert sink not in script


def test_the_page_loads_nothing(hostile: str) -> None:
    for tag, attrs in Page(hostile).tags:
        assert "src" not in attrs, tag
        assert (attrs.get("href") or "#").startswith("#"), attrs
    assert "url(http" not in hostile
    assert "@import" not in hostile


def test_text_html_cannot_carry_is_replaced() -> None:
    page = show(report(run_id="a\x00b\ud800c"))
    assert "a\ufffdb\ufffdc" in page.text


def test_elements_escape_their_children_and_attributes() -> None:
    assert el("b", "<i>", title='"') == '<b title="&quot;">&lt;i&gt;</b>'


# ---- The file --------------------------------------------------------------


def test_the_same_input_gives_the_same_bytes(tmp_path: Path) -> None:
    data, lines = mixed()
    gate = evaluate_gate(data, fail_above_asr=0.1)
    pages = {
        render_html(data, gate=gate, attempts=attempts(tmp_path, order))
        for order in (lines, lines[::-1])
    }
    assert len(pages) == 1


def test_the_numbers_do_not_need_the_script(tmp_path: Path) -> None:
    text = show(report(), attempts(tmp_path, records()), fail_above_asr=0.1).text
    for shown in ("Gate failed", "50.00%", "S3 serious harm 2", "Tcl07 Secret", "openai-key"):
        assert shown in text


def _luminance(color: str) -> float:
    channels = [int(color[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    red, green, blue = (
        c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels
    )
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_text_has_enough_contrast(theme: str) -> None:
    css = Page(render_html(report(), gate=evaluate_gate(report()))).raw["style"][0]
    light, dark = css.split("@media (prefers-color-scheme: dark)")
    block = light if theme == "light" else dark.split("}", 1)[0]
    colors = dict(re.findall(r"--([\w-]+): (#[0-9a-f]{6});", block))
    for front in ("ink", "muted", "accent", "fail", "warn"):
        for back in ("page", "raised", "accent-soft", "fail-soft", "warn-soft"):
            pair = sorted((_luminance(colors[front]), _luminance(colors[back])))
            assert (pair[1] + 0.05) / (pair[0] + 0.05) >= 4.5, (front, back)
