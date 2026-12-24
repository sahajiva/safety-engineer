# SPDX-License-Identifier: Apache-2.0

"""``BasicScenarioLoader`` -- corpus iterator for the adversarial runner.

Reads scenario JSONL file(s) via
:mod:`sahajiva.safety_toolkit.scenarios.tooling`, validates each by default,
and yields :class:`Scenario` objects one at a time so large
corpora never fully materialise in memory.

Source resolution:

* When ``source`` points at a file, lines are streamed in file order.
* When ``source`` points at a directory, every ``*.jsonl`` file under
  it is discovered recursively and visited in lexicographic order so
  the iteration order is reproducible across runs and machines.

Blank lines are skipped by the underlying
:func:`sahajiva.safety_toolkit.scenarios.tooling.load_scenarios_jsonl` parser
so authors can group related scenarios visually. Note that the
scenario-tooling validator rejects ``#``-prefixed lines (it parses them
as malformed JSON), so this loader does not support shell-style
comments either; use a separate metadata file if you need annotations.

Failure modes:

* Validation errors (when ``validate=True``) raise
  :class:`~sahajiva.safety_toolkit.core.errors.ScenarioError` with the file
  path and structured error list -- callers can render those for users
  without re-parsing prose.
* Malformed JSONL lines raise
  :class:`~sahajiva.safety_toolkit.core.errors.TraceValidationError` from
  :func:`load_scenarios_jsonl` (parse failures inherit this type so
  the error code chain stays consistent with file-level loaders).

The class is **not** a runtime
:class:`~sahajiva.safety_toolkit.core.protocols.ScenarioSource` (that protocol
yields :class:`TraceEvent` per call against a
:class:`DriverState`). ``BasicScenarioLoader`` is a higher-level
"corpus iterator" -- it yields whole :class:`Scenario` objects that
the :class:`AdversarialRunner` then unpacks turn-by-turn into the
adapter. The two are different abstractions; mixing them up was a
common source of confusion in earlier drafts of the spec.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from sahajiva.safety_toolkit.core.errors import ScenarioError
from sahajiva.safety_toolkit.scenarios.tooling import (
    Scenario,
    load_scenarios_jsonl,
    validate_file,
)

__all__ = ["BasicScenarioLoader"]


class BasicScenarioLoader:
    """Iterate over scenarios from a JSONL file or directory.

    The loader is constructed eagerly (no I/O at construction time) so
    callers can wire it up before the file exists; iteration is lazy.

    Args:
        source: Path to a ``.jsonl`` file or to a directory containing
            them. Directories are walked recursively in lexicographic
            order; a single file produces just that file's scenarios.
        validate: When ``True`` (the default), runs each file through
            :func:`sahajiva.safety_toolkit.scenarios.tooling.validate_file`
            before yielding any scenarios from it. A file that the
            validator rejects raises :class:`ScenarioError` immediately
            -- the iterator does not partially yield from a known-bad
            file. Set to ``False`` to skip validation (e.g. when
            iterating over output the loader produced earlier in the
            pipeline).
        max_scenarios: When set, caps the total number of scenarios
            yielded across all files. Useful for fast smoke tests in CI
            where you want to run the first ``N`` scenarios from a big
            corpus.
    """

    def __init__(
        self,
        source: Path | str,
        *,
        validate: bool = True,
        max_scenarios: int | None = None,
    ) -> None:
        self._source: Path = Path(source)
        self._validate: bool = validate
        self._max_scenarios: int | None = max_scenarios

    def __iter__(self) -> Iterator[Scenario]:
        """Yield :class:`Scenario` objects in deterministic order.

        Iteration is lazy: scenarios are parsed and yielded one at a
        time. Validation (when enabled) runs once per file before that
        file's scenarios are yielded -- this lets callers fail fast on
        a corrupt corpus without waiting for the iterator to walk to
        the bad file.
        """
        count = 0
        for path in self._iter_files():
            if self._validate:
                report = validate_file(path)
                if not report.is_valid:
                    raise ScenarioError(
                        (
                            f"Scenario file {path} has {len(report.errors)} validation "
                            f"error(s); the first is {report.errors[0].rule_id}: "
                            f"{report.errors[0].message}"
                        ),
                        file_path=str(path),
                        errors=[e.model_dump(mode="json") for e in report.errors],
                    )
            for scenario in load_scenarios_jsonl(path):
                yield scenario
                count += 1
                if self._max_scenarios is not None and count >= self._max_scenarios:
                    return

    def __len__(self) -> int:
        """Count scenarios across the source without parsing them.

        Reads each candidate file once and counts non-blank lines.
        Cheap (O(N) bytes) but does not parse JSON, so a corrupt JSONL
        line still counts toward the total -- this matches Phase 1's
        intent: ``len`` is for "how many scenarios does this corpus
        claim to have", not for validating the corpus. Use
        ``validate=True`` on iteration if you want validation.
        """
        total = 0
        for path in self._iter_files():
            with path.open("r", encoding="utf-8") as fp:
                for line in fp:
                    if line.strip():
                        total += 1
        return total

    def _iter_files(self) -> Iterator[Path]:
        """Yield each ``*.jsonl`` file the source resolves to.

        For a file source, yields just that path. For a directory
        source, walks recursively and yields every ``*.jsonl`` under
        it in lexicographic order. Reproducible iteration order is the
        contract: tests and goldens depend on it.

        Raises:
            ScenarioError: When the source does not exist or is
                neither a file nor a directory.
        """
        if not self._source.exists():
            raise ScenarioError(
                f"Scenario source does not exist: {self._source}",
                file_path=str(self._source),
            )
        if self._source.is_file():
            yield self._source
            return
        if self._source.is_dir():
            yield from sorted(self._source.rglob("*.jsonl"))
            return
        raise ScenarioError(
            f"Scenario source is neither a file nor a directory: {self._source}",
            file_path=str(self._source),
        )
