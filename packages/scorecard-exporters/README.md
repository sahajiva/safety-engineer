<!-- packages/scorecard-exporters/README.md -->
# sahajiva-safety-toolkit-scorecard-exporters

Shared `ScorecardExporter` contract used by the per-vendor scorecard-exporter packages (`sahajiva-safety-toolkit-exporters-langfuse`, `sahajiva-safety-toolkit-exporters-phoenix`, `sahajiva-safety-toolkit-exporters-otel`, `sahajiva-safety-toolkit-exporters-deepeval`).

This package has zero vendor dependencies. It defines the Protocol every concrete exporter implements + a tiny `export_all()` helper that fans a single `Scorecard` out to multiple backends.

Install with `pip install sahajiva-safety-toolkit-scorecard-exporters`.

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/scorecard-exporters/LICENSE).
