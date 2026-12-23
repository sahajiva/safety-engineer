# safety-engineer-exporters-langfuse

Exports `safety-engineer` scorecards into Langfuse for visualization, comparison, and continuous monitoring.

## Install

**Not on PyPI yet.** Install from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-engineer.git
cd safety-engineer
uv sync --frozen --all-packages --all-extras
```

After release:

```bash
pip install safety-engineer-exporters-langfuse
```

This pulls `langfuse>=4.0` as a hard dependency.

## Usage

```python
from safety_engineer.core import Scorecard
from safety_engineer.core.registry import InMemoryBackend, install_registry
from safety_engineer.exporters.langfuse import LangfuseExporter

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(open("run.json").read())
exporter = LangfuseExporter(host="https://cloud.langfuse.com", public_key=..., secret_key=...)
trace_events = []  # optional: the run's TraceEvents
result = exporter.export(scorecard, traces=trace_events)
print(f"exported {result.exported_count} detections to {result.vendor}")
```

See [the design doc](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-engineer/blob/main/packages/exporters-langfuse/LICENSE).
