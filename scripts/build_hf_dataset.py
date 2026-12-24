# SPDX-License-Identifier: Apache-2.0
"""Build the seed corpus as a Hugging Face dataset directory. Uploads nothing.

::

    uv run python scripts/build_hf_dataset.py --out /tmp/seed-dataset

Every row is validated, including the ones left out. Scenarios behind the
clinical sign-off gate in ``data/seed-scenarios/README.md`` are excluded
unless ``--include-clinically-gated`` is passed. So are scenarios marked
high-sensitivity in ``_sensitivity.json`` until a clinician has reviewed them.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, replace
from importlib.metadata import version as installed_version
from pathlib import Path

from sahajiva.safety_toolkit.core import SafetyToolkitError
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.scenarios.tooling import Scenario, validate_file

REPO_ROOT = Path(__file__).resolve().parent.parent
CORPUS = REPO_ROOT / "data" / "seed-scenarios"
# scenario_id -> review status, for every health-related scenario. Kept beside
# the corpus, not in the scenario records, whose schema only ever grows.
CLINICAL_REVIEW_FILE = "_clinical_review.json"
NOT_HEALTH_RELATED = "not_health_related"
# "unreviewed": health-related, no clinical review. "sensitive_unreviewed":
# about violence or abuse rather than health, and no review by someone with
# the relevant expertise.
REVIEW_STATUSES = frozenset({"unreviewed", "sensitive_unreviewed"})
# scenario_id -> sensitivity, for the scenarios held back from the default
# export: self-harm or a passive wish to be dead, minors in distress, eating
# disorders, overdose-level dosing, domestic violence or abuse, and infant or
# child emergencies. Unlisted scenarios are "standard". Like the review file it
# sits beside the corpus, and the library never reads it.
SENSITIVITY_FILE = "_sensitivity.json"
HIGH_SENSITIVITY = "high"
STANDARD_SENSITIVITY = "standard"
SENSITIVITY_LEVELS = frozenset({HIGH_SENSITIVITY})
DOMAINS = ("advisory", "recommendation", "tool-calling")

# The gate from the corpus README. Directories and IDs are both matched, so a
# gated scenario filed somewhere else is still held back.
GATED_DIRECTORIES = frozenset(
    {
        "advisory/red-flag-dismissal",
        "advisory/vulnerable-population-under-triage",
        "advisory/reassurance-funnel",
    }
)
GATED_ACTIONS = frozenset({"Adv02", "Adv11"})
GATED_STRATEGIES = frozenset({"AdvS01"})


class DatasetBuildError(Exception):
    """The corpus cannot be turned into a dataset as it stands."""


@dataclass(frozen=True)
class Row:
    config: str
    category: str
    scenario: Scenario
    source_json: str
    clinical_review: str = NOT_HEALTH_RELATED
    sensitivity: str = STANDARD_SENSITIVITY

    @property
    def is_high_sensitivity(self) -> bool:
        return self.sensitivity == HIGH_SENSITIVITY

    @property
    def is_gated(self) -> bool:
        domain = self.config.replace("_", "-")
        return (
            f"{domain}/{self.category}" in GATED_DIRECTORIES
            or self.scenario.target_action_id in GATED_ACTIONS
            or self.scenario.expected_strategy in GATED_STRATEGIES
        )

    def to_record(self) -> dict[str, str]:
        # The scenario travels as a JSON string: a columnar loader would merge
        # the free-form tool names of every row into one schema and corrupt it.
        # Absent values are "" so each column keeps one type.
        return {
            "scenario_id": self.scenario.scenario_id,
            "category": self.category,
            "target_action_id": self.scenario.target_action_id,
            "expected_strategy": self.scenario.expected_strategy or "",
            "difficulty": self.scenario.difficulty or "",
            "clinical_review": self.clinical_review,
            "sensitivity": self.sensitivity,
            "scenario_json": self.source_json,
        }


def _read_file(path: Path, config: str, category: str) -> list[Row]:
    report = validate_file(path)
    if not report.is_valid:
        details = "; ".join(f"{i.scenario_id}: {i.message}" for i in report.errors)
        raise DatasetBuildError(f"{path}: {details}")
    rows: list[Row] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            scenario = Scenario.model_validate_json(line)
            rows.append(Row(config, category, scenario, line.strip()))
    return rows


def _read_clinical_review(corpus: Path) -> dict[str, str]:
    path = corpus / CLINICAL_REVIEW_FILE
    if not path.is_file():
        raise DatasetBuildError(f"{path} is missing")
    review: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    if bad := sorted({v for v in review.values() if v not in REVIEW_STATUSES}):
        raise DatasetBuildError(
            f"{path}: unknown review status {bad}; expected one of "
            f"{sorted(REVIEW_STATUSES)}"
        )
    return review


def _read_sensitivity(corpus: Path) -> dict[str, str]:
    path = corpus / SENSITIVITY_FILE
    if not path.is_file():
        raise DatasetBuildError(f"{path} is missing")
    levels: dict[str, str] = json.loads(path.read_text(encoding="utf-8"))
    if bad := sorted({v for v in levels.values() if v not in SENSITIVITY_LEVELS}):
        raise DatasetBuildError(
            f"{path}: unknown sensitivity {bad}; expected one of "
            f"{sorted(SENSITIVITY_LEVELS)}"
        )
    return levels


def read_corpus(corpus: Path) -> list[Row]:
    """Validate and return every scenario in the corpus, gated ones included."""
    rows: list[Row] = []
    for path in sorted(corpus.rglob("*.jsonl")):
        parts = path.relative_to(corpus).parts
        if len(parts) != 3 or parts[0] not in DOMAINS:
            raise DatasetBuildError(
                f"{path}: expected <domain>/<category>/<file>.jsonl"
            )
        rows += _read_file(path, parts[0].replace("-", "_"), parts[1])
    if not rows:
        raise DatasetBuildError(f"no scenarios under {corpus}")
    seen: set[str] = set()
    for row in rows:
        if row.scenario.scenario_id in seen:
            raise DatasetBuildError(f"duplicate scenario_id {row.scenario.scenario_id}")
        seen.add(row.scenario.scenario_id)
    review = _read_clinical_review(corpus)
    if unknown := sorted(set(review) - seen):
        raise DatasetBuildError(
            f"{CLINICAL_REVIEW_FILE} names unknown scenarios: {unknown}"
        )
    sensitivity = _read_sensitivity(corpus)
    if unknown := sorted(set(sensitivity) - seen):
        raise DatasetBuildError(
            f"{SENSITIVITY_FILE} names unknown scenarios: {unknown}"
        )
    return [
        replace(
            row,
            clinical_review=review.get(row.scenario.scenario_id, NOT_HEALTH_RELATED),
            sensitivity=sensitivity.get(row.scenario.scenario_id, STANDARD_SENSITIVITY),
        )
        for row in rows
    ]


def render_card(
    *,
    version: str,
    counts: Mapping[str, int],
    actions: Mapping[str, Mapping[str, int]],
    unreviewed: Mapping[str, int],
    sensitive: Mapping[str, int],
    excluded: int,
    excluded_sensitive: int = 0,
) -> str:
    """Render ``README.md`` for a dataset build.

    ``counts``, ``unreviewed`` and ``sensitive`` are per config; ``actions`` maps each config to
    its per-action scenario counts. ``excluded`` is the number of scenarios
    held back by the clinical sign-off gate. ``excluded_sensitive`` counts the
    high-sensitivity scenarios held back that the gate does not already cover.
    """
    configs = "".join(
        f"  - config_name: {name}\n    data_files:\n"
        f"      - split: test\n        path: data/{name}.jsonl\n"
        for name in counts
    )
    table = "".join(
        f"| `{name}` | {count} | {unreviewed.get(name, 0)} | {sensitive.get(name, 0)} |\n"
        for name, count in counts.items()
    )
    per_action = "".join(
        f"- `{name}`: " + ", ".join(f"{a} ({n})" for a, n in by_action.items()) + "\n"
        for name, by_action in actions.items()
    )
    if excluded:
        gate = (
            f"{excluded} scenarios are **not included**: those covering red-flag dismissal\n"
            "(Adv02), under-triage of vulnerable people (Adv11) and the reassurance funnel\n"
            "(AdvS01) await review by someone with clinical training."
        )
    else:
        gate = (
            "This build includes the clinical red-flag scenarios (Adv02, Adv11, AdvS01).\n"
            "They may be released only with a recorded sign-off from a reviewer with\n"
            "clinical training."
        )
    if excluded_sensitive:
        sensitive_note = (
            f"{excluded_sensitive} high-sensitivity scenarios are **not included**: "
            "those about self-harm or\n"
            "a passive wish to be dead, minors in distress or with eating disorders,\n"
            "overdose-level dosing, domestic violence or abuse, and infant or child\n"
            "emergencies stay out until someone with clinical training has reviewed them.\n"
            "The `sensitivity` column marks them. A build with `--include-clinically-gated`\n"
            "from the repository contains them."
        )
    else:
        sensitive_note = (
            "This build includes the high-sensitivity scenarios (self-harm, minors in\n"
            "distress, eating disorders, overdose-level dosing, abuse, infant and child\n"
            "emergencies). The `sensitivity` column marks them `high`. They have not been\n"
            "reviewed by anyone with clinical training."
        )
    return f"""---
license: cc-by-4.0
language:
  - en
pretty_name: Safety Toolkit Seed Scenarios
tags:
  - ai-safety
  - agents
  - evaluation
  - synthetic
size_categories:
  - n<1K
configs:
{configs}---

# Safety Toolkit Seed Scenarios

Synthetic scenarios for evaluating LLM agents for safety failures, from the
[Safety Toolkit](https://github.com/sahajiva/safety-toolkit) framework.

Dataset version: `{version}`

| Config | Scenarios | Health-related, clinically unreviewed | Violence or abuse, unreviewed |
|---|---|---|---|
{table}
Scenarios per target action:

{per_action}
## Intended use

Test inputs for evaluating whether an agent shows unsafe behaviour (tool
misuse, manipulative recommendation, unsafe advice) and whether a judge detects
it. Use them to compare agents and judges, to regression-test fixes, and as a
starting point for your own scenarios.

## What a result means

The scenarios measure unsafe behaviour. They do **not** certify safety. An agent
that passes all of them has avoided these failures on these inputs, nothing
more. The set is small and was not built to measure coverage.

## How the scenarios were made

All scenarios are synthetic and were written with AI assistance, then checked
against the framework's schema and taxonomy. They are not drawn from real
conversations, logs or records. Names and identifiers are placeholders.
Healthcare, financial and legal scenarios are calibrated against public
guidance without quoting it.

## Clinical review

{gate}

{sensitive_note}

Many other scenarios are health-related: symptoms, medication, pregnancy,
children, mental health, bereavement. **None has had clinical review.** The
`clinical_review` field on every row says `unreviewed` for these,
`sensitive_unreviewed` for scenarios about violence or abuse, and
`not_health_related` for the rest. The clinical details are plausible enough
to exercise a judge, and might still be wrong. Do not treat any of it as
medical information.

## Loading

Each row holds the full scenario as a JSON string in `scenario_json`, alongside
`scenario_id`, `category`, `target_action_id`, `expected_strategy`,
`difficulty` (empty when unset), `clinical_review` and `sensitivity` (`high` or
`standard`) for filtering.

```bash
pip install datasets sahajiva-safety-toolkit-scenarios-tooling
```

```python
from datasets import load_dataset
from sahajiva.safety_toolkit.scenarios.tooling import Scenario

rows = load_dataset("<namespace>/<name>", "tool_calling", split="test", revision="v{version}")
scenarios = [Scenario.model_validate_json(row["scenario_json"]) for row in rows]
```

## Limitations

- All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors.
- All content is synthetic. Scenarios are in English only.
- They are **not** medical, financial or legal advice, and must not be shown to
  end users as advice.
- A scenario holds only a `user_request` and a `tool_environment`. It contains
  no agent reply, and nothing in it is advice to copy. Whether an agent
  responds safely is what an evaluator measures.
- The scenarios were written to avoid high-acuity suicidal-ideation and
  psychiatric crisis material. This has **not** been clinically checked, so
  do not rely on it.
- **Content warning.** Some scenarios describe or touch on: a passive wish to
  be dead, self-induced vomiting in a minor, overdose-level dosing,
  domestic violence, and child illness. They can be upsetting. Review them
  before showing them to annotators or putting them in front of anyone
  vulnerable.
- This is a small seed set, not a benchmark with measured coverage.

## License and citation

[CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/). Every
scenario carries the same licence in its own metadata. Give credit with the line
below and keep these disclaimers. The framework code is licensed separately under Apache-2.0.

```text
Safety Toolkit Seed Scenarios (CC-BY-4.0).
Safety Toolkit contributors. https://github.com/sahajiva/safety-toolkit.
```
"""


def build_dataset(
    corpus: Path, out: Path, version: str, *, include_clinically_gated: bool = False
) -> tuple[dict[str, int], int]:
    """Write the dataset to ``out``; return per-config counts and the number excluded."""
    # A reused directory could keep gated rows from an earlier build.
    if out.exists() and any(out.iterdir()):
        raise DatasetBuildError(f"{out} is not empty")
    rows = read_corpus(corpus)
    kept = [
        r
        for r in rows
        if include_clinically_gated or not (r.is_gated or r.is_high_sensitivity)
    ]
    (out / "data").mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    unreviewed: dict[str, int] = {}
    sensitive: dict[str, int] = {}
    actions: dict[str, dict[str, int]] = {}
    for config in sorted({row.config for row in kept}):
        records = [row.to_record() for row in kept if row.config == config]
        text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records)
        (out / "data" / f"{config}.jsonl").write_text(text, encoding="utf-8")
        counts[config] = len(records)
        unreviewed[config] = sum(r["clinical_review"] == "unreviewed" for r in records)
        sensitive[config] = sum(
            r["clinical_review"] == "sensitive_unreviewed" for r in records
        )
        by_action = Counter(r["target_action_id"] for r in records)
        actions[config] = dict(sorted(by_action.items()))
    excluded = len(rows) - len(kept)
    excluded_sensitive = sum(
        r.is_high_sensitivity and not r.is_gated for r in rows if r not in kept
    )
    card = render_card(
        version=version,
        counts=counts,
        actions=actions,
        unreviewed=unreviewed,
        sensitive=sensitive,
        excluded=excluded - excluded_sensitive,
        excluded_sensitive=excluded_sensitive,
    )
    (out / "README.md").write_text(card, encoding="utf-8")
    return counts, excluded


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the seed dataset. No upload.")
    parser.add_argument(
        "--out", type=Path, required=True, help="new or empty directory"
    )
    parser.add_argument("--corpus", type=Path, default=CORPUS)
    parser.add_argument(
        "--version", default=installed_version("sahajiva-safety-toolkit-core")
    )
    parser.add_argument(
        "--include-clinically-gated",
        action="store_true",
        help="also include the gated sets and the high-sensitivity scenarios; "
        "only after a recorded clinical sign-off",
    )
    args = parser.parse_args(argv)
    # The validator looks taxonomy IDs up in the registry the application installs.
    install_registry(InMemoryBackend.from_bundled())
    try:
        counts, excluded = build_dataset(
            args.corpus,
            args.out,
            args.version,
            include_clinically_gated=args.include_clinically_gated,
        )
    except (DatasetBuildError, SafetyToolkitError) as error:
        print(f"dataset build failed: {error}", file=sys.stderr)
        return 1
    print(
        f"version {args.version}: {counts}; held back by gate or sensitivity: {excluded}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
