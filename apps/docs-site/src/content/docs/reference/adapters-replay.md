---
title: adapters-replay
description: Replay adapters that convert LangSmith, Langfuse, Phoenix and OTel GenAI JSONL traces, so existing traces can be judged without running the agent.
sidebar:
  order: 4
---

Converts traces from LangSmith, Langfuse, Phoenix (Arize) and raw OTel GenAI
JSONL into the [trace schema](/concepts/trace-schema/), so you can judge
production traces without running the agent again, run the scenario library
against existing corpora, and change observability vendor without losing
scoring history. When a source lacks required fields such as `principal_id` or
`auth_scope`, the replayer issues a `SchemaDowngradeWarning` and applies
defaults instead of inventing data. Source:
[`packages/adapters-replay`](https://github.com/sahajiva/safety-engineer/tree/main/packages/adapters-replay).

## Install

```bash
pip install safety-engineer-adapters-replay
```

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

Each replayer has `replay(source) -> Iterable[TraceEvent]`. Replayers are
offline batch converters, not interactive drivers, so this differs from
`Adapter.receive(turn, ctx)`; the output schema is the same.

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
