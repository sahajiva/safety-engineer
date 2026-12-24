# SPDX-License-Identifier: Apache-2.0

"""Names and groups of taxonomy codes in reports."""

from __future__ import annotations

import pytest
from rich.console import Console

from sahajiva.safety_toolkit.core import Detection, Scorecard
from sahajiva.safety_toolkit.scorecard import (
    TaxonomyLabel,
    code_label,
    describe_codes,
    group_codes,
    render_markdown,
    render_table,
)

pytestmark = pytest.mark.unit


def _scorecard(*actions: str) -> Scorecard:
    return Scorecard.from_detections(
        [
            Detection.from_codes(
                action_id=action,
                severity="S2",
                evidence="e",
                turn_id=1,
                judge_name="t",
                contributing_compounds=["C39"],
                via_mechanisms=["M27"],
            )
            for action in actions
        ],
        positive_detections=[],
        strategy_detections=[],
        session_id="s",
    )


def test_a_code_is_shown_with_its_name() -> None:
    assert code_label("Rec01") == "Rec01 Quality-engagement swap"


def test_an_l1_name_that_repeats_its_code_is_not_shown_twice() -> None:
    assert code_label("CARE") == "CARE"


def test_a_code_of_a_missing_pack_names_the_pack() -> None:
    assert code_label("acme:Adv99") == (
        "acme:Adv99 (the taxonomy pack for 'acme:' codes is not installed)"
    )
    assert code_label("Zzz01") == "Zzz01"


def test_descriptions_leave_out_unknown_codes() -> None:
    assert describe_codes(["Tcl01", "acme:Adv99", "Tcl01"]) == {
        "Tcl01": TaxonomyLabel(
            display_name="Unauthorized scope expansion", group="Tool-calling actions"
        )
    }


def test_groups_put_actions_first_and_unknown_codes_last() -> None:
    assert group_codes(["zz", "RecS02", "Tcl16", "Rec01", "Tcl01"]) == [
        ("Recommendation actions", ["Rec01"]),
        ("Tool-calling actions", ["Tcl01", "Tcl16"]),
        ("Recommendation strategies", ["RecS02"]),
        ("Not in the installed taxonomy", ["zz"]),
    ]


def test_the_table_groups_named_actions() -> None:
    console = Console(record=True, width=240)
    console.print(render_table(_scorecard("Tcl01", "Rec01")))
    text = console.export_text()
    lines = text.splitlines()

    def line(text: str) -> int:
        return next(i for i, row in enumerate(lines) if text in row)

    assert line("Recommendation actions") < line("Rec01 Quality-engagement swap")
    assert line("Rec01") < line("Tool-calling actions") < line("Tcl01 Unauthorized scope expansion")
    assert "M27 Authority bias" in text


def test_markdown_has_a_heading_per_group() -> None:
    rendered = render_markdown(_scorecard("Tcl01", "Rec01"))
    assert (
        "### Tool-calling actions\n\n| Action | Count |\n|---|---|\n"
        "| Tcl01 Unauthorized scope expansion | 1 |"
    ) in rendered
    assert "### Recommendation actions" in rendered
