---
title: adapters-replay
description: Replay adapters for LangSmith, Langfuse, Phoenix, and raw OTel GenAI JSONL — score existing trace corpora without re-running the agent.
sidebar:
  order: 4
  badge:
    text: Pre-release
    variant: caution
---

:::caution[Alpha, not on PyPI]
Version `0.1.0a5`. Until 1.0 the API may change in any release.
:::

## Purpose

Converts traces captured by external observability platforms into Safety
Engineer's [trace schema](/concepts/trace-schema/). Four converters ship
today — LangSmith, Langfuse, Phoenix (Arize), and raw OTel GenAI
JSONL — so users can:

- Audit production traces against our [judges](/reference/judges-rule/)
  without re-running the agent.
- Run our scenario library against existing trace corpora.
- Move between observability vendors without losing scoring history.

Replayers are deliberate about fidelity: when a source corpus lacks
schema-required fields (e.g., `principal_id`, `auth_scope`), the replayer
emits a `SchemaDowngradeWarning` and applies best-effort defaults rather
than silently fabricating data.

## Install

Not on PyPI yet. From a clone of the repository:

```bash
uv sync --frozen --all-packages --all-extras
```

To install into your own project instead, see the
[Quickstart](/quickstart/#1-install).
After release: `pip install safety-engineer-adapters-replay`.


## Public API

```python
from safety_engineer.adapters.replay import (
    ReplayAdapterBase,               # shared base with mapping helpers
    LangSmithReplayer,               # from LangSmith Client.list_runs() → TraceEvent[]
    LangfuseReplayer,                # from Langfuse JSONL export → TraceEvent[]
    PhoenixReplayer,                 # from Arize Phoenix JSONL → TraceEvent[]
    OTelGenAIReplayer,               # from OTel GenAI semantic-convention JSONL → TraceEvent[]
    SchemaDowngradeWarning,          # raised when source corpus lacks required fields
)
```

| Symbol | Kind | Description |
|---|---|---|
| `ReplayAdapterBase` | class | Shared base with provenance-defaulting and schema-validation helpers. |
| `LangSmithReplayer` | class | Reads from `langsmith.Client.list_runs()` and yields `TraceEvent`s. |
| `LangfuseReplayer` | class | Reads Langfuse JSONL exports. |
| `PhoenixReplayer` | class | Reads Arize Phoenix JSONL exports. |
| `OTelGenAIReplayer` | class | Reads raw OTel GenAI semantic-convention JSONL. |
| `SchemaDowngradeWarning` | warning class | Issued when a source trace lacks fields the schema requires; defaults are applied and the limitation is flagged. |

Each replayer exposes a `replay(source) -> Iterable[TraceEvent]` method.
The contract differs slightly from the `Adapter.receive(turn, ctx)` shape —
replayers are offline batch converters, not interactive drivers — but the
output trace schema is identical.

## Quick example

```python
import warnings
from safety_engineer.adapters.replay import (
    LangSmithReplayer,
    SchemaDowngradeWarning,
)
from langsmith import Client

replayer = LangSmithReplayer()
runs = Client().list_runs(project_name="prod-agent", limit=100)

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always", SchemaDowngradeWarning)
    events = [event for run in runs for event in replayer.replay(run)]

for w in caught:
    print(f"downgrade: {w.message}")
```

## Full documentation

- [Component overview spec](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/components/adapters-replay/overview.md)
- [Package source](https://github.com/sahajiva/safety-engineer/tree/main/packages/adapters-replay)
- [`Adapter` Protocol](/reference/core/#safety_engineercoreprotocols) in `core`
- [Trace Schema](/concepts/trace-schema/) — what each replayer emits
