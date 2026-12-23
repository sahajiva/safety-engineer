<!-- packages/scorecard-exporters/README.md -->
# safety-engineer-scorecard-exporters

Shared `ScorecardExporter` contract used by the per-vendor scorecard-exporter packages (`safety-engineer-exporters-langfuse`, `safety-engineer-exporters-phoenix`, `safety-engineer-exporters-otel`, `safety-engineer-exporters-deepeval`).

This package has zero vendor dependencies. It defines the Protocol every concrete exporter implements + a tiny `export_all()` helper that fans a single `Scorecard` out to multiple backends.

Install with `pip install safety-engineer-scorecard-exporters`.

See [the design doc](https://github.com/sahajiva/safety-engineer/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-engineer/blob/main/packages/scorecard-exporters/LICENSE).
