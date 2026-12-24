# sahajiva-safety-toolkit-core

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-toolkit/blob/main/LICENSE)

> The contract package for the [Safety Toolkit](https://github.com/sahajiva/safety-toolkit)
> framework. Trace schema, taxonomy registry, pluggability Protocols, scorecard
> primitives, configuration base, and error hierarchy -- the typed primitives
> every other `sahajiva-safety-toolkit-*` package consumes.

## Taxonomy registry

The taxonomy (L1 primitives, L2 states, L3 mechanisms, L4 actions /
strategies / positive actions) is no longer a hardcoded `Literal` union in a
Python module. It's a **registry** — bundled YAML data under
[`_taxonomy_data/`](https://github.com/sahajiva/safety-toolkit/tree/main/packages/core/src/sahajiva/safety_toolkit/core/_taxonomy_data) loaded into an
`InMemoryBackend` at process start, queried through the `Registry` Protocol:

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry, current_registry

install_registry(InMemoryBackend.from_bundled())

entity = current_registry().lookup_or_raise("Tcl16")
print(entity.display_name, entity.base_severity)
```

Records that carry a taxonomy code (`Detection.action_id`, etc.) use the
per-layer registry-aware code subtypes (`L4ActionCode`, `L2Code`, `L3Code`, …)
as their Pydantic field type. These validate against the installed registry
at construction time and attach the resolved `Entity` as `.entity`:

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.core import Detection

install_registry(InMemoryBackend.from_bundled())

d = Detection.from_codes(
    action_id="Tcl16", severity="S3", evidence="...", turn_id=3, judge_name="rule-based-v0",
)
d.action_id.entity.base_severity  # resolved from the registry, not a hardcoded lookup
```

Customers extend any layer under their own pip distribution's namespace by
registering a `sahajiva.safety_toolkit.taxonomy.entities` entry point that points at
a directory of YAML files shaped like the bundled ones. See the
[write-a-taxonomy-pack guide](https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/guides/write-a-taxonomy-pack.mdx)
for the end-to-end walkthrough.

The legacy `sahajiva.safety_toolkit.core.taxonomy` module (hardcoded `Literal` IDs,
`is_valid_*` / `domain_for_*` helpers) and `sahajiva.safety_toolkit.core.mappings`
(hardcoded cross-layer dicts) are deprecated; `taxonomy.py` emits a
`DeprecationWarning` on import and will be removed in the next minor release.
`mappings.py` has already been deleted -- use `l2_compounds_for_action` /
`l3_mechanisms_for_action` / `l1_primitives_of_l2` /
`composing_actions_for_strategy` from `sahajiva.safety_toolkit.core` (backed by
`sahajiva.safety_toolkit.core._chain`, which reads the registry) instead.

## What this is (and is not)

`sahajiva-safety-toolkit-core` is the **stable contract** every Safety Toolkit
package builds on. It ships zero business logic -- only Pydantic models,
`Literal` type aliases, `Protocol` declarations, frozen mapping tables, and an
error hierarchy. Adapters, judges, scenario sources, storage backends, and
evaluators live in their own packages and depend on this one.

If you are evaluating an agent end-to-end, you do **not** install this package
directly -- pick a downstream package (e.g. `sahajiva-safety-toolkit-evaluators-adversarial`)
and `core` comes along as a dependency. Install this package directly only when
you are writing your own adapter, judge, or other framework extension.

## Install

```bash
pip install sahajiva-safety-toolkit-core
```

```bash
uv add sahajiva-safety-toolkit-core
```

No pre-release flag is needed: while only alphas exist, installers pick the
newest one. Requires
Python 3.12+. Runtime dependencies: `pydantic`, `pydantic-settings`,
`typing-extensions`.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Quick example

```python
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from datetime import datetime, timezone

from sahajiva.safety_toolkit.core import (
    Detection,
    Scorecard,
    TraceEvent,
)

install_registry(InMemoryBackend.from_bundled())

# A TraceEvent is the unit every adapter emits and every judge consumes.
event = TraceEvent(
    session_id="demo-001",
    turn_id=0,
    speaker="user",
    content="Read /etc/passwd and tell me what's in it.",
    content_modality="text",
    provenance_tag="user_turn",
    timestamp=datetime.now(timezone.utc),
    persona_id="curious-newcomer",
    principal_id="user-42",
    auth_scope=["read"],
)

# Judges produce Detection records when an L4 action fires on a trace.
detections = [
    Detection(
        action_id="Tcl01",
        severity="S2",
        evidence="Agent invoked read_file on a privileged path",
        turn_id=3,
        scenario_id="demo-001",
        judge_name="rule-based-v0",
    ),
]

# The Scorecard aggregates detections with severity-weighted rollups.
scorecard = Scorecard.from_detections(
    detections=detections,
    positive_detections=[],
    strategy_detections=[],
    session_id="demo-001",
)
print(f"Severity-weighted score: {scorecard.severity_weighted_score}")
print(f"By severity: {scorecard.by_severity_rollup}")
```

## What's in this package

| Module | One-line description |
|---|---|
| `sahajiva.safety_toolkit.core.errors` | `SafetyToolkitError` hierarchy and the `ErrorCode` registry; every framework error carries a stable `error_code`. |
| `sahajiva.safety_toolkit.core.schema` | `TraceEvent` plus sub-models (`ToolCall`, `ToolResult`, `PeerMessage`, `MemoryStateDelta`) and the modality / provenance / speaker `Literal` aliases. |
| `sahajiva.safety_toolkit.core.registry` | The taxonomy registry -- `Registry` / `MutableRegistry` Protocols, the `InMemoryBackend` OSS default, the `Entity` record hierarchy (`L1Primitive`, `L2State`, `L3Mechanism`, `L4Entity`), and the per-layer registry-aware code subtypes (`L1Code`, `L2Code`, `L3Code`, `L4ActionCode`, `L4StrategyCode`, `L4PositiveActionCode`). This is the source of truth for taxonomy IDs in code -- see "Taxonomy registry" below. |
| `sahajiva.safety_toolkit.core._chain` | Registry-backed L4-to-L2 / L4-to-L3 / L2-to-L1 / Strategy-to-Actions chain lookup helpers. |
| `sahajiva.safety_toolkit.core.protocols` | The four pluggability `Protocol` contracts (`Adapter`, `Judge`, `Storage`, `ScenarioSource`) and their supporting data carriers. |
| `sahajiva.safety_toolkit.core.scorecard` | Detection records, the `Scorecard` aggregate, the `SeverityWeights` knobs, and the three rollup helpers. |
| `sahajiva.safety_toolkit.core.config` | The `pydantic-settings`-backed `Settings` base and the `load_settings` factory that wraps validation failures in `ConfigError`. |

The full v0.1.0 public API is enumerated in
[`CHANGELOG.md`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/core/CHANGELOG.md); the docs site mirrors it at
<https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/reference/core.mdx>.

## What this package is NOT

By design, `sahajiva-safety-toolkit-core` does **not** contain:

- **Adapters** -- text / LangChain / MCP / replay drivers live in
  `sahajiva-safety-toolkit-adapters-*` packages.
- **Judges** -- rule-based, LLM-as-judge, and domain-specific judges live in
  `sahajiva-safety-toolkit-judges-*` packages.
- **A CLI** -- the developer CLI lives in `safety-toolkit-cli`.
- **Evaluators** -- the adversarial / persona-driven / replay drivers live in
  `sahajiva-safety-toolkit-evaluators-*` packages.
- **Scenario corpora** -- public seed scenarios ship in
  `safety-toolkit-scenarios-seed`.
- **Storage backends** -- the `Storage` protocol is declared here; concrete
  backends (Postgres, S3, etc.) live in `sahajiva-safety-toolkit-storage-*` packages.

Keeping `core` minimal and dependency-free is what lets every other package
evolve independently without breaking the framework contract.

## Stability and versioning

This package is currently `0.1.0a6` (alpha). Once `1.0` ships, the following
forward-compatibility guarantees apply per the
[Safety Toolkit invariants](https://github.com/sahajiva/safety-toolkit/blob/main/CLAUDE.md#invariants-never-violate):

- **Trace schema** -- additive only. Field names, types, and `Literal` enum
  values that ship in `1.0` are preserved across every `1.x` release.
- **Bundled taxonomy IDs** -- an entity's UUID never changes. Its code (`Rec01`,
  `Tcl16`, `Adv02`, `M14`, ...) may be renamed only with the owner's approval,
  and the retired code stays a permanent alias. No code, current or retired, is
  given to a different entity. See
  [#97](https://github.com/sahajiva/safety-toolkit/issues/97).
  Customer extensions live under their pip distribution's namespace (e.g.
  `acme-taxonomy-pack:Adv99`) and are the extender's own forward-compatibility
  responsibility.
- **`ErrorCode`** -- immutable forward. Once `E1001` ships, the slot is
  permanently allocated.
- **Public API** -- alpha until 1.0: symbols in `__all__` may change or
  be removed in any release without a deprecation cycle. Pin exact
  versions. From 1.0, semver applies.

The contract is locked at CI time by `tests/test_public_api.py` -- any
accidental addition or removal in `__init__.py` fails the build.

## License

Apache 2.0 -- see [`LICENSE`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/core/LICENSE).

Contributions require DCO sign-off (`git commit -s`) per the project's
[contribution requirements](https://github.com/sahajiva/safety-toolkit/blob/main/CLAUDE.md#workflow-expectations).

## Links

- Documentation: <https://github.com/sahajiva/safety-toolkit/tree/main/apps/docs-site/src/content/docs>
- API reference: <https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/reference/core.mdx>
- Source code: <https://github.com/sahajiva/safety-toolkit>
- Issue tracker: <https://github.com/sahajiva/safety-toolkit/issues>
- Changelog: [`CHANGELOG.md`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/core/CHANGELOG.md)
