# safety-engineer

Safety Engineer by Sahajiva: an open-source framework for evaluating LLM agents
for safety failures. You point it at a tool-calling, recommendation or advisory
agent, it runs scripted scenarios, and it reports what the agent did, with
severity, evidence and a stable taxonomy ID.

This distribution has no code of its own. It is the one command that installs a
working setup; the pieces live in the `safety-engineer-*` packages.

Not on PyPI yet; install from a source checkout (see the
[quickstart](https://github.com/sahajiva/safety-engineer/blob/main/apps/docs-site/src/content/docs/quickstart.md)).
Once published:

```bash
pip install safety-engineer                 # evaluators, rule judges, scenario tooling, scorecard
pip install 'safety-engineer[judges]'       # + LLM judges (litellm)
pip install 'safety-engineer[adapters]'     # + LangChain, MCP server and replay adapters
pip install 'safety-engineer[exporters]'    # + deepeval, Langfuse and OpenTelemetry exporters
pip install 'safety-engineer[all]'          # all of the above
```

## What the base install contains

| Package | Why it is in the base |
|---|---|
| `safety-engineer-evaluators-adversarial` | the `safety-engineer eval adversarial` command |
| `safety-engineer-evaluators-persona-driven` | `safety-engineer eval persona-driven` |
| `safety-engineer-core` | trace schema, taxonomy registry, protocols (through the evaluators) |
| `safety-engineer-scenarios-tooling` | `safety-engineer-scenarios validate` and the scenario format |
| `safety-engineer-judges-rule` | rule judges, which need no model or network |
| `safety-engineer-scorecard` | severity rollups and report renderers |
| `safety-engineer-adapters-text` | the SDK adapter base, with no framework dependency |
| `safety-engineer-scenario-simulators` | persona simulators |

LLM judges are an extra because they pull in `litellm` and need a model you
provide. The adapters extra installs the LangChain, MCP and replay packages;
framework and vendor SDKs beyond those stay behind each package's own extras.
`safety-engineer-exporters-phoenix` is not part of the first release.

## License

Apache 2.0, see [LICENSE](https://github.com/sahajiva/safety-engineer/blob/main/packages/safety-engineer/LICENSE).
