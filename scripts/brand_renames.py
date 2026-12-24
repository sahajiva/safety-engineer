# SPDX-License-Identifier: Apache-2.0
"""Rename the product, its packages and its import root from one mapping.

``RULES`` is the only place the rename is written down::

    uv run python scripts/brand_renames.py plan     # what would change
    uv run python scripts/brand_renames.py apply    # change it
    uv run python scripts/brand_renames.py check    # fail if an old name is left

One old spelling has several new ones: ``safety-engineer`` is a distribution,
a command, a repository, a directory and a URI host. The rules are therefore
tried in order at each position of the text, most specific first, and all in
one pass, so no rule can rewrite what another produced. Text that needs a
person to decide is edited by hand; ``check`` looks for every old spelling, not
only those a rule covers.
"""

from __future__ import annotations

import argparse
import re
import subprocess
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from fnmatch import fnmatch
from pathlib import Path
from typing import Final

REPO_ROOT = Path(__file__).resolve().parent.parent

# The published packages, without the meta-package. Longest first in patterns.
PARTS: Final = (
    "adapters-mcp",
    "adapters-replay",
    "adapters-text",
    "core",
    "evaluators-adversarial",
    "evaluators-persona-driven",
    "exporters-deepeval",
    "exporters-langfuse",
    "exporters-otel",
    "exporters-phoenix",
    "judges-llm",
    "judges-rule",
    "scenario-simulators",
    "scenarios-tooling",
    "scorecard",
    "scorecard-exporters",
)
# Repository projects that are never published but are named like the packages.
PRIVATE_PARTS: Final = ("docs-mcp", "examples")
# Package families named in prose with a placeholder or a part not yet written.
FAMILY_PARTS: Final = ("adapters", "evaluators", "exporters", "judges", "storage")


def _either(names: Sequence[str]) -> str:
    return "|".join(sorted(names, key=lambda n: (-len(n), n)))


@dataclass(frozen=True)
class Rule:
    """Replace ``old`` with ``new`` inside whatever ``pattern`` matches.

    ``pattern`` may take in surrounding text to tell one use from another.
    ``files`` limits the rule to paths matching one of the globs.
    """

    group: str
    pattern: str
    old: str
    new: str
    files: tuple[str, ...] = ()


_DIST = _either((*PARTS, *PRIVATE_PARTS))
_DIST_SNAKE = _either([p.replace("-", "_") for p in PARTS])
# A bare name: not part of a longer hyphenated word, a path or a URL.
_BARE = r"(?<![\w@/.-])safety-engineer(?![\w/-])"
_DIST_FILES = (
    "*pyproject.toml",
    "*uv.lock",
    "scripts/test_release.py",
)
_SCENARIO_ID = r"(?!\.(?:[A-Z]|control\b))"

RULES: Final[tuple[Rule, ...]] = (
    # GitHub. An early draft used the product name as the owner too.
    Rule(
        "repository",
        r"(?<=githubusercontent\.com/)safety-engineer/safety-engineer",
        "safety-engineer/safety-engineer",
        "sahajiva/safety-toolkit",
    ),
    Rule(
        "repository",
        r"sahajiva/safety-engineer",
        "sahajiva/safety-engineer",
        "sahajiva/safety-toolkit",
    ),
    # npm workspace packages.
    Rule(
        "npm package",
        r"@safety-engineer/",
        "@safety-engineer/",
        "@sahajiva/safety-toolkit-",
    ),
    # The one name that is both a distribution and its command.
    Rule(
        "command",
        r"safety-engineer-judges-llm(?= (?:list|dry-run|calibrate|validate|label|--)|"
        r" = \"|`` CLI|` has)",
        "safety-engineer-",
        "safety-toolkit-",
    ),
    # Distributions.
    Rule(
        "distribution",
        rf"safety-engineer-(?:{_DIST})(?!-?[A-Za-z0-9])",
        "safety-engineer-",
        "sahajiva-safety-toolkit-",
    ),
    Rule(
        "distribution",
        rf"safety-engineer-(?:{_either(FAMILY_PARTS)})-(?=[*<`a-z])",
        "safety-engineer-",
        "sahajiva-safety-toolkit-",
    ),
    Rule(
        "distribution",
        r"safety-engineer-(?=[*<{`\"'])",
        "safety-engineer-",
        "sahajiva-safety-toolkit-",
    ),
    Rule(
        "distribution",
        rf"(?<![A-Za-z0-9])safety_engineer_(?:{_DIST_SNAKE})(?![a-z0-9]|_[a-z])",
        "safety_engineer_",
        "sahajiva_safety_toolkit_",
    ),
    # The meta-package, which shares its name with the command.
    Rule(
        "distribution",
        r"pypi\.org/(?:project|pypi)/safety-engineer",
        "safety-engineer",
        "sahajiva-safety-toolkit",
    ),
    Rule(
        "distribution",
        rf"(?:pip install|uv add)(?:(?!safety-engineer)[^\n`#])*{_BARE}",
        "safety-engineer",
        "sahajiva-safety-toolkit",
    ),
    Rule(
        "distribution",
        r"(?<![\w@/.-])safety-engineer(?=\[)",
        "safety-engineer",
        "sahajiva-safety-toolkit",
    ),
    Rule(
        "distribution",
        r"(?<=\")safety-engineer(?=\")|(?m:^)safety-engineer(?= = \{)",
        "safety-engineer",
        "sahajiva-safety-toolkit",
        files=_DIST_FILES,
    ),
    Rule(
        "distribution",
        r"\b(?:version|requires|distribution)\(\"safety-engineer\"",
        "safety-engineer",
        "sahajiva-safety-toolkit",
    ),
    Rule(
        "distribution",
        r"`safety-engineer`(?= (?:installs|is the meta|or `safety-engineer-|"
        r"distribution|are documented|OSS))",
        "safety-engineer",
        "sahajiva-safety-toolkit",
    ),
    # Everything else spelled this way: the command, the checkout directory,
    # the URI host, temporary names.
    Rule("command", r"safety-engineer", "safety-engineer", "safety-toolkit"),
    # The import root. Names built from it that are not under it come first.
    Rule(
        "identifier",
        r"(?<=[A-Za-z0-9_])safety_engineer|safety_engineer(?=_[a-z])",
        "safety_engineer",
        "safety_toolkit",
    ),
    # A heading's anchor drops the dots of the module path in it.
    Rule(
        "path",
        r"(?<=#)safety_engineer(?=[a-z])",
        "safety_engineer",
        "sahajivasafety_toolkit",
    ),
    Rule(
        "path",
        r"(?<=/)safety_engineer(?![\w.])|safety_engineer(?=/)",
        "safety_engineer",
        "sahajiva/safety_toolkit",
    ),
    Rule(
        "path",
        r"\"safety_engineer\"(?= / \")",
        '"safety_engineer"',
        '"sahajiva" / "safety_toolkit"',
    ),
    Rule(
        "import root",
        r"known-first-party = \[\"safety_engineer\"",
        "safety_engineer",
        "sahajiva",
    ),
    Rule(
        "import root",
        r"safety_engineer(?=\\\.)",
        "safety_engineer",
        r"sahajiva\.safety_toolkit",
    ),
    Rule(
        "import root", r"safety_engineer", "safety_engineer", "sahajiva.safety_toolkit"
    ),
    # Classes and environment variables.
    Rule("identifier", r"SafetyEngineer", "SafetyEngineer", "SafetyToolkit"),
    Rule("identifier", r"safetyengineer", "safetyengineer", "safetytoolkit"),
    Rule("environment", r"SAFETY_ENGINEER", "SAFETY_ENGINEER", "SAFETY_TOOLKIT"),
    Rule("environment", r"(?<![A-Za-z0-9_])SE_(?=[A-Z*{])", "SE_", "SAFETY_TOOLKIT_"),
    # The product name, also where a line break splits it.
    Rule(
        "product",
        r"Safety Engineer by Sahajiva(?! Research)",
        "Safety Engineer by Sahajiva",
        "Safety Toolkit",
    ),
    Rule(
        "product",
        r"(?<=Safety)(?: |[ \t]*\n[ \t]*(?:[#>*] ?)?[ \t]*)Engineer(?![a-z])",
        "Engineer",
        "Toolkit",
    ),
    Rule("product", r"(?<=safety )engineer(?= docs)", "engineer", "toolkit"),
    # The former names of the two evaluators.
    Rule(
        "evaluator",
        r"AgentFirewall(?: product| adversarial evaluator)?|AGENTFIREWALL",
        "",
        "adversarial evaluator",
    ),
    Rule(
        "evaluator",
        r"RecoSafe(?:'s persona-driven| persona-driven)?"
        r"(?: evaluation framework| evaluator)?|RECOSAFE",
        "",
        "persona-driven evaluator",
    ),
    Rule("evaluator", r"agentfirewall(?=\.rule)", "agentfirewall", "tool_calling"),
    Rule("evaluator", rf"agentfirewall{_SCENARIO_ID}", "agentfirewall", "tool-calling"),
    Rule("evaluator", rf"recosafe{_SCENARIO_ID}", "recosafe", "recommendation"),
)

# Every old spelling, for ``check``.
OLD_NAME: Final = re.compile(
    r"safety[\s_#>*-]*engineer(?!ing)|agent[\s_-]?firewall|reco[\s_-]?safe(?![a-z])"
    r"|(?<![A-Za-z0-9_])(?-i:SE_(?=[A-Z*{]))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Allowed:
    """Old names left alone: files matching ``glob``, lines matching ``line``."""

    glob: str
    reason: str
    line: str = ""


ALLOWED: Final[tuple[Allowed, ...]] = (
    Allowed("CLAUDE.md", "agent instructions, which only the owner changes"),
    Allowed("scripts/brand_renames.py", "the mapping itself"),
    Allowed("scripts/test_brand_renames.py", "tests of the mapping"),
    Allowed("scripts/migrate_saved_data.py", "reads files saved under the old names"),
    Allowed("scripts/test_migrate_saved_data.py", "tests of that migration"),
    Allowed("scripts/fixtures/saved_under_old_name/*", "files saved before the rename"),
    Allowed(
        "packages/evaluators-adversarial/tests/fixtures/pre_rename/run_traces.jsonl",
        "records which package versions wrote the file",
    ),
    Allowed("scripts/test_no_placeholder_domain.py", "looks for the retired domain"),
    Allowed("*", "text that says it names an old name", line=r"(?i)\bold names?\b"),
    Allowed(
        "apps/docs-site/src/content/docs/about/renamed.md",
        "the page that says what was renamed",
    ),
    # Infrastructure that the owner renames separately.
    Allowed(
        "*",
        "the Cloudflare Pages project",
        line=r"(?i)(?:pages|project|wrangler|^name = ).*safety-engineer-docs(?!-mcp)"
        r"|safety-engineer-docs\.pages\.dev",
    ),
    Allowed(
        "*",
        "the Fly.io app",
        line=r"\bapp = \"safety-engineer-docs-mcp\"|flyctl .*safety-engineer-docs-mcp"
        r"|safety-engineer-docs-mcp\.fly\.dev",
    ),
    # Scenario IDs are data: saved results refer to them.
    Allowed(
        "*",
        "scenario IDs of the two example agents",
        line=r"\b(?:agentfirewall|recosafe)\.(?:[A-Z]|control\b)",
    ),
)


def is_allowed(path: str, line: str) -> bool:
    return any(
        fnmatch(path, a.glob) and (not a.line or re.search(a.line, line) is not None)
        for a in ALLOWED
    )


class Rewriter:
    """Applies ``RULES`` to text in one left-to-right pass."""

    def __init__(self, rules: Sequence[Rule] = RULES) -> None:
        self._rules = rules
        self._by_files: dict[tuple[bool, ...], re.Pattern[str]] = {}

    def _pattern(self, path: str) -> re.Pattern[str]:
        applies = tuple(
            not r.files or any(fnmatch(path, g) for g in r.files) for r in self._rules
        )
        if applies not in self._by_files:
            self._by_files[applies] = re.compile(
                "|".join(
                    f"(?P<r{i}>{rule.pattern})"
                    for i, (rule, on) in enumerate(
                        zip(self._rules, applies, strict=True)
                    )
                    if on
                )
            )
        return self._by_files[applies]

    def matches(
        self, text: str, path: str = ""
    ) -> Iterator[tuple[re.Match[str], Rule, str]]:
        """Each match, the rule that made it and the replacement."""
        for match in self._pattern(path).finditer(text):
            assert match.lastgroup is not None
            rule = self._rules[int(match.lastgroup[1:])]
            if rule.old:
                yield match, rule, match.group().replace(rule.old, rule.new)
            else:
                yield match, rule, _in_case(rule.new, match)

    def rewrite(self, text: str, path: str = "") -> str:
        """``text`` with the new names, except on lines that ``ALLOWED`` covers."""
        out: list[str] = []
        end = 0
        for match, _, new in self.matches(text, path):
            if is_allowed(path, _line_at(text, match.start())):
                continue
            out += [text[end : match.start()], new]
            end = match.end()
        return "".join(out) + text[end:]


def _in_case(new: str, match: re.Match[str]) -> str:
    """A common noun, in capitals where the old proper name opened a sentence."""
    if match.group().isupper():
        return new.upper()
    before = match.string[max(0, match.start() - 40) : match.start()]
    opens = re.search(
        r"(?:^|\n|[.:!?]\s|[│|]\s*|\"\"\"|[\"'(](?=$)|— )[\s#*>-]*$", before
    )
    if opens:
        return new[0].upper() + new[1:]
    # "used by AgentFirewall." needs an article; "the AgentFirewall runner" has one.
    follows = match.string[match.end() : match.end() + 20]
    bare = re.search(
        r"\b(?:by|for|from|in|into|lets|matches|of|so|that|to|with)\s+$", before
    )
    alone = re.match(r"'s\b|[.,;:)]|\s*$|\s*\n| (?:and|is|measures|or)\b", follows)
    return f"the {new}" if bare and alone else new


def _line_at(text: str, position: int) -> str:
    end = text.find("\n", position)
    return text[text.rfind("\n", 0, position) + 1 : end if end >= 0 else len(text)]


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    text: str
    group: str


def file_class(path: str) -> str:
    """The heading a file is counted under in ``plan``."""
    name = path.rsplit("/", 1)[-1]
    rules = (
        (name in {"pyproject.toml", "uv.lock", "package.json"}, "build configuration"),
        (path.startswith((".github/", "actions/")), "workflows and the Action"),
        (path.startswith("data/"), "seed data"),
        (path.startswith(("TAXONOMY", "PORTFOLIO")), "taxonomy documents"),
        (path.startswith("docs/"), "specs, plans and maintainer docs"),
        (path.startswith("apps/docs-mcp/"), "docs MCP server"),
        (path.startswith("apps/"), "docs site and landing page"),
        (name.endswith(".ipynb"), "notebooks"),
        (path.startswith("examples/"), "examples"),
        (path.startswith("scripts/"), "scripts"),
        (name == "CHANGELOG.md", "changelogs"),
        ("/tests/" in path, "package tests"),
        ("/src/" in path, "package source"),
        (name.endswith(".md"), "READMEs and other Markdown"),
    )
    return next((label for matches, label in rules if matches), "other")


def tracked_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted({p for p in out.split("\0") if p and (root / p).is_file()})


def read_text(path: Path) -> str | None:
    """The file's text with its line endings, or ``None`` for a binary file."""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None


def find_hits(root: Path, rewriter: Rewriter) -> Iterator[Hit]:
    """Every name, and every path (as line 0), that ``apply`` would change."""
    for path in tracked_files(root):
        if rewriter.rewrite(path, path) != path:
            yield Hit(path, 0, path, "file path")
        text = read_text(root / path)
        for match, rule, _ in rewriter.matches(text or "", path):
            line = _line_at(match.string, match.start())
            if not is_allowed(path, line):
                number = match.string.count("\n", 0, match.start()) + 1
                yield Hit(path, number, line, rule.group)


def find_old_names(root: Path) -> Iterator[Hit]:
    """Every old spelling left outside ``ALLOWED``, whether or not a rule covers it."""
    for path in tracked_files(root):
        if OLD_NAME.search(path) and not is_allowed(path, path):
            yield Hit(path, 0, path, "file path")
        text = read_text(root / path) or ""
        for match in OLD_NAME.finditer(text):
            line = _line_at(text, match.start())
            if not is_allowed(path, line):
                yield Hit(
                    path, text.count("\n", 0, match.start()) + 1, line, "old name"
                )


def move_files(root: Path, rewriter: Rewriter) -> int:
    """Rename files whose path holds an old name; drop directories left empty."""
    moved = 0
    for path in tracked_files(root):
        renamed = rewriter.rewrite(path, path)
        if renamed == path:
            continue
        target = root / renamed
        target.parent.mkdir(parents=True, exist_ok=True)
        (root / path).rename(target)
        moved += 1
        parent = (root / path).parent
        while parent != root and not any(parent.iterdir()):
            parent.rmdir()
            parent = parent.parent
    return moved


def rewrite_files(root: Path, rewriter: Rewriter) -> int:
    changed = 0
    for path in tracked_files(root):
        text = read_text(root / path)
        if text is None:
            continue
        new = rewriter.rewrite(text, path)
        if new != text:
            (root / path).write_bytes(new.encode("utf-8"))
            changed += 1
    return changed


def _print_plan(hits: Sequence[Hit], *, verbose: bool) -> None:
    if verbose:
        for hit in hits:
            print(f"{hit.path}:{hit.line}: [{hit.group}] {hit.text.strip()[:160]}")
    files: dict[str, set[str]] = {}
    names: Counter[str] = Counter()
    paths: Counter[str] = Counter()
    for hit in hits:
        label = file_class(hit.path)
        files.setdefault(label, set()).add(hit.path)
        (names if hit.line else paths)[label] += 1
    for label in sorted(files):
        print(
            f"{label}: {len(files[label])} files, {names[label]} names, "
            f"{paths[label]} files moved"
        )
    print(
        f"total: {len({h.path for h in hits})} files, {names.total()} names, "
        f"{paths.total()} files moved"
    )
    for group, count in sorted(Counter(h.group for h in hits).items()):
        print(f"  {group}: {count}")


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rename the product and packages.")
    parser.add_argument("job", choices=("plan", "apply", "check"))
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument(
        "--verbose", action="store_true", help="With plan: list every name."
    )
    parser.add_argument(
        "--moves-only",
        action="store_true",
        help="With apply: move files and leave their text, so git sees pure renames.",
    )
    args = parser.parse_args(argv)
    rewriter = Rewriter()
    if args.job == "apply":
        if not args.moves_only:
            print(f"rewrote {rewrite_files(args.root, rewriter)} files")
        print(f"moved {move_files(args.root, rewriter)} files")
        return 0
    if args.job == "plan":
        _print_plan(list(find_hits(args.root, rewriter)), verbose=args.verbose)
        return 0
    left = list(find_old_names(args.root))
    for hit in left:
        print(f"{hit.path}:{hit.line}: {hit.text.strip()[:160]}")
    print(f"{len(left)} old names left" if left else "no old names left")
    return 1 if left else 0


if __name__ == "__main__":
    raise SystemExit(main())
