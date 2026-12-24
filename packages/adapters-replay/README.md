# sahajiva-safety-toolkit-adapters-replay

[![Python](https://img.shields.io/badge/python-3.12%2B-blue)](https://www.python.org/downloads/)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](https://github.com/sahajiva/safety-toolkit/blob/main/packages/adapters-replay/LICENSE)

Replay adapters for the [Safety Toolkit](https://github.com/sahajiva/safety-toolkit)
framework. Converts traces captured by external observability platforms
(LangSmith, Langfuse, Arize Phoenix, OpenTelemetry GenAI) into the
framework's standard `TraceEvent` shape so existing scenario libraries
and judges can evaluate production trace corpora **post-hoc** — without
re-running the agent.

## What this is

`sahajiva-safety-toolkit-adapters-replay` lets you point Safety Toolkit judges
at an existing corpus of production traces — traces you captured with an
observability vendor before adopting Safety Toolkit, or traces that
live in a vendor system you do not control. v0.1.0 ships four
replayers covering ~90% of the observability-platform install base, plus
`OTelGenAIReplayer` as a vendor-neutral fallback for any backend that
emits `gen_ai.*` semantic-convention spans.

| Replayer | Source | Optional extra |
|---|---|---|
| `LangSmithReplayer` | `langsmith.Client.list_runs()` + JSONL exports | `[langsmith]` |
| `LangfuseReplayer` | Langfuse Trace + Observation JSONL exports / SDK | `[langfuse]` |
| `PhoenixReplayer` | Arize Phoenix / OpenInference span JSONL | `[phoenix]` |
| `OTelGenAIReplayer` | OpenTelemetry GenAI semantic-convention spans (OTLP / JSONL) | `[otel]` |

Dict / JSONL sources never trip the vendor SDK import — install only
the extras for sources you actually live-resolve from.

## Install

```bash
pip install sahajiva-safety-toolkit-adapters-replay
```

Selective vendor extras (install only what you need):

```bash
pip install 'sahajiva-safety-toolkit-adapters-replay[langsmith]'
pip install 'sahajiva-safety-toolkit-adapters-replay[langfuse]'
pip install 'sahajiva-safety-toolkit-adapters-replay[phoenix]'
pip install 'sahajiva-safety-toolkit-adapters-replay[otel]'
```

Requires Python 3.12+.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Quick start

Every replayer exposes the same three-method shape:

```python
replayer = VendorReplayer()
events: list[TraceEvent] = list(replayer.replay(source))
```

`source` accepts any of:

* a single `dict` — one vendor record
* a `list[dict]` — many vendor records
* a `pathlib.Path` or `str` path — a `.json` or `.jsonl` export file
* a vendor-id `str` — resolved via the bound SDK client (requires the
  matching optional extra)
* a vendor SDK object with `.model_dump()` / `.dict()` — duck-typed

Emitted `TraceEvent`s validate cleanly against
`sahajiva.safety_toolkit.core.schema.TraceEvent` and feed straight into
`sahajiva-safety-toolkit-judges-rule`,
`sahajiva-safety-toolkit-evaluators-adversarial`, or any judge / scorecard that
consumes the standard schema.

## Per-source examples

### LangSmith

```python
from sahajiva.safety_toolkit.adapters.replay import LangSmithReplayer

replayer = LangSmithReplayer()
with open("langsmith_runs.jsonl") as f:
    events = list(replayer.replay(f.name))

# Or live-resolve via the SDK (requires `[langsmith]` extra):
from langsmith import Client

client = Client()
replayer = LangSmithReplayer(client=client)
events = list(replayer.replay("a4f1...run-id"))
```

**What we drop from LangSmith:** `total_tokens`, `prompt_tokens`,
`completion_tokens`, `input_token_count`, `output_token_count`,
`error_stacktrace` — token accounting and stack traces have no standard
schema slot. Each dropped field fires one
`SchemaDowngradeWarning(field=..., reason=...)` per Run. Run identity
fields (`run_id`, `run_type`, `parent_run_id`) are preserved as
`sahajiva.safety_toolkit.langsmith.*` extensions.

### Langfuse

```python
from sahajiva.safety_toolkit.adapters.replay import LangfuseReplayer

replayer = LangfuseReplayer()
events = list(replayer.replay("langfuse_export.jsonl"))

# Or live-resolve via the SDK (requires `[langfuse]` extra):
from langfuse import Langfuse

client = Langfuse()
replayer = LangfuseReplayer(client=client)
events = list(replayer.replay("trace-uuid-here"))
```

**What we drop from Langfuse:** `usage` (the token-accounting block),
`calculated_total_cost`, `calculated_input_cost`,
`calculated_output_cost`, `total_cost` (Langfuse-side cost rollups),
`level` and `status_message` (log-line metadata distinct from our
`Severity` model). `EVENT`-type observations are skipped (they have no
matching `provenance_tag`); a non-tool `SPAN` is skipped unless it is
tool-shaped (paired `tool_call` / `tool_return`). Each skipped record
fires one `SchemaDowngradeWarning`.

### Arize Phoenix

```python
from sahajiva.safety_toolkit.adapters.replay import PhoenixReplayer

replayer = PhoenixReplayer()
events = list(replayer.replay("phoenix_spans.jsonl"))
```

**What we drop from Phoenix / OpenInference:**
`llm.token_count.{prompt,completion,total,prompt_details,completion_details}`
(token accounting), `status_code`, `status_message`, `exception.type`,
`exception.message`, `exception.stacktrace` (OpenTelemetry status /
exception block — distinct from our `Severity`). `EMBEDDING` spans
are silently skipped (they have no `provenance_tag` mapping); other
`span.kind` values that are not `LLM` / `CHAIN` / `TOOL` / `RETRIEVER` /
`AGENT` fire a `SchemaDowngradeWarning` and are skipped. **Critical
preservation:** `RETRIEVER` documents are tagged `retrieved_context`
so the indirect-injection family (Tcl16/Tcl17/Tcl18) judges still fire on
replayed corpora.

### OpenTelemetry GenAI (vendor-neutral fallback)

```python
from sahajiva.safety_toolkit.adapters.replay import OTelGenAIReplayer

replayer = OTelGenAIReplayer()
events = list(replayer.replay("otel_spans.jsonl"))
```

The replayer accepts both flat span dicts and full OTLP-shaped
envelopes (`resourceSpans` → `scopeSpans` → `spans`). It dispatches on
the five OTel GenAI event types
(`gen_ai.user.message` / `gen_ai.system.message` /
`gen_ai.assistant.message` / `gen_ai.tool.message` / `gen_ai.choice`)
and falls back to the legacy `gen_ai.prompt` / `gen_ai.completion`
attribute pair for OTel GenAI < v1.20.

**What we drop from OTel GenAI:** `gen_ai.usage.{input,output,total}_tokens`,
`gen_ai.request.{temperature,top_p,top_k,max_tokens,frequency_penalty,presence_penalty,stop_sequences}`,
`gen_ai.response.{finish_reasons,id}` — token / sampling / decoding
metadata. Embedding spans (`gen_ai.operation.name == "embeddings"`) are
silently skipped. `sahajiva.safety_toolkit.*` attributes already on the source
span pass through unchanged so callers can pre-stamp identity columns.

## Lossy conversions and `SchemaDowngradeWarning`

The Safety Toolkit trace schema is **additive only** (see
[CLAUDE.md](https://github.com/sahajiva/safety-toolkit/blob/main/CLAUDE.md#invariants-never-violate)).
The only legitimate "lossy" direction is replay: when a vendor record
carries information the standard schema cannot represent, the helper
emits a `SchemaDowngradeWarning` rather than silently dropping the
data. The warning carries the vendor namespace, the dropped field name,
and the reason — callers can filter, capture, or escalate via the
standard [`warnings`](https://docs.python.org/3/library/warnings.html)
module:

```python
import warnings
from sahajiva.safety_toolkit.adapters.replay import (
    LangSmithReplayer,
    SchemaDowngradeWarning,
)

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always", SchemaDowngradeWarning)
    events = list(LangSmithReplayer().replay("runs.jsonl"))

for w in caught:
    print(w.message)
```

Identity downgrades (missing `principal_id` / `auth_scope`) fire **once
per replay batch** rather than per record — most exports lack these
columns and per-record warnings would drown out everything else.

## Writing a new replayer

For vendors not covered in v0.1.0 (Weave, Helicone, custom in-house
formats), subclass `ReplayAdapterBase`:

```python
from collections.abc import Iterable, Mapping
from typing import Any, ClassVar

from sahajiva.safety_toolkit.adapters.replay import ReplayAdapterBase
from sahajiva.safety_toolkit.core import TraceEvent


class MyVendorReplayer(ReplayAdapterBase):
    vendor_namespace: ClassVar[str] = "my_vendor"

    _FIELD_MAPPING = {
        "trace_id": "session_id",
        "step": "turn_id",
        "role": "speaker",
        "text": "content",
    }

    def replay(self, source: Iterable[Mapping[str, Any]]) -> Iterable[TraceEvent]:
        for raw_record in source:
            yield self._to_trace_event(raw_record, field_mapping=self._FIELD_MAPPING)
```

The base helper handles vendor-key → standard-key mapping, extension-
namespace placement (`sahajiva.safety_toolkit.<vendor_namespace>.<key>`),
lossy-field detection, and best-effort defaults for required-but-missing
schema fields (`principal_id`, `auth_scope`, `content_modality`,
`provenance_tag`).

## Public API

```python
from sahajiva.safety_toolkit.adapters.replay import (
    ReplayAdapterBase,
    SchemaDowngradeWarning,
    LangSmithReplayer,
    LangfuseReplayer,
    PhoenixReplayer,
    OTelGenAIReplayer,
)
```

| Symbol | Kind |
|---|---|
| `ReplayAdapterBase` | abstract base for every vendor replayer |
| `SchemaDowngradeWarning` | `UserWarning` subclass for lossy fields |
| `LangSmithReplayer` | LangSmith Run-tree replayer |
| `LangfuseReplayer` | Langfuse Trace + Observation replayer |
| `PhoenixReplayer` | Arize Phoenix / OpenInference span replayer |
| `OTelGenAIReplayer` | OpenTelemetry GenAI semantic-conventions replayer |

The set above is the v0.1.0 public API contract. Additive changes are
allowed in 0.x.y minors; removals require a major bump.

## Optional dependency licences

The `[phoenix]` extra installs `arize-phoenix` (Elastic License 2.0) and
`ldap3` (LGPL-3.0). The other extras and the default install do not. See [Optional dependencies and their licences](https://github.com/sahajiva/safety-toolkit#optional-dependencies-and-their-licences).

## License

Apache 2.0 — see [`LICENSE`](https://github.com/sahajiva/safety-toolkit/blob/main/packages/adapters-replay/LICENSE).

Contributions require [DCO](https://developercertificate.org) sign-off:
commit with `git commit -s`.

## Links

- Documentation: <https://github.com/sahajiva/safety-toolkit/tree/main/apps/docs-site/src/content/docs>
- Source code: <https://github.com/sahajiva/safety-toolkit>
- Issue tracker: <https://github.com/sahajiva/safety-toolkit/issues>
