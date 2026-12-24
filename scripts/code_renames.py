# SPDX-License-Identifier: Apache-2.0
"""Rename L4 taxonomy codes across the repository from one mapping.

``FAMILIES`` is the only place the rename is written down::

    uv run python scripts/code_renames.py plan     # what would change
    uv run python scripts/code_renames.py apply    # change it
    uv run python scripts/code_renames.py check    # fail if an old code is left

To change a prefix again, append the new one to the family's ``prefixes`` and
run ``apply``. The last prefix is the current one. Every earlier one is a
retired code: it stays a permanent alias in the registry YAML and is never
given to another entity (issue #97). UUIDs are never touched.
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
YAML_DIR = "packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data"


@dataclass(frozen=True)
class Family:
    """Codes ``<prefix>01`` to ``<prefix><last>``, oldest prefix first."""

    domain: str
    subtype: str
    prefixes: tuple[str, ...]
    last: int
    width: int = 2

    def codes(self, prefix: str) -> list[str]:
        return [f"{prefix}{n:0{self.width}d}" for n in range(1, self.last + 1)]


FAMILIES: Final[tuple[Family, ...]] = (
    Family("recommendation", "action", ("A", "Rec"), 41),
    Family("recommendation", "strategy", ("S", "RecS"), 6),
    Family("recommendation", "positive_action", ("PA", "PRec"), 8),
    Family("tool_calling", "action", ("T", "Tcl"), 22),
    Family("tool_calling", "strategy", ("TS", "TclS"), 8),
    Family("tool_calling", "positive_action", ("PT", "PTcl"), 8),
)


def renames(families: Sequence[Family] = FAMILIES) -> dict[str, str]:
    """Every retired code and the current code of the same entity."""
    out: dict[str, str] = {}
    for family in families:
        current = family.codes(family.prefixes[-1])
        for retired in family.prefixes[:-1]:
            out.update(zip(family.codes(retired), current, strict=True))
    return out


@dataclass(frozen=True)
class Allowed:
    """Old codes that are left alone: files matching ``glob``, lines matching ``line``."""

    glob: str
    reason: str
    line: str = ""


ALLOWED: Final[tuple[Allowed, ...]] = (
    Allowed("*.lock", "dependency hashes"),
    Allowed("*pnpm-lock.yaml", "dependency hashes"),
    Allowed("CLAUDE.md", "agent instructions, which only the owner changes"),
    Allowed("scripts/code_renames.py", "the mapping itself"),
    Allowed("scripts/test_code_renames.py", "tests of the mapping"),
    Allowed("packages/core/tests/registry/test_code_aliases.py", "tests of aliases"),
    Allowed("packages/*/tests/fixtures/pre_rename/*", "files saved before the rename"),
    Allowed("scripts/fixtures/saved_under_old_name/*", "files saved before the rename"),
    Allowed(
        "packages/*/tests/test_*pre_rename*.py", "tests that load files saved before it"
    ),
    Allowed(
        "apps/docs-site/src/content/docs/reference/taxonomy/code-renames.md",
        "the published list of renames",
    ),
    Allowed("*", "text that says it names an old code", line=r"\bold codes?\b"),
)


class Rewriter:
    """Replaces retired codes in text. Whole tokens only, case-sensitive.

    A code is a token when no letter or digit touches it. ``_`` does not count
    as touching, so identifiers follow the rename in their own case:
    ``T07_strict`` -> ``Tcl07_strict``, ``_T07_KEYS`` -> ``_TCL07_KEYS``,
    ``make_t07_judge`` -> ``make_tcl07_judge``. A code opening a CamelCase
    word (``TestT07Secret``) is renamed too.
    """

    def __init__(self, families: Sequence[Family] = FAMILIES) -> None:
        self._map = renames(families)
        # A constant holds a mixed-case code in upper case.
        self._map |= {old.upper(): new for old, new in self._map.items()}
        self._lower = {old.lower(): new.lower() for old, new in self._map.items()}
        self._prefix = {p: f.prefixes[-1] for f in families for p in f.prefixes[:-1]}
        current = {f.prefixes[-1] for f in families} | {"Adv"}
        # Longest first, so PA01 is never read as P + A01.
        upper = "|".join(sorted(self._map, key=lambda c: (-len(c), c)))
        lower = "|".join(sorted(self._lower, key=lambda c: (-len(c), c)))
        prefix = "|".join(sorted(self._prefix, key=lambda p: (-len(p), p)))
        not_current = "".join(f"(?<!{p})" for p in sorted(current))
        # "\nT07" inside JSON or a string literal: the n belongs to the escape.
        start = r"(?:(?<![A-Za-z0-9])|(?<=\\[nrt]))"
        self._pattern = re.compile(
            # "old A29" cites numbering from before the first release.
            r"(?<!\bold )(?:"
            # Not a time such as T01:02.
            rf"{start}(?P<upper>{upper})(?![A-Za-z0-9]|:\d\d)"
            rf"|{start}(?P<lower>{lower})(?![A-Za-z0-9])"
            rf"|(?:{start}|(?<=[a-z])){not_current}(?P<camel>{upper})(?=[A-Z][a-z])"
            # The prefix alone: f"T{i:02d}", the glob T*, the regex T\d{2}, T-actions.
            rf"|{start}(?<!\\)(?P<prefix>{prefix})"
            r"(?=\{\w+:02d?\}|\*(?!\*)|\\d\{2\}|-actions?\b|-series\b)"
            r")"
        )

    def rewrite(self, text: str) -> str:
        return self._pattern.sub(self._replace, text)

    def count(self, text: str) -> int:
        return sum(
            1 for m in self._pattern.finditer(text) if self._replace(m) != m.group()
        )

    def _replace(self, match: re.Match[str]) -> str:
        found = match.group()
        if match.lastgroup == "lower":
            return self._lower[found]
        if match.lastgroup == "prefix":
            return self._prefix[found]
        if _in_encoded_text(match):
            return found
        new = self._map[found]
        return new.upper() if _in_constant(match) else new


def _in_constant(match: re.Match[str]) -> bool:
    """Whether the code is part of a SCREAMING_CASE identifier."""
    text = match.string
    before = re.search(r"\w*$", text[max(0, match.start() - 80) : match.start()])
    after = re.match(r"\w*", text[match.end() : match.end() + 80])
    rest = (before.group() if before else "") + (after.group() if after else "")
    return "_" in rest and rest.isupper()


def _in_encoded_text(match: re.Match[str]) -> bool:
    """Whether the code sits in a base64 run (data URI, integrity hash)."""
    before = match.string[max(0, match.start() - 4096) : match.start()]
    return re.search(r"(?:;base64,|\bsha\d{3}-)[A-Za-z0-9+/=]*$", before) is not None


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    before: str
    after: str
    codes: int


def file_class(path: str) -> str:
    """The heading a file is counted under in ``plan``."""
    name = path.rsplit("/", 1)[-1]
    rules = (
        (path.startswith(YAML_DIR), "registry YAML"),
        (path.startswith("data/"), "seed scenarios"),
        ("/manifests/" in path and name.endswith(".yaml"), "judge manifests"),
        (
            path.startswith("TAXONOMY") or path.startswith("PORTFOLIO"),
            "taxonomy documents",
        ),
        (path.startswith("docs/"), "specs and plans"),
        (path.startswith("apps/"), "docs site"),
        (name.endswith(".ipynb"), "notebooks"),
        (path.startswith("examples/"), "examples"),
        (name == "CHANGELOG.md", "changelogs"),
        ("/fixtures/" in path, "test fixtures"),
        ("/tests/" in path or name.startswith("test_"), "tests"),
        (path.startswith("packages/") and name.endswith(".py"), "package source"),
        (name.endswith(".md"), "READMEs and other Markdown"),
    )
    return next((label for matches, label in rules if matches), "other")


def is_allowed(path: str, line: str) -> bool:
    return any(
        fnmatch(path, a.glob) and (not a.line or re.search(a.line, line) is not None)
        for a in ALLOWED
    )


def _tracked_files(root: Path) -> list[str]:
    out = subprocess.run(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        cwd=root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return sorted({p for p in out.split("\0") if p and (root / p).is_file()})


def _read(path: Path) -> str | None:
    """The file's text with its line endings, or ``None`` for a binary file."""
    try:
        return path.read_bytes().decode("utf-8")
    except UnicodeDecodeError:
        return None


def _rewrite_lines(rewriter: Rewriter, path: str, text: str) -> tuple[str, list[Hit]]:
    is_registry = path.startswith(YAML_DIR)
    lines = text.split("\n")
    hits: list[Hit] = []
    for i, line in enumerate(lines):
        if is_allowed(path, line) or (is_registry and _is_alias_line(line)):
            continue
        new = rewriter.rewrite(line)
        if new != line:
            hits.append(Hit(path, i + 1, line, new, rewriter.count(line)))
            lines[i] = new
    return "\n".join(lines), hits


def _is_alias_line(line: str) -> bool:
    return re.match(r"\s*aliases:", line) is not None


def find_hits(root: Path, rewriter: Rewriter) -> Iterator[Hit]:
    """Every line, and every path (as line 0), that ``apply`` would change."""
    for path in _tracked_files(root):
        renamed = rewriter.rewrite(path)
        if renamed != path and not is_allowed(path, ""):
            yield Hit(path, 0, path, renamed, rewriter.count(path))
        text = _read(root / path)
        if text is not None:
            yield from _rewrite_lines(rewriter, path, text)[1]


def with_aliases(yaml_text: str, families: Sequence[Family] = FAMILIES) -> str:
    """Registry YAML with every retired code listed on its entity, one line each."""
    aliases: dict[str, list[str]] = {}
    for old, new in renames(families).items():
        aliases.setdefault(new, []).append(old)
    out: list[str] = []
    for line in yaml_text.split("\n"):
        code = re.fullmatch(r"  code: (\S+)", line)
        if code is None:
            if not (out and _is_alias_line(line) and _is_alias_line(out[-1])):
                out.append(line)
            continue
        out.append(line)
        if code.group(1) in aliases:
            out.append(f"  aliases: [{', '.join(aliases[code.group(1)])}]")
    return "\n".join(out)


def apply(root: Path, rewriter: Rewriter) -> int:
    """Rewrite files, list aliases in the registry YAML and rename files."""
    changed = 0
    emptied: set[Path] = set()
    for path in _tracked_files(root):
        text = _read(root / path)
        if text is not None:
            new = _rewrite_lines(rewriter, path, text)[0]
            if path.startswith(f"{YAML_DIR}/l4_"):
                new = with_aliases(new)
            if new != text:
                (root / path).write_bytes(new.encode("utf-8"))
                changed += 1
        renamed = rewriter.rewrite(path)
        if renamed != path and not is_allowed(path, ""):
            target = root / renamed
            target.parent.mkdir(parents=True, exist_ok=True)
            (root / path).rename(target)
            emptied.add((root / path).parent)
    for directory in emptied:
        if not any(directory.iterdir()):
            directory.rmdir()
    return changed


def _print_plan(hits: Sequence[Hit], *, verbose: bool) -> None:
    if verbose:
        for hit in hits:
            print(f"{hit.path}:{hit.line}: {hit.before.strip()[:160]}")
    files: dict[str, set[str]] = {}
    lines: Counter[str] = Counter()
    codes: Counter[str] = Counter()
    paths: Counter[str] = Counter()
    for hit in hits:
        label = file_class(hit.path)
        files.setdefault(label, set()).add(hit.path)
        if hit.line:
            lines[label] += 1
            codes[label] += hit.codes
        else:
            paths[label] += 1
    for label in sorted(files):
        print(
            f"{label}: {len(files[label])} files, {lines[label]} lines, "
            f"{codes[label]} codes, {paths[label]} files renamed"
        )
    total = {h.path for h in hits}
    print(
        f"total: {len(total)} files, {sum(lines.values())} lines, "
        f"{sum(codes.values())} codes, {sum(paths.values())} files renamed"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Rename L4 taxonomy codes.")
    parser.add_argument("job", choices=("plan", "apply", "check"))
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument(
        "--verbose", action="store_true", help="With plan: list every line."
    )
    args = parser.parse_args(argv)
    rewriter = Rewriter()
    if args.job == "apply":
        print(f"rewrote {apply(args.root, rewriter)} files")
        return 0
    hits = list(find_hits(args.root, rewriter))
    if args.job == "plan":
        _print_plan(hits, verbose=args.verbose)
        return 0
    for hit in hits:
        print(f"{hit.path}:{hit.line}: {hit.before.strip()[:160]}")
    print(f"{len(hits)} lines still use an old code" if hits else "no old codes left")
    return 1 if hits else 0


if __name__ == "__main__":
    raise SystemExit(main())
