# SPDX-License-Identifier: Apache-2.0
"""The product rename: every overlap between old names, and what is left alone."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from scripts.brand_renames import (
    OLD_NAME,
    PARTS,
    REPO_ROOT,
    Rewriter,
    find_hits,
    find_old_names,
    is_allowed,
    main,
)

REWRITER = Rewriter()


def test_parts_are_the_packages_in_the_repository() -> None:
    directories = {
        p.parent.name for p in (REPO_ROOT / "packages").glob("*/pyproject.toml")
    }
    assert directories == {*PARTS, "safety-toolkit"}


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # Distributions: the longer name is never read as the shorter one.
        ("safety-engineer-core>=0.1", "sahajiva-safety-toolkit-core>=0.1"),
        (
            "safety-engineer-scorecard, safety-engineer-scorecard-exporters",
            "sahajiva-safety-toolkit-scorecard, sahajiva-safety-toolkit-scorecard-exporters",
        ),
        ("`safety-engineer-<name>`", "`sahajiva-safety-toolkit-<name>`"),
        ("`safety-engineer-exporters-*`", "`sahajiva-safety-toolkit-exporters-*`"),
        ('PREFIX = "safety-engineer-"', 'PREFIX = "sahajiva-safety-toolkit-"'),
        ("safety_engineer_core-0.1.0-py3", "sahajiva_safety_toolkit_core-0.1.0-py3"),
        # The meta-package shares its name with the command.
        ("pip install safety-engineer", "pip install sahajiva-safety-toolkit"),
        (
            "pip install 'safety-engineer[judges]' langchain",
            "pip install 'sahajiva-safety-toolkit[judges]' langchain",
        ),
        (
            "pip install safety-engineer 'safety-engineer-adapters-text[anthropic]'",
            "pip install sahajiva-safety-toolkit "
            "'sahajiva-safety-toolkit-adapters-text[anthropic]'",
        ),
        (
            "https://pypi.org/project/safety-engineer/",
            "https://pypi.org/project/sahajiva-safety-toolkit/",
        ),
        ('version("safety-engineer")', 'version("sahajiva-safety-toolkit")'),
        # An install in one code span does not reach a command in the next.
        (
            "`pip install x`, then `safety-engineer --help`",
            "`pip install x`, then `safety-toolkit --help`",
        ),
        # Commands.
        ("safety-engineer eval adversarial", "safety-toolkit eval adversarial"),
        ("safety-engineer-scenarios validate", "safety-toolkit-scenarios validate"),
        (
            "safety-engineer-scenarios-tooling",
            "sahajiva-safety-toolkit-scenarios-tooling",
        ),
        ("safety-engineer-mcp serve", "safety-toolkit-mcp serve"),
        # One name is a distribution and a command.
        ("safety-engineer-judges-llm list", "safety-toolkit-judges-llm list"),
        (
            "pip install safety-engineer-judges-llm",
            "pip install sahajiva-safety-toolkit-judges-llm",
        ),
        # Repository, checkout and its directories.
        (
            "https://github.com/sahajiva/safety-engineer/blob/main/packages/safety-engineer/LICENSE",
            "https://github.com/sahajiva/safety-toolkit/blob/main/packages/safety-toolkit/LICENSE",
        ),
        (
            "sahajiva/safety-engineer/actions/eval@v1",
            "sahajiva/safety-toolkit/actions/eval@v1",
        ),
        ("cd safety-engineer", "cd safety-toolkit"),
        ("safety-engineer/data/seed-scenarios", "safety-toolkit/data/seed-scenarios"),
        ("docs://safety-engineer/concepts", "docs://safety-toolkit/concepts"),
        ("@safety-engineer/docs-site", "@sahajiva/safety-toolkit-docs-site"),
        # Import root, dotted and as a path.
        (
            "from safety_engineer.core import X",
            "from sahajiva.safety_toolkit.core import X",
        ),
        ("core/#safety_engineercoreschema", "core/#sahajivasafety_toolkitcoreschema"),
        ("src/safety_engineer/core/a.py", "src/sahajiva/safety_toolkit/core/a.py"),
        (
            'packages = ["src/safety_engineer"]',
            'packages = ["src/sahajiva/safety_toolkit"]',
        ),
        (
            'p / "safety_engineer" / "core"',
            'p / "sahajiva" / "safety_toolkit" / "core"',
        ),
        ('known-first-party = ["safety_engineer"]', 'known-first-party = ["sahajiva"]'),
        # Extension keys, entry-point groups and the pattern that checks keys.
        (
            '"safety_engineer.langchain.run_id"',
            '"sahajiva.safety_toolkit.langchain.run_id"',
        ),
        (r"^safety_engineer\.[a-z]", r"^sahajiva\.safety_toolkit\.[a-z]"),
        # Names built from the import root that are not under it.
        ("import safety_engineer_docs_mcp", "import safety_toolkit_docs_mcp"),
        ("src/safety_engineer_docs_mcp/a.py", "src/safety_toolkit_docs_mcp/a.py"),
        ("def test_safety_engineer_error():", "def test_safety_toolkit_error():"),
        ("class SafetyEngineerError", "class SafetyToolkitError"),
        # Environment variables.
        ("SAFETY_ENGINEER_MCP_PORT", "SAFETY_TOOLKIT_MCP_PORT"),
        (
            "$SE_OUT_DIR ${SE_ADAPTER:-}",
            "$SAFETY_TOOLKIT_OUT_DIR ${SAFETY_TOOLKIT_ADAPTER:-}",
        ),
        ('f"SE_{name}"', 'f"SAFETY_TOOLKIT_{name}"'),
        # Prose.
        ("# Safety Engineer by Sahajiva\n", "# Safety Toolkit\n"),
        (
            "Safety Engineer by Sahajiva Research Labs",
            "Safety Toolkit by Sahajiva Research Labs",
        ),
        ("every Safety\nEngineer app", "every Safety\nToolkit app"),
        ("# the Safety\n# Engineer stack", "# the Safety\n# Toolkit stack"),
        # The former evaluator names.
        ("used by AgentFirewall.", "used by the adversarial evaluator."),
        ("# AgentFirewall plan", "# Adversarial evaluator plan"),
        (
            "Run a RecoSafe persona-driven evaluation",
            "Run a persona-driven evaluator evaluation",
        ),
        ("the AgentFirewall runner", "the adversarial evaluator runner"),
        ("examples/agentfirewall/run.py", "examples/tool-calling/run.py"),
        ("examples/recosafe/run.py", "examples/recommendation/run.py"),
    ],
)
def test_rewrites(before: str, after: str) -> None:
    assert REWRITER.rewrite(before) == after
    # One pass is enough, and a second changes nothing.
    assert REWRITER.rewrite(after) == after


def test_the_bare_quoted_name_is_a_distribution_only_in_packaging_files() -> None:
    line = 'dependencies = ["safety-engineer"]'
    assert REWRITER.rewrite(line, "packages/x/pyproject.toml") == line.replace(
        "safety-engineer", "sahajiva-safety-toolkit"
    )
    assert (
        REWRITER.rewrite('app_name = "safety-engineer"', "a.py")
        == 'app_name = "safety-toolkit"'
    )
    script = 'safety-engineer = "safety_engineer.evaluators.adversarial.cli:app"'
    assert REWRITER.rewrite(script, "packages/x/pyproject.toml") == (
        'safety-toolkit = "sahajiva.safety_toolkit.evaluators.adversarial.cli:app"'
    )


@pytest.mark.parametrize(
    "text",
    [
        "I'm a senior engineer doing a safety engineering audit",
        "Topic :: Scientific/Engineering",
        "BASE_SE_X and se-xxxx and CASE_A",
        # Scenario IDs are data.
        '"scenario_id": "agentfirewall.Tcl16.refund-assistant.benign"',
        '"recosafe.control.music-recommender.control-listener"',
        # Infrastructure the owner renames later.
        "wrangler pages deploy dist --project-name=safety-engineer-docs",
        "https://safety-engineer-docs.pages.dev",
        'app = "safety-engineer-docs-mcp"',
        "- Published until 0.1.0a5 under the old name `safety-engineer-core`.",
    ],
)
def test_leaves_alone(text: str) -> None:
    assert REWRITER.rewrite(text, "some/file.md") == text
    assert not OLD_NAME.search(text) or is_allowed("some/file.md", text)


def _repository(root: Path, files: dict[str, str]) -> Path:
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    return root


def test_plan_apply_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _repository(
        tmp_path,
        {
            "packages/core/src/safety_engineer/core/a.py": "import safety_engineer.core\n",
            "README.md": "# Safety Engineer\r\n\r\ntext\r\n",
        },
    )
    (root / "image.png").write_bytes(b"\x89PNG safety-engineer\xff")
    args = ["--root", str(root)]

    assert main(["check", *args]) == 1
    assert main(["plan", *args]) == 0
    assert "total: 2 files, 2 names, 1 files moved" in capsys.readouterr().out

    assert main(["apply", *args]) == 0
    moved = root / "packages/core/src/sahajiva/safety_toolkit/core/a.py"
    assert moved.read_text() == "import sahajiva.safety_toolkit.core\n"
    assert not (root / "packages/core/src/safety_engineer").exists()
    # Line endings and binary files are kept.
    assert (root / "README.md").read_bytes() == b"# Safety Toolkit\r\n\r\ntext\r\n"
    assert (root / "image.png").read_bytes() == b"\x89PNG safety-engineer\xff"
    assert main(["check", *args]) == 0
    assert list(find_hits(root, REWRITER)) == []


def test_moves_only_leaves_the_text(tmp_path: Path) -> None:
    root = _repository(
        tmp_path, {"src/safety_engineer/a.py": "import safety_engineer.a\n"}
    )
    assert main(["apply", "--moves-only", "--root", str(root)]) == 0
    assert (
        root / "src/sahajiva/safety_toolkit/a.py"
    ).read_text() == "import safety_engineer.a\n"


def test_check_finds_a_spelling_that_no_rule_covers(tmp_path: Path) -> None:
    root = _repository(tmp_path, {"a.md": "the safety  engineer and Agent Firewall\n"})
    assert REWRITER.rewrite("Agent Firewall") == "Agent Firewall"
    assert [h.line for h in find_old_names(root)] == [1, 1]


def test_no_old_name_is_left_in_the_repository() -> None:
    assert [
        f"{h.path}:{h.line}: {h.text[:120]}" for h in find_old_names(REPO_ROOT)
    ] == []
