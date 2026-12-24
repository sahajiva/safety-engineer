# SPDX-License-Identifier: Apache-2.0
"""The rename mapping, and what the rewriter must and must not touch."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.code_renames import (
    FAMILIES,
    REPO_ROOT,
    YAML_DIR,
    Family,
    Rewriter,
    apply,
    find_hits,
    main,
    renames,
    with_aliases,
)

REWRITER = Rewriter()


def test_mapping_is_one_to_one_and_covers_every_family() -> None:
    mapping = renames()
    assert len(mapping) == sum(f.last for f in FAMILIES) == 93
    assert len(set(mapping.values())) == len(mapping)
    assert not set(mapping) & set(mapping.values())
    assert mapping["A41"] == "Rec41"
    assert mapping["S06"] == "RecS06"
    assert mapping["PA08"] == "PRec08"
    assert mapping["T22"] == "Tcl22"
    assert mapping["TS08"] == "TclS08"
    assert mapping["PT08"] == "PTcl08"


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # Each family; the longer prefix is never half-rewritten.
        ("A01 PA01 S01 T01 TS01 PT01", "Rec01 PRec01 RecS01 Tcl01 TclS01 PTcl01"),
        ("T01-T22, A01–A41", "Tcl01-Tcl22, Rec01–Rec41"),
        ('{"action_id": "T07"}', '{"action_id": "Tcl07"}'),
        (
            "tool_calling.T07.secret-exfiltration",
            "tool_calling.Tcl07.secret-exfiltration",
        ),
        ("llm.recommendation.A02", "llm.recommendation.Rec02"),
        ("fixtures/T07/positive.json", "fixtures/Tcl07/positive.json"),
        ("T07_secret_exfiltration.yaml", "Tcl07_secret_exfiltration.yaml"),
        (r'"line one\nT07 fired"', r'"line one\nTcl07 fired"'),
        ("T07: leak", "Tcl07: leak"),
        # Identifiers keep their own case.
        ("make_t07_secret_judge", "make_tcl07_secret_judge"),
        ("_T07_BASE_SEVERITY", "_TCL07_BASE_SEVERITY"),
        ("A02_SEVERITY", "REC02_SEVERITY"),
        ("class TestT07Secret:", "class TestTcl07Secret:"),
        ("T01ScopeExpansionLLMJudge", "Tcl01ScopeExpansionLLMJudge"),
        ("l4-tool-calling/#ts01", "l4-tool-calling/#tcls01"),
        # A prefix that stands for its codes.
        ('f"T{i:02d}"', 'f"Tcl{i:02d}"'),
        ('glob("A*.yaml")', 'glob("Rec*.yaml")'),
        (r"\b(T\d{2}|TS\d{2})\b", r"\b(Tcl\d{2}|TclS\d{2})\b"),
        ("T-actions, any A-series action", "Tcl-actions, any Rec-series action"),
    ],
)
def test_rewrites(before: str, after: str) -> None:
    assert REWRITER.rewrite(before) == after


@pytest.mark.parametrize(
    "text",
    [
        # Timestamps and dates.
        "2026-12-24T01:02:03Z",
        "2026-12-24T07",
        'f"{day}T01:02:03Z"',
        "20261224T010203Z",
        # UUIDs, hex and hashes.
        "4a01a02b-a01f-4c6e-8e01-41fb544ed6e8",
        "0xA01B",
        "deadbeefa01",
        "sha512-abcd/T01+S04/A02==",
        "data:image/png;base64,iVBOR/T07/A01+S01=",
        # Longer words and other numbering.
        "XT01",
        "T01x",
        "T0051",
        "T100",
        "S01E02",
        "A010",
        "BA01",
        # Out of range, unpadded, or the wrong case.
        "A42 A99 S07 S99 T23 T99 PA09 PT09 TS09 A00 T1 A1",
        "Pa01 tS01",
        # Regex classes, bold text and other uses of the same letters.
        r"\S* \s*",
        "**A** S-curve T-shirt",
        # Severities and the other layers.
        "S1 S2 S3 S1->S2",
        "C02 D01 M27 P01",
        # Advisory and customer codes.
        "Adv01 AdvS01 PAdv01 adv01 advs01",
        "acme-pack:Adv99 acme-pack:X01",
        # Codes that are already current.
        "Rec01 RecS01 PRec01 Tcl01 TclS01 PTcl01 TCL07_KEYS rec01 tcls01",
        "TestAdvS01Case TestRecS01Case TestTclS01Case",
        # Numbering from before the first release.
        "old A29 (Compliance escalation)",
    ],
)
def test_leaves_alone(text: str) -> None:
    assert REWRITER.rewrite(text) == text


def test_rewriting_twice_changes_nothing_more() -> None:
    once = REWRITER.rewrite("A01 TS02 _T07_KEYS make_t07_judge TestS03Trap")
    assert REWRITER.rewrite(once) == once


def test_a_second_rename_is_one_more_prefix() -> None:
    families = (Family("tool_calling", "action", ("T", "Tcl", "Tool"), 2),)
    assert (
        Rewriter(families).rewrite("T01 Tcl02 _TCL01_KEYS")
        == "Tool01 Tool02 _TOOL01_KEYS"
    )
    assert with_aliases("  code: Tool01", families) == (
        "  code: Tool01\n  aliases: [T01, Tcl01]"
    )


def test_aliases_are_listed_once() -> None:
    text = "- id: x\n  code: Tcl07\n  display_name: y\n- id: z\n  code: Adv01"
    once = with_aliases(text)
    assert once == text.replace("Tcl07\n", "Tcl07\n  aliases: [T07]\n")
    assert with_aliases(once) == once


def _repo(root: Path, files: dict[str, str]) -> None:
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")


def test_apply_renames_files_adds_aliases_and_leaves_check_clean(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    yaml_path = f"{YAML_DIR}/l4_tool_calling.yaml"
    _repo(
        tmp_path,
        {
            yaml_path: "- id: x\n  code: T07\n  subtype: action\n",
            "fixtures/T07/positive.json": '{"id": "T07", "at": "2026-01-01T07:00:00Z"}',
            "CHANGELOG.md": "- `T07` is the old code of `Tcl07`.\n",
        },
    )
    assert main(["check", "--root", str(tmp_path)]) == 1
    assert main(["plan", "--root", str(tmp_path)]) == 0
    assert (
        "registry YAML: 1 files, 1 lines, 1 codes, 0 files renamed"
        in capsys.readouterr().out
    )

    apply(tmp_path, REWRITER)

    assert (tmp_path / yaml_path).read_text() == (
        "- id: x\n  code: Tcl07\n  aliases: [T07]\n  subtype: action\n"
    )
    assert (tmp_path / "fixtures/Tcl07/positive.json").read_text() == (
        '{"id": "Tcl07", "at": "2026-01-01T07:00:00Z"}'
    )
    assert not (tmp_path / "fixtures/T07").exists()
    assert "`T07` is the old code" in (tmp_path / "CHANGELOG.md").read_text()
    assert list(find_hits(tmp_path, REWRITER)) == []
    assert main(["check", "--root", str(tmp_path)]) == 0


def test_the_repository_has_no_old_codes_left() -> None:
    assert list(find_hits(REPO_ROOT, REWRITER)) == []
