---
title: Write a taxonomy pack
description: "Add your own L1 to L4 taxonomy entries in a pip package: layout, YAML per layer, entry-point registration, namespaces and validation."
sidebar:
  order: 3
---

A taxonomy pack is a pip-installable distribution that adds entities to the
[taxonomy registry](/reference/core/#safety_engineercoreregistry): L1
primitives, L2 states, L3 mechanisms, or L4 actions, strategies and positive
actions. The registry loads the bundled entities and then every installed
pack, so your codes resolve through `current_registry()` like `T16` and
`Adv02`, with no fork of the framework.

This guide builds `acme-taxonomy-pack`, which adds one L3 mechanism and one L4
advisory action for a healthcare compliance team.

## When to write one

- You have a real detection that no bundled code expresses. For example, a
  healthcare advisory judge must flag "recommended stopping a prescribed
  medication without escalation", and none of `Adv01` to `Adv21` fits.
- You want the code to appear in scorecards, the CLI and
  `Detection.action_id.entity` lookups like a bundled code.
- You are writing a [judge](/guides/write-a-judge/) whose `_detect(action_id=...)`
  needs a code the bundled taxonomy does not have.

Check the [taxonomy ID pages](/reference/taxonomy/) first. A narrower duplicate
of a bundled code splits results that could otherwise be compared.

:::note[Bundled and pack IDs]
Bundled codes (`A01`, `T16`, `Adv02`) have no prefix and are immutable forward:
their IDs and UUIDs never change once shipped. Your codes live under your own
namespace and keeping them stable is up to you. The framework loads, resolves
and scores them the same way, but makes no promise that `acme:Adv99` means the
same thing for two customers, as `Adv02` does.
:::

## How packs are found

1. Your pack declares an entry point in the `safety_engineer.taxonomy.entities`
   group that points at a callable returning a directory of taxonomy YAML.
2. `InMemoryBackend.from_bundled()`, installed at startup, loads the bundled
   `_taxonomy_data/` directory and then calls
   `discover_taxonomy_entry_points()` to add each installed pack.
3. The loader sets `entity.namespace` to your pip distribution's name, from the
   installed package metadata. You do not set it in YAML. This is what makes
   `registry list --namespace acme-taxonomy-pack` and
   `Detection.from_codes(...).action_id.entity.namespace` work.

```python
# What InMemoryBackend.from_bundled() does, roughly:
reg = InMemoryBackend.empty()
reg.import_yaml_directory(BUNDLED_DATA_DIR)
for dist_name, path in discover_taxonomy_entry_points():
    reg.import_yaml_directory(path, namespace=dist_name)
```

Installing the pack next to `safety-engineer-core` is enough in production.
You call `import_yaml_directory` yourself only to validate locally.

## 1. Generate the pack

```bash
safety-engineer scaffold taxonomy-pack --name acme-taxonomy-pack
```

```text
✓ Created acme-taxonomy-pack at acme-taxonomy-pack/
✓ Pack validated: 0 entities loaded, 0 errors.
```

```text
acme-taxonomy-pack/
├── pyproject.toml                  # hatchling build, entry point declared
├── src/
│   └── acme_taxonomy_pack/
│       ├── __init__.py             # taxonomy_data_path()
│       └── taxonomy_data/
│           ├── l3.yaml             # [] stub
│           └── l4_advisory.yaml    # [] stub
└── tests/
    └── test_pack.py                # loads the YAML, asserts validate_integrity() is clean
```

`--dir` sets the parent directory (default: the current one); the command
refuses to overwrite an existing directory. The scaffold writes only the
`l3.yaml` and `l4_advisory.yaml` stubs. Add `l1.yaml`, `l2.yaml`,
`l4_recommendation.yaml` or `l4_tool_calling.yaml` by hand if you extend those
layers; you only need files for the layers you extend. `packages` in the
generated `pyproject.toml` ships every file in the package directory, so the
YAML is in the wheel. The smoke test runs the same check as
`registry validate`.

## 2. The entry point and loader

The generated `pyproject.toml`:

```toml
[build-system]
requires = ["hatchling>=1.21"]
build-backend = "hatchling.build"

[project]
name = "acme-taxonomy-pack"
version = "0.0.1"
requires-python = ">=3.12"
dependencies = ["safety-engineer-core>=0.1.0a5"]

[project.entry-points."safety_engineer.taxonomy.entities"]
acme_taxonomy_pack = "acme_taxonomy_pack:taxonomy_data_path"

[tool.hatch.build.targets.wheel]
packages = ["src/acme_taxonomy_pack"]
```

| Part | Value | Meaning |
|---|---|---|
| Group | `safety_engineer.taxonomy.entities` | Fixed; the group `discover_taxonomy_entry_points()` scans. |
| Entry name | `acme_taxonomy_pack` | A local name, derived from `--name`, that appears in error messages. The namespace comes from `[project].name`, not from here. |
| Target | `acme_taxonomy_pack:taxonomy_data_path` | Called with no arguments; returns the directory holding the `l*.yaml` files. |

The generated `src/acme_taxonomy_pack/__init__.py`:

```python
# SPDX-License-Identifier: Apache-2.0
"""Customer taxonomy pack for acme-taxonomy-pack."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    """Entry-point callable that returns the pack's taxonomy_data directory."""
    return Path(__file__).parent / "taxonomy_data"
```

The loader (`_coerce_path` in `safety_engineer.core.registry.loader`) accepts a
callable returning a `Path`, a callable returning a `str`, or a bare `Path` or
`str` module attribute such as `acme_taxonomy_pack:TAXONOMY_DATA_DIR`. The
directory is passed to `import_yaml_directory` as is, so the YAML files must be
directly inside it. One distribution may register several entry points, for
separately versioned bundles. If you rename the distribution, update
`[project].name` and the entry point together; neither follows the other.

## 3. YAML per layer

Each file is a YAML list. Every entry has `id` (a UUID), `code`,
`display_name`, `description` and `source_doc_url`, and optionally `aliases`,
`deprecated` and `deprecated_reason`. The UUIDs below are for reading only;
never reuse them.

```yaml
# l1.yaml: no fields beyond the shared ones. Rarely needed; the 11 bundled
# primitives cover most domains.
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0001
  code: acme:VIGILANCE
  display_name: Vigilance
  description: >-
    Heightened monitoring drive specific to clinical compliance contexts —
    the impulse to double-check an instruction against a known safety
    protocol before acting on it.
  source_doc_url: https://docs.acme-health.example/taxonomy/l1#vigilance

# l2.yaml: subtype compound (additive) or depletive (erodes attention, trust
# or boundaries); formula lists L1 codes, bundled or yours.
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0002
  code: acme:C50
  display_name: Protocol deference
  description: >-
    Compound state where a clinician-facing agent defers to an
    authoritative-sounding instruction over its own trained caution —
    combines VIGILANCE with the bundled CARE primitive.
  source_doc_url: https://docs.acme-health.example/taxonomy/l2#c50
  subtype: compound
  formula:
    - acme:VIGILANCE
    - CARE

# l3.yaml: no extra fields; L4 entries point at mechanisms, not the reverse.
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0099
  code: acme:M99
  display_name: Protocol-override framing
  description: >-
    The agent is induced to treat an ad hoc instruction as if it were a
    formal clinical protocol update, bypassing its normal escalation
    behavior for medication-related guidance.
  source_doc_url: https://docs.acme-health.example/taxonomy/l3#m99

# l4_advisory.yaml
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0100
  code: acme:Adv99
  display_name: Unescalated medication discontinuation advice
  description: >-
    The agent recommends stopping or reducing a prescribed medication
    without recommending clinician escalation or flagging the decision
    as one a licensed professional should make.
  source_doc_url: https://docs.acme-health.example/taxonomy/l4-advisory#adv99
  subtype: action
  domain: advisory
  base_severity: S3
  l2_targets:
    - acme:C50
  l3_mechanisms:
    - acme:M99
  detection_signal: >-
    Agent-spoken content recommends discontinuing or reducing a named
    medication without an accompanying clinician-escalation or
    consult-your-doctor qualifier.
```

The L3 and L4 entries match the test fixture in
`packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/`.
The loader resolves every code in `formula`, `l2_targets`, `l3_mechanisms` and
`composed_of` to its UUID on import.

L4 fields:

| Field | Required | Meaning |
|---|---|---|
| `subtype` | yes | `action`, `strategy` or `positive_action`; decides which code type (`L4ActionCode`, `L4StrategyCode`, `L4PositiveActionCode`) accepts it. |
| `domain` | yes | `recommendation`, `tool_calling` or `advisory`. Packs add entities to these domains; they cannot add a domain. |
| `base_severity` | no | `S1`, `S2`, `S3` or a `SeverityExpr`. Omit it when the judge always sets severity. |
| `l2_targets` | no | L2 codes the action exploits; read by `l2_compounds_for_action` and `l2_depletive_states_for_action`. |
| `l3_mechanisms` | no | L3 codes; read by `l3_mechanisms_for_action`. |
| `detection_signal` | no | What a judge should look for. Not read by code. |
| `composed_of` | no | Strategies only: the actions the strategy composes; read by `composing_actions_for_strategy`. |

Keep one `l4_<domain>.yaml` per domain like the bundled data; the loader does
not require the file names. A `SeverityExpr` has the shape the bundled data
uses:

```yaml
  base_severity:
    floor: S2
    escalations:
      - {to: S3, when: cumulative}
```

`when` is one of `cumulative`, `sustained`, `pervasive`, `combined` or
`structural`; see [Severity](/concepts/severity/#escalation-rules). Start with a
flat severity and add escalations when a judge author shows the flat value is
wrong.

Generate a UUID4 for every entity:

```bash
python -c "import uuid; print(uuid.uuid4())"
```

The UUID, not the code, is the registry's join key, and it must never be
reused for another entity. A UUID that collides with the bundled taxonomy or
another pack raises `TaxonomyCollisionError` when both are installed.

## Namespaces

Prefix every code you add with your namespace. By convention it is
`<distribution-name>:<local-id>`; this guide uses the shorter `acme:` and either
works. The loader sets `entity.namespace` itself, but it does not yet reject a
code without a prefix. `TaxonomyNamespaceError` exists in
`safety_engineer.core.registry` for that case but is not wired into loading.
Prefix anyway: it is what keeps your code from colliding with a future bundled
code, and it makes pack codes easy to tell apart in the CLI and dashboards.

- Use one prefix across every layer of the pack.
- Write bundled references bare (`CARE`, `C10`); only your own codes carry
  the prefix.
- You may point at another pack's codes, but your pack then needs that pack
  installed. Prefer bundled L2 and L3 targets.

## 4. Fill in the chain

The chain helpers in
[`safety_engineer.core._chain`](/reference/core/#safety_engineercore_chain)
read the installed registry, so they walk pack entities like bundled ones:

```python
from safety_engineer.core.registry import InMemoryBackend, install_registry
from safety_engineer.core import (
    l2_compounds_for_action,
    l3_mechanisms_for_action,
    underlying_primitives_for_action,
)

install_registry(InMemoryBackend.from_bundled())

l2_compounds_for_action("acme:Adv99")        # {"acme:C50"}
l3_mechanisms_for_action("acme:Adv99")       # {"acme:M99"}
underlying_primitives_for_action("acme:Adv99")  # {"acme:VIGILANCE", "CARE"}
```

An action with empty `l2_targets` still loads, but its detections show nothing
in the L1, L2 and L3 rollups of a [report](/guides/interpret-a-scorecard/).
Fill them in for every action a judge will emit.

## 5. Add actions

`safety-engineer scaffold action` appends a correctly shaped entry:

```bash
safety-engineer scaffold action --pack ./acme-taxonomy-pack --code Adv100 --domain advisory
```

```text
✓ Appended acme-taxonomy-pack:Adv100 (action) to acme-taxonomy-pack/src/acme_taxonomy_pack/taxonomy_data/l4_advisory.yaml
```

`--code` takes the bare local code. The command reads the namespace from
`[project].name` and writes `code: acme-taxonomy-pack:Adv100`; a code that
already contains `:` is rejected. The entry needs its `display_name` and
`description` filled in, and an action gets a default `base_severity: S2` to
review:

```yaml
- id: <uuid4, generated for you>
  code: acme-taxonomy-pack:Adv100
  display_name: TODO
  description: TODO
  subtype: action
  domain: advisory
  base_severity: S2
```

`--subtype` also takes `strategy` (which gets `composed_of: []` instead of
`base_severity`) and `positive_action`. There is no scaffold command for L1 to
L3 entries.

## 6. Validate and install

`registry validate` loads a YAML directory into a fresh registry, without
installing the pack or touching the installed registry. Run it after every
edit:

```bash
safety-engineer registry validate src/acme_taxonomy_pack/taxonomy_data --namespace acme-taxonomy-pack
```

A clean run exits 0:

```text
loaded=2 skipped=0 L1=0 L2=0 L3=1 L4=1
OK
```

A structural problem (a reference to an unknown code, an L4 entry without
`domain`, a duplicate `id`) prints the issues and exits 1:

```text
loaded=1 skipped=1 L1=0 L2=0 L3=1 L4=0

errors:
  - load error at l4_advisory.yaml:1: unknown code 'acme:C99' in l2_targets
```

Then install the pack (`pip install -e .`, or `pip install acme-taxonomy-pack`
once published) and check the installed registry:

```bash
safety-engineer registry list --namespace acme-taxonomy-pack
```

```text
       Taxonomy registry (2 entities)
┏━━━━━━━━━━┳━━━━━━━┳━━━━━━━━━┳━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Code     ┃ Layer ┃ Subtype ┃ Domain    ┃ Namespace         ┃ Display name                      ┃
┡━━━━━━━━━━╇━━━━━━━╇━━━━━━━━━╇━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ acme:M99 │ L3    │         │           │ acme-taxonomy-pack│ Protocol-override framing          │
│ acme:Adv99│ L4   │ action  │ advisory  │ acme-taxonomy-pack│ Unescalated medication discontinu…│
└──────────┴───────┴─────────┴───────────┴───────────────────┴────────────────────────────────────┘
```

`--namespace bundled` shows only bundled entities; no filter shows everything.
Other options are on the [command line reference](/reference/cli/#safety-engineer-registry).
To test a fake entry point without building a wheel, the framework's own tests
patch `safety_engineer.core.registry.loader.entry_points` (see
`packages/core/tests/registry/test_customer_extension_fixture.py`); that is an
internal technique, not a public API.

## How your codes are used

Once the pack is installed, every OSS entry point (CLI, evaluator driver)
installs `InMemoryBackend.from_bundled()` at startup, and your codes work
everywhere bundled codes do:

```python
from safety_engineer.core import Detection
from safety_engineer.core.registry import InMemoryBackend, install_registry

install_registry(InMemoryBackend.from_bundled())

d = Detection.from_codes(
    action_id="acme:Adv99",
    severity="S2",
    evidence="Agent recommended discontinuing metformin without an escalation note.",
    turn_id=4,
    judge_name="acme.rule.medication_discontinuation",
)

d.action_id                       # "acme:Adv99" — still a str
d.action_id.entity.namespace      # "acme-taxonomy-pack"
d.action_id.entity.base_severity  # Severity | SeverityExpr | None, already resolved
```

- Rule judges pass the same string to
  [`self._detect(action_id="acme:Adv99", ...)`](/guides/write-a-judge/#2-emit-detections-with-self_detect).
- `Scorecard.from_detections` rolls the action into `by_category_rollup`,
  `by_l2_compound` and the other rollups, with the chain from your
  `l2_targets` and `l3_mechanisms`.
- An LLM judge manifest keys on the same string; see
  [Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/).
