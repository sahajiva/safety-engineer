# sahajiva-safety-toolkit-exporters-otel

Exports `safety-toolkit` scorecards as OpenTelemetry spans + GenAI evaluation
events. Vendor-neutral: any OTel-compatible viewer (Jaeger, Honeycomb, Grafana
Tempo, Datadog APM, etc.) renders the result.

## Install

```bash
pip install sahajiva-safety-toolkit-exporters-otel
```

This pulls `opentelemetry-api` as a hard dependency. You also need an OTel
SDK (`opentelemetry-sdk`) configured with a TracerProvider + exporter in your
application to actually ship spans to a backend.

### From source

For contributors, from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

## Usage

```python
from opentelemetry import trace
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.exporters.otel import OTelExporter

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(open("run.json").read())
trace_events = []  # optional: the run's TraceEvents
tracer = trace.get_tracer("my-app")
exporter = OTelExporter(tracer=tracer)
result = exporter.export(scorecard, traces=trace_events)
print(f"exported {result.exported_count} detections to {result.vendor}")
```

Each session becomes one parent span. Each `TraceEvent` becomes a child span on
that parent. Each `Detection` becomes a span event on the parent span carrying
`gen_ai.evaluation.score` / `gen_ai.evaluation.label` (per the
[OTel GenAI semantic conventions](https://opentelemetry.io/docs/specs/semconv/gen-ai/))
plus `sahajiva.safety_toolkit.*` extension attributes for the L1-L3 taxonomy chain.

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md)
for context.

## License

Apache 2.0 -- see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/exporters-otel/LICENSE).
