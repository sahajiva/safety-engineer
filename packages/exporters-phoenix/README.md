# sahajiva-safety-toolkit-exporters-phoenix

> **Not in the first release.** This package is held back from the first PyPI release (decided 2026-12-23) because its required dependency `arize-phoenix-client` states Apache-2.0 but ships an IP notice for Elastic License 2.0 and two patents. It is usable from a source checkout; see the licence table in the main README.

Exports `safety-toolkit` scorecards into Phoenix (Arize) for visualization, comparison, and continuous monitoring.

## Install

**Not published to PyPI.** Install from a clone of the repository:

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
```

This package is not published, so there is no `pip install` command for it.

This pulls `arize-phoenix-client>=2.7` as a hard dependency.

## Usage

```python
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.exporters.phoenix import PhoenixExporter

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(open("run.json").read())
exporter = PhoenixExporter(endpoint="http://localhost:6006")
trace_events = []  # optional: the run's TraceEvents
result = exporter.export(scorecard, traces=trace_events)
print(f"exported {result.exported_count} detections to {result.vendor}")
```

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## Dependency licence notice

`arize-phoenix-client` declares Apache-2.0, but its `IP_NOTICE` file also says
the software is licensed under the Elastic License 2.0 and names two patents.
Read it before you depend on this package. See [Optional dependencies and their licences](https://github.com/sahajiva/safety-toolkit#optional-dependencies-and-their-licences).

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/exporters-phoenix/LICENSE).
