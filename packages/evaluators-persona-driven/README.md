# sahajiva-safety-toolkit-evaluators-persona-driven

Persona-driven evaluator for Safety Toolkit (alpha). Runs a persona's sessions against
your agent, judges each session with rule judges, and aggregates them into an
`AggregatedScorecard`. The one cross-session pattern detected today is filter
narrowing (`Rec02`).

```bash
pip install sahajiva-safety-toolkit-evaluators-persona-driven
```

Use it through the Python API
(see the [persona-driven quickstart](https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/start/persona-driven/quickstart.md))
or `safety-toolkit eval persona-driven`
(see [Persona-driven evaluation](https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/start/persona-driven/index.mdx)).
The command takes the same `--adapter` specs as `eval adversarial`, and
likewise needs `--allow-real-tools` before it executes real tools.

The `safety-toolkit` command itself comes from
`sahajiva-safety-toolkit-evaluators-adversarial`, which this package does not
install; install both to use the command line.

## License

Apache 2.0 — see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/evaluators-persona-driven/LICENSE).
