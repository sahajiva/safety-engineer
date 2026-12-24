# SPDX-License-Identifier: Apache-2.0
"""Rewrite traces, reports and scorecards saved under the old product name.

From 0.1.0a6 the trace extension keys start with ``sahajiva.safety_toolkit.``
and a file with the old prefix is refused. This brings old files forward::

    python3 scripts/migrate_saved_data.py results/            # dry run
    python3 scripts/migrate_saved_data.py results/ --write    # rewrite in place

It takes files and folders and changes ``.json``, ``.jsonl`` and ``.ndjson``:

* object keys that start with the old extension prefix;
* values that are a module path under the old import root, such as a class path
  in ``config_used`` or an attribute name in an OpenTelemetry export;
* module paths inside adapter specs and judge names, and ``app_name``.

Everything else keeps its exact bytes. Left alone on purpose:

* what was said and done: message content, tool arguments and results, evidence;
* scenario IDs;
* recorded package versions. ``safety-engineer-core 0.1.0a5`` is what produced
  the run. No ``sahajiva-safety-toolkit-core 0.1.0a5`` was ever released.

Stdlib only, so it runs without the packages installed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import tempfile
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

SUFFIXES: Final = (".json", ".jsonl", ".ndjson")
OLD_PREFIX: Final = "safety_engineer."
NEW_PREFIX: Final = "sahajiva.safety_toolkit."
# Values under these keys are recorded evidence.
EVIDENCE_KEYS: Final = frozenset(
    {
        "args",
        "arguments",
        "content",
        "evidence",
        "input",
        "notes",
        "output",
        "rationale",
        "reasoning",
        "result",
    }
)
# Keys whose value names code, alone or inside a longer string.
CODE_KEYS: Final = frozenset(
    {"adapter", "adapter_spec", "judge", "judge_name", "judges"}
)

_TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|[{}\[\],]')
_MODULE_PATH = re.compile(r"safety_engineer(?:\.[A-Za-z_]\w*)+(?::\w+)?")
_IN_SPEC: Final = (
    (re.compile(r"(?<![\w.])safety_engineer(?=\.)"), "sahajiva.safety_toolkit"),
    (re.compile(r"(?<![\w.])safety_engineer_examples\b"), "safety_toolkit_examples"),
    (re.compile(r"(?<![\w.])agentfirewall(?=\.refund_assistant)"), "tool-calling"),
    (re.compile(r"(?<![\w.])recosafe(?=\.music_recommender)"), "recommendation"),
)
_OLD_NAME = re.compile(r"safety[_-]engineer|Safety Engineer")
_VERSION_RECORD = re.compile(r'"safety-engineer[a-z-]*"\s*:\s*"\d')


class MigrationError(Exception):
    """A document that cannot be rewritten without losing data."""


@dataclass
class Result:
    """The new text of one file and what changed in it."""

    text: str
    changes: Counter[str] = field(default_factory=Counter[str])
    problems: list[str] = field(default_factory=list[str])


@dataclass
class _Frame:
    is_object: bool
    evidence: bool
    key: str = ""
    expects_key: bool = False


def _new_value(value: str, key: str) -> str:
    if _MODULE_PATH.fullmatch(value):
        return NEW_PREFIX + value.removeprefix(OLD_PREFIX)
    if key == "app_name" and value == "safety-engineer":
        return "safety-toolkit"
    if key in CODE_KEYS:
        for pattern, new in _IN_SPEC:
            value = pattern.sub(new, value)
    return value


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out = dict(pairs)
    if len(out) != len(pairs):
        raise MigrationError("an object holds a key under both its old and new name")
    return out


def migrate_document(text: str) -> Result:
    """Rewrite one JSON document, keeping every byte that is not a name."""
    json.loads(text)
    result = Result(text)
    stack: list[_Frame] = []
    out: list[str] = []
    end = 0
    for match in _TOKEN.finditer(text):
        token = match.group()
        top = stack[-1] if stack else None
        if token in "{[":
            evidence = top is not None and (
                top.evidence or (top.is_object and top.key in EVIDENCE_KEYS)
            )
            # A list passes on the key it is the value of.
            key = top.key if top and token == "[" else ""
            stack.append(_Frame(token == "{", evidence, key, token == "{"))
        elif token in "}]":
            stack.pop()
        elif token == ",":
            if top:
                top.expects_key = top.is_object
        else:
            raw = token[1:-1]
            new = raw
            if top and top.expects_key:
                top.key, top.expects_key = raw, False
                if raw.startswith(OLD_PREFIX) and not top.evidence:
                    new = NEW_PREFIX + raw.removeprefix(OLD_PREFIX)
                    result.changes["extension keys"] += 1
            elif top and not top.evidence and top.key not in EVIDENCE_KEYS:
                new = _new_value(raw, top.key)
                result.changes["values"] += new != raw
            if new != raw:
                out += [text[end : match.start()], f'"{new}"']
                end = match.end()
    result.text = "".join(out) + text[end:]
    if out:
        json.loads(result.text, object_pairs_hook=_unique_keys)
    return result


def migrate_text(text: str, *, by_line: bool) -> Result:
    """Rewrite a whole file. A part that is not JSON is kept and reported."""
    total = Result("")
    parts: list[str] = []
    for number, part in enumerate(text.split("\n") if by_line else [text], start=1):
        new = part
        if part.strip():
            where = f"line {number}: " if by_line else ""
            try:
                one = migrate_document(part)
                new = one.text
                total.changes += one.changes
            except json.JSONDecodeError as error:
                total.problems.append(f"{where}not JSON, kept as it is ({error.msg})")
            except MigrationError as error:
                total.problems.append(f"{where}kept as it is: {error}")
        parts.append(new)
    total.text = "\n".join(parts)
    return total


def _files(paths: Sequence[Path]) -> Iterator[Path]:
    for path in paths:
        if path.is_dir():
            yield from sorted(
                p for p in path.rglob("*") if p.is_file() and not p.is_symlink()
            )
        else:
            yield path


def _replace(path: Path, data: bytes) -> None:
    """Swap the file in one step, so an interrupted run leaves no half file."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    temporary = Path(name)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
        temporary.chmod(path.stat().st_mode & 0o7777)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Rewrite data saved under the old product name."
    )
    parser.add_argument("paths", nargs="+", type=Path, metavar="PATH")
    parser.add_argument(
        "--write", action="store_true", help="Rewrite the files. Default: a dry run."
    )
    args = parser.parse_args(argv)
    missing = [str(p) for p in args.paths if not p.exists()]
    if missing:
        parser.error(f"no such file or folder: {', '.join(missing)}")

    totals: Counter[str] = Counter()
    problems = 0
    for path in _files(args.paths):
        try:
            text = path.read_bytes().decode("utf-8")
        except UnicodeDecodeError:
            continue
        if path.suffix not in SUFFIXES:
            if _OLD_NAME.search(text):
                print(f"{path}: not JSON, mentions the old name, not changed")
            continue
        result = migrate_text(text, by_line=path.suffix != ".json")
        for problem in result.problems:
            print(f"{path}: {problem}")
        problems += len(result.problems)
        totals["version records kept"] += len(_VERSION_RECORD.findall(text))
        if result.text != text:
            totals["files"] += 1
            totals += result.changes
            counts = ", ".join(f"{n} {what}" for what, n in result.changes.items() if n)
            print(f"{path}: {counts}")
            if args.write:
                _replace(path, result.text.encode("utf-8"))
    verb = "rewrote" if args.write else "would rewrite"
    print(
        f"{verb} {totals['files']} files: {totals['extension keys']} extension keys, "
        f"{totals['values']} values; kept {totals['version records kept']} "
        f"package version records"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
