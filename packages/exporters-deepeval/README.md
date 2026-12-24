# sahajiva-safety-toolkit-exporters-deepeval

Exports `safety-toolkit` scorecards into deepeval for visualization, comparison, and continuous monitoring.

## Install

```bash
pip install sahajiva-safety-toolkit-exporters-deepeval
```

This pulls `deepeval` as a hard dependency.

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
from sahajiva.safety_toolkit.exporters.deepeval import DeepEvalExporter

# Saved results name taxonomy IDs, so install the registry before parsing.
install_registry(InMemoryBackend.from_bundled())

scorecard = Scorecard.model_validate_json(open("run.json").read())
exporter = DeepEvalExporter()
result = exporter.export(scorecard)
# result.details["test_run"] is a deepeval.test_run.TestRun
print(f"exported {result.exported_count} detections to {result.vendor}")
```

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/exporters-deepeval/LICENSE).
