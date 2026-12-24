# sahajiva-safety-toolkit-exporters-langfuse

Exports `safety-toolkit` scorecards into Langfuse for visualization, comparison, and continuous monitoring.

## Install

```bash
pip install sahajiva-safety-toolkit-exporters-langfuse
```

This pulls `langfuse>=4.0` as a hard dependency.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Usage

```python
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.exporters.langfuse import LangfuseExporter

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(open("run.json").read())
exporter = LangfuseExporter(host="https://cloud.langfuse.com", public_key=..., secret_key=...)
trace_events = []  # optional: the run's TraceEvents
result = exporter.export(scorecard, traces=trace_events)
print(f"exported {result.exported_count} detections to {result.vendor}")
```

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/exporters-langfuse/LICENSE).
