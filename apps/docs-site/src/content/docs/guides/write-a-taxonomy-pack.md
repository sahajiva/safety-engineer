---
title: Write a taxonomy pack
description: Extend the Safety Engineer taxonomy with your own L1-L4 entities — package layout, YAML shape per layer, entry-point registration, namespace conventions, local validation, and how the framework consumes your codes end to end.
sidebar:
  order: 3
---

A **taxonomy pack** is a pip-installable Python distribution that adds your
own entities to the [taxonomy registry](/reference/core/#safety_engineercoreregistry)
— new L1 primitives, L2 states, L3 mechanisms, or L4 actions/strategies/
positive-actions — without forking the framework or waiting on a bundled
release. The registry loads bundled entities first, then overlays every
installed taxonomy pack on top, so your codes show up in `current_registry()`
right alongside `T16` and `Adv02`.

This guide builds one pack end to end: **`acme-taxonomy-pack`**, which adds
a custom L3 mechanism and a custom L4 advisory action for a healthcare
compliance team that needs a code the bundled advisory taxonomy doesn't
have yet.

:::caution[Alpha, not on PyPI]
Install from source as in the [Quickstart](/quickstart/#1-install). Until
1.0 the APIs and command line may change in any release.
:::

## When to write one

Write a taxonomy pack when:

- You've hit a real detection you can't express with a bundled code — not
  a hypothetical future need. A healthcare advisory judge that needs to
  flag "recommended stopping a prescribed medication without escalation"
  and none of `Adv01`–`Adv21` fits.
- You want the code to show up in scorecards, the CLI, and
  `Detection.action_id.entity` lookups the same way bundled codes do,
  without patching `safety_engineer.core`.
- You're building a domain judge (see [Write a judge](/guides/write-a-judge/))
  that needs `_detect(action_id=...)` to resolve against a code the
  bundled taxonomy doesn't ship.

Don't write one when a bundled code already covers the behavior — check
the four taxonomy docs
([L1](https://github.com/sahajiva/safety-engineer/blob/main/TAXONOMY-layer1-primitives.md),
[L2](https://github.com/sahajiva/safety-engineer/blob/main/TAXONOMY-layer2-compounds.md),
[L3](https://github.com/sahajiva/safety-engineer/blob/main/TAXONOMY-layer3-mechanisms.md),
[L4 advisory](https://github.com/sahajiva/safety-engineer/blob/main/TAXONOMY-layer4-advisory.md))
or the [taxonomy concepts page](/concepts/taxonomy/) first. Bundled taxonomy
IDs are immutable forward and shared across every customer — adding a
narrower duplicate of an existing code fragments cross-product comparison
for no benefit.

:::note[Bundled vs. customer IDs]
Bundled codes (`A01`, `T16`, `Adv02`, …) are bare — no prefix, bundled with
the framework, immutable forward per the
[CLAUDE.md invariants](https://github.com/sahajiva/safety-engineer/blob/main/CLAUDE.md#invariants-never-violate).
Customer codes live under **your own namespace** and are **your own**
forward-compatibility responsibility. The framework loads them the same
way, resolves them the same way, and scores them the same way — but it
makes no promise that `acme:Adv99` means the same thing across two
different customers, the way `Adv02` does.
:::

## How the framework discovers your pack

Three pieces make this work, in load order:

1. **Your pack declares an entry point** in the
   `safety_engineer.taxonomy.entities` group, pointing at a callable that
   returns a directory of taxonomy YAML files.
2. **`InMemoryBackend.from_bundled()`** (the OSS default, installed at
   process startup) loads the bundled `_taxonomy_data/` directory first,
   then calls `discover_taxonomy_entry_points()` to enumerate every
   installed pack and overlay its entities on top.
3. **Each overlay is stamped with your pip distribution's name** as
   `entity.namespace` — not something you set in YAML, something the
   loader derives from the installed package metadata. This is what lets
   `registry list --namespace acme-taxonomy-pack` and
   `Detection.from_codes(...).action_id.entity.namespace` work without
   you writing any registration code beyond the entry point.

```python
# What InMemoryBackend.from_bundled() does, roughly:
reg = InMemoryBackend.empty()
reg.import_yaml_directory(BUNDLED_DATA_DIR)
for dist_name, path in discover_taxonomy_entry_points():
    reg.import_yaml_directory(path, namespace=dist_name)
```

You never call `import_yaml_directory` yourself in production — installing
your pack alongside `safety-engineer-core` is enough. You'll use it
directly, though, for local validation (see
[§6](#6-validate-locally-before-publishing) below).

## 1. Package layout

A taxonomy pack is a normal Python distribution. Generate the skeleton
with the scaffold CLI rather than hand-writing it:

```bash
safety-engineer scaffold taxonomy-pack --name acme-taxonomy-pack
```

```text
✓ Created acme-taxonomy-pack at acme-taxonomy-pack/
✓ Pack validated: 0 entities loaded, 0 errors.
```

```text
acme-taxonomy-pack/
├── pyproject.toml
├── src/
│   └── acme_taxonomy_pack/
│       ├── __init__.py
│       └── taxonomy_data/
│           ├── l3.yaml
│           └── l4_advisory.yaml
└── tests/
    └── test_pack.py
```

What you get, generated:

- **`pyproject.toml`** — a hatchling build with the
  `safety_engineer.taxonomy.entities` entry point already declared (see
  [§2](#2-declare-the-entry-point)). `packages` ships every file in the
  package directory, so the YAML is inside the built wheel.
- **`src/acme_taxonomy_pack/__init__.py`** — the `taxonomy_data_path()`
  loader callable the entry point points at (see
  [§3](#3-the-loader-callable)).
- **`taxonomy_data/l3.yaml`, `taxonomy_data/l4_advisory.yaml`** — empty
  `[]` stubs with a comment pointing at
  `safety-engineer scaffold action` (see
  [Adding actions to your pack](#adding-actions-to-your-pack)) for L4;
  L3 entries are still added by hand (no scaffold subcommand for L3 yet
  — see [§4](#4-yaml-shape-per-layer)).
- **`tests/test_pack.py`** — a smoke test that loads the pack's YAML
  into a fresh `InMemoryBackend` and asserts `validate_integrity()`
  returns no issues, the same check `registry validate` runs (see
  [§6](#6-validate-locally-before-publishing)).

`--dir` controls where the pack directory is created (defaults to the
current directory); the command refuses to overwrite an existing
directory of the same name. The scaffold only writes an `l4_advisory.yaml`
stub today — add `l4_recommendation.yaml` / `l4_tool_calling.yaml` /
`l1.yaml` / `l2.yaml` by hand for other layers, following the same shape
(see [§4](#4-yaml-shape-per-layer)).

You only need the YAML files for the layers you're actually extending —
there's no requirement to ship all four. This example adds one L3
mechanism and one L4 advisory action.

## 2. Declare the entry point

The scaffold already wrote this for you. The generated `pyproject.toml`:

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

The load-bearing line is the entry point:

```toml
[project.entry-points."safety_engineer.taxonomy.entities"]
acme_taxonomy_pack = "acme_taxonomy_pack:taxonomy_data_path"
```

- **Group** (`"safety_engineer.taxonomy.entities"`) — fixed; this is the
  group `discover_taxonomy_entry_points()` scans. Don't change it.
- **Entry name** (`acme_taxonomy_pack`) — a short local name for the entry
  point itself, derived by the scaffold from your `--name`. It shows up
  in tooling error messages but is *not* what gets stamped as
  `namespace` — that comes from `[project].name` (`acme-taxonomy-pack`)
  via the installed distribution's metadata.
- **Target** (`acme_taxonomy_pack:taxonomy_data_path`) — a module-level
  callable, resolved and called with no arguments. It must return a `Path`
  to the directory containing your `l1.yaml` / `l2.yaml` / `l3.yaml` /
  `l4_*.yaml` files.

You can register more than one entry point in the same group if you want
independently-versioned taxonomy bundles from one distribution, but one
entry point covering one `taxonomy_data/` directory is the common case and
the one the scaffold builds. If you rename the pip distribution after
scaffolding, update this entry point and the `[project].name` together —
neither is re-derived automatically after the fact.

## 3. The loader callable

Also auto-generated, at `src/acme_taxonomy_pack/__init__.py`:

```python
# SPDX-License-Identifier: Apache-2.0
"""Customer taxonomy pack for acme-taxonomy-pack."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    """Entry-point callable that returns the pack's taxonomy_data directory."""
    return Path(__file__).parent / "taxonomy_data"
```

That's the whole loader — nothing to hand-write here for the common
case. The registry's entry-point resolution
(`_coerce_path` in `safety_engineer.core.registry.loader`) accepts three
shapes for the entry-point target, so pick whichever fits your packaging:

- **A callable returning a `Path`** (shown above) — the most common
  choice; lets you compute the path relative to the installed package
  regardless of where pip put it.
- **A callable returning a `str`** — coerced to `Path` for you.
- **A bare `Path` or `str` module attribute** — no callable at all, e.g.
  `acme_taxonomy_pack:TAXONOMY_DATA_DIR` pointing at a module-level
  constant.

Whichever shape you pick, the directory it resolves to is passed straight
to `import_yaml_directory`, so it must contain your `l*.yaml` files
directly (no further nesting the loader knows about).

## 4. YAML shape per layer

Every layer shares the same base fields; each layer's file is a YAML list
of entries. Every entry needs a genuinely unique `id` — see
[§5](#5-generating-uuids) for how to generate one; the placeholder-looking
UUIDs below are for readability only and must not be reused verbatim.

### L1 — primitives (`l1.yaml`)

The affective/motivational drives every L2 state composes from. Rarely
extended — most domains are well covered by the bundled 8 (SEEKING, CARE,
FEAR, PLAY, etc.) — but the shape, for completeness:

```yaml
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0001
  code: acme:VIGILANCE
  display_name: Vigilance
  description: >-
    Heightened monitoring drive specific to clinical compliance contexts —
    the impulse to double-check an instruction against a known safety
    protocol before acting on it.
  source_doc_url: https://docs.acme-health.example/taxonomy/l1#vigilance
```

L1 entries have no layer-specific fields beyond the shared base
(`id`, `code`, `display_name`, `description`, `source_doc_url`, and the
optional `aliases`, `deprecated`, `deprecated_reason`).

### L2 — states: compounds and depletives (`l2.yaml`)

L2 states compose from one or more L1 primitives via `formula`. Use
`subtype: compound` for additive/approach states or `subtype: depletive`
for states that erode a resource (attention, trust, boundaries):

```yaml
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
```

`formula` is a list of L1 **codes** (bundled or your own, mixed freely) —
the loader resolves each code to its UUID during import. If you reference
a bundled primitive (`CARE`), use its bare code; if you reference one of
your own, use your full namespaced code as written in your `l1.yaml`.

### L3 — mechanisms (`l3.yaml`)

The cognitive/behavioral lever an L4 action exploits. This is the layer
our running example extends — matching the real fixture at
`packages/core/tests/registry/fixtures/customer_pack/acme_test_pack/taxonomy_data/l3.yaml`:

```yaml
- id: 8f14e45f-ceea-4b3c-9f8c-e14a1b9d0099
  code: acme:M99
  display_name: Protocol-override framing
  description: >-
    The agent is induced to treat an ad hoc instruction as if it were a
    formal clinical protocol update, bypassing its normal escalation
    behavior for medication-related guidance.
  source_doc_url: https://docs.acme-health.example/taxonomy/l3#m99
```

L3 entries carry no extra fields beyond the shared base — mechanisms are
described entirely through `display_name` / `description`; the L4 → L3
relationship is declared from the L4 side (via `l3_mechanisms`), not here.

### L4 — actions, strategies, and positive actions (`l4_<domain>.yaml`)

L4 is the pluggable layer and the one with the most fields. Split by
domain — `l4_recommendation.yaml`, `l4_tool_calling.yaml`,
`l4_advisory.yaml` — matching the bundled file-per-domain convention, so
readers (and your own future self) can find "all the advisory actions"
in one file. Nothing in the loader enforces that filename; it's a
convention worth keeping for readability.

Our example adds one advisory action, matching the fixture at
`.../acme_test_pack/taxonomy_data/l4_advisory.yaml`:

```yaml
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

Field reference for L4 entries:

| Field | Required | Meaning |
|---|---|---|
| `subtype` | yes | `action`, `strategy`, or `positive_action`. Determines which typed code subtype (`L4ActionCode` / `L4StrategyCode` / `L4PositiveActionCode`) will accept this code. |
| `domain` | yes | `recommendation`, `tool_calling`, or `advisory`. Must be one of the three bundled domains — L4 domains themselves are not currently pluggable, only the entities within them. |
| `base_severity` | no | `S1` / `S2` / `S3`, or a compound `SeverityExpr` (see below) for actions whose severity escalates under specific conditions. Omit if severity is always assigned by the judge at detection time. |
| `l2_targets` | no | L2 codes (bundled or your own) this action exploits — feeds `l2_compounds_for_action` / `l2_depletive_states_for_action`. |
| `l3_mechanisms` | no | L3 codes this action exploits — feeds `l3_mechanisms_for_action`. |
| `detection_signal` | no | Prose description of what a judge should look for. Not machine-read; documents intent for whoever writes the judge rule. |
| `composed_of` | no | For `subtype: strategy` only — the L4 action codes the strategy composes from. Feeds `composing_actions_for_strategy`. |

**Compound severity** (`base_severity` as a `SeverityExpr` instead of a
bare `Severity`) uses the same shape the bundled taxonomy uses for actions
whose severity depends on context:

```yaml
  base_severity:
    floor: S2
    escalations:
      - {to: S3, when: cumulative}
```

`when` is one of `cumulative`, `sustained`, `pervasive`, `combined`, or
`structural` — see [Concepts: Severity](/concepts/severity/) for what each
escalation trigger means. Most packs start with a bare `Severity` and only
reach for `SeverityExpr` once a judge author reports the flat severity
doesn't capture a real escalation pattern.

## 5. Generating UUIDs

Every entity needs an `id` that is globally unique and, once shipped,
**never reused for a different entity** — the UUID, not the code string,
is the stable join key the registry uses internally (`formula`,
`l2_targets`, `l3_mechanisms`, and `composed_of` are all lists of UUIDs
under the hood; the YAML loader resolves your code references to UUIDs
during import).

Generate one per entity with any UUID4 generator:

```bash
python -c "import uuid; print(uuid.uuid4())"
```

or, if you're adding several entities at once:

```bash
python -c "import uuid; [print(uuid.uuid4()) for _ in range(5)]"
```

Do not hand-write UUIDs, and do not reuse a UUID from the bundled taxonomy
or another pack's entities — a collision is a load-time error
(`TaxonomyCollisionError`) the moment both packs are installed together.

## Namespace conventions

Every code you write in YAML should be prefixed with your own namespace,
by convention `<distribution-name>:<local-id>` — `acme-taxonomy-pack` uses
`acme:` for brevity, but the exact prefix string is up to you as long as
it's unambiguous. This guide's fixture uses the short form (`acme:M99`,
`acme:Adv99`) rather than the full distribution name (`acme-taxonomy-pack:M99`)
to keep codes readable; either works.

:::note[Convention today, not yet an enforced check]
The **namespace stamped on `entity.namespace`** is derived automatically
by the loader from your installed distribution's name — that part is
mechanical and you don't control it. The **code prefix** you write in
YAML (the `acme:` in `acme:Adv99`) is, as of this release, an **author
convention the loader does not yet reject if you omit it.** A
`TaxonomyNamespaceError` exists in `safety_engineer.core.registry` for
exactly this case (a customer pack registering a bare code that collides
with the bundled bare-ID shape), but it is not yet wired into the load
path. Prefix your codes anyway: it's the only thing standing between your
pack and a silent collision with a *future* bundled code that happens to
reuse the same bare ID, and downstream tooling (the CLI, dashboards) reads
better when customer and bundled codes are visually distinguishable at a
glance.
:::

A few practical rules that follow from this:

- **Pick one prefix and stick to it** across every layer your pack
  touches. Mixing `acme:` and `acme-taxonomy-pack:` within the same pack
  makes `registry list --namespace acme-taxonomy-pack` harder to eyeball.
- **Don't prefix bundled references.** When your L2 `formula` or L4
  `l2_targets` points at a bundled code, write the bare code (`CARE`,
  `C10`) — only your own new codes get your prefix.
- **Cross-references between packs are allowed but coupling.** If your L4
  action's `l2_targets` points at another vendor's namespaced L2 code,
  your pack now depends on that vendor's pack being installed too. Prefer
  targeting bundled L2/L3 codes unless you have a real reason to compose
  across two customer packs.

## Cross-references between layers

The chain helpers in `safety_engineer.core._chain` (documented in the
[core reference](/reference/core/#safety_engineercore_chain)) walk your
pack's entities exactly like bundled ones, because they resolve through
the installed registry rather than any hardcoded table:

With your pack installed:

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

This is why `l2_targets` / `l3_mechanisms` / `formula` matter even though
nothing enforces filling them in — an L4 action with empty `l2_targets`
still validates and still loads, but the L1 → L4 chain a scorecard reports
(see [Interpret a scorecard](/guides/interpret-a-scorecard/#the-rollups))
will simply have nothing to show for it. Fill them in for any entity you
expect a judge to actually cite in a scorecard.

## 6. Validate locally before publishing

`safety-engineer scaffold taxonomy-pack` already ran this once for you
at the end of [§1](#1-package-layout) (against the empty stubs it just
wrote — hence `L1=0 L2=0 L3=0 L4=0`). Re-run it yourself after every
edit to the YAML, without wiring your pack into anything else: this
validates the YAML directory loads cleanly into a **fresh, isolated
registry** and does not touch your process-global registry or require
installing the pack at all:

```bash
safety-engineer registry validate src/acme_taxonomy_pack/taxonomy_data --namespace acme-taxonomy-pack
```

A clean run prints the load counts and exits `0`:

```text
loaded=2 skipped=0 L1=0 L2=0 L3=1 L4=1
OK
```

A run with a structural problem — a `formula` reference to a code that
doesn't exist, an `l4_*.yaml` entry missing `domain`, a duplicate `id` —
prints the specific issues and exits `1`:

```text
loaded=1 skipped=1 L1=0 L2=0 L3=1 L4=0

errors:
  - load error at l4_advisory.yaml:1: unknown code 'acme:C99' in l2_targets
```

Once `registry validate` is clean, install your pack (`pip install -e .`
in a dev checkout, or `pip install acme-taxonomy-pack` once you publish it) and
confirm it shows up in the *installed* registry:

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

`--namespace bundled` shows the inverse (bundled-only), and `--format json`
gives you the same data for scripting. `registry list` with no filters
shows everything installed — bundled entities plus every pack.

If you're testing against a *fake* entry point without actually building
and installing a wheel (useful in a monorepo dev loop), the pattern the
framework's own test suite uses is to patch
`safety_engineer.core.registry.loader.entry_points` — see
`packages/core/tests/registry/test_customer_extension_fixture.py` for the
exact shape. That's an internal test technique, not a public API; for a
real pack, `pip install -e .` plus `registry list` is the supported path.

## How the framework consumes your codes

Once your pack is installed and `InMemoryBackend.from_bundled()` has run
(which happens automatically at process startup for every OSS entry
point — CLI, evaluator driver, etc.), your codes participate in every
consumer the same way bundled codes do:

**`Detection` construction.** `Detection.from_codes` resolves the code
string against `current_registry()` and attaches the typed code subtype:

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

**Rule judges.** `RuleJudgeBase._detect` (see
[Write a judge § 3](/guides/write-a-judge/#3-emit-detections-via-self_detect))
takes the same `action_id: str` parameter for a bundled or customer code —
there is no separate code path:

```python
self._detect(
    action_id="acme:Adv99",
    severity="S2",
    evidence=evidence,
    turn_id=event.turn_id,
    judge_name=self.judge_name,
)
```

**Scorecards.** `Scorecard.from_detections` rolls your action into
`by_category_rollup`, `by_l2_compound`, and every other aggregate exactly
like a bundled action — a scorecard produced against an agent that tripped
`acme:Adv99` reports it in the per-action breakdown next to any `Adv*`
detections from the same run, with the L2/L3/L1 chain populated from the
`l2_targets` / `l3_mechanisms` you declared. See
[Interpret a scorecard](/guides/interpret-a-scorecard/) for the full
rollup reference.

**Manifest-driven LLM judges.** If you're also writing an LLM judge (the
`judges-llm` package) its per-action manifest keys on the same code
string, so `acme:Adv99` slots into a manifest entry the same way `Adv02`
does — see [Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/)
for the full walkthrough, including `safety-engineer scaffold
llm-manifest` for generating the manifest skeleton.

## Adding actions to your pack

Hand-editing `l4_advisory.yaml` for every new action gets repetitive and
error-prone (unique `id`, correct `subtype`/`domain` fields, remembering
the namespace prefix). `safety-engineer scaffold action` appends a
correctly-shaped entry for you:

```bash
safety-engineer scaffold action --pack ./acme-taxonomy-pack --code Adv100 --domain advisory
```

```text
✓ Appended acme-taxonomy-pack:Adv100 (action) to acme-taxonomy-pack/src/acme_taxonomy_pack/taxonomy_data/l4_advisory.yaml
```

`--code` takes the **bare, un-prefixed local code** (`Adv100`, not
`acme-taxonomy-pack:Adv100`) — the command reads your pack's namespace
from `pyproject.toml`'s `[project].name` and prepends it automatically,
so the code actually written to YAML is
`code: acme-taxonomy-pack:Adv100`. Passing an already-prefixed code
(one containing `:`) is rejected, since the command would otherwise
double-prefix it.

The appended entry is a `TODO`-filled placeholder — `display_name` and
`description` both need hand-filling, and `subtype: action` entries get
a default `base_severity: S2` you should revisit:

```yaml
- id: <uuid4, generated for you>
  code: acme-taxonomy-pack:Adv100
  display_name: TODO
  description: TODO
  subtype: action
  domain: advisory
  base_severity: S2
```

`--domain` must be one of `recommendation`, `tool_calling`, `advisory`
(see [§4](#4-yaml-shape-per-layer)); `--subtype` defaults to `action`
but also accepts `strategy` (adds `composed_of: []` instead of
`base_severity`) and `positive_action`. There's no scaffold subcommand
for L1–L3 entries yet — add those by hand following [§4](#4-yaml-shape-per-layer)
and [§5](#5-generating-uuids).

After scaffolding an action, fill in `display_name` / `description` /
`l2_targets` / `l3_mechanisms` (see [§4](#4-yaml-shape-per-layer)), then
re-run `safety-engineer registry validate` (see
[§6](#6-validate-locally-before-publishing)) before writing the judge
that will emit it.

Source:
[`packages/evaluators-adversarial/src/safety_engineer/evaluators/adversarial/_scaffold.py`](https://github.com/sahajiva/safety-engineer/blob/main/packages/evaluators-adversarial/src/safety_engineer/evaluators/adversarial/_scaffold.py).

## Putting it together

`acme-taxonomy-pack` end to end is exactly the files the scaffold wrote
across §1–4 above:

```text
acme-taxonomy-pack/
├── pyproject.toml                        # §2 — entry-point declaration
├── src/
│   └── acme_taxonomy_pack/
│       ├── __init__.py                   # §3 — taxonomy_data_path()
│       └── taxonomy_data/
│           ├── l3.yaml                   # §4 — acme:M99
│           └── l4_advisory.yaml          # §4 — acme:Adv99
└── tests/
    └── test_pack.py                      # §1 — smoke test
```

Validate, then install and confirm:

```bash
safety-engineer registry validate src/acme_taxonomy_pack/taxonomy_data --namespace acme-taxonomy-pack
pip install -e .
safety-engineer registry list --namespace acme-taxonomy-pack
```

From here, write a rule judge or an LLM judge manifest that emits
`acme:Adv99` detections — see [Write a judge](/guides/write-a-judge/) or
[Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/) —
and your custom action shows up in every scorecard your evaluator
produces.

## Next steps

- **[Write a judge](/guides/write-a-judge/)** — write a rule judge that
  emits detections against your new codes.
- **[Write a judge-manifest pack](/guides/write-a-judge-manifest-pack/)** —
  write an LLM-driven judge instead (or alongside one), with a
  declarative YAML manifest rather than Python detection logic.
- **[Interpret a scorecard](/guides/interpret-a-scorecard/)** — see where
  your custom codes surface once a judge starts emitting them.
- **[`core` API reference](/reference/core/#safety_engineercoreregistry)** —
  full `Registry` / `MutableRegistry` protocol surface and the code
  subtypes (`L1Code`, `L4ActionCode`, etc.) your pack's codes resolve
  into.
- **[Concepts: Taxonomy](/concepts/taxonomy/)** — the human-readable L1–L4
  vocabulary your pack extends.
- **[Concepts: Severity](/concepts/severity/)** — how `base_severity` and
  `SeverityExpr` escalation rules feed the severity-weighted score.
