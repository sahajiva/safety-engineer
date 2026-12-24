# safety-toolkit

Safety Toolkit: an open-source framework for evaluating LLM agents
for safety failures. You point it at a tool-calling, recommendation or advisory
agent, it runs scripted scenarios, and it reports what the agent did, with
severity, evidence and a stable taxonomy ID.

This distribution has no code of its own. It is the one command that installs a
working setup; the pieces live in the `sahajiva-safety-toolkit-*` packages.

Install from PyPI (see the
[quickstart](https://github.com/sahajiva/safety-toolkit/blob/main/apps/docs-site/src/content/docs/start/adversarial/quickstart.md)):

```bash
pip install sahajiva-safety-toolkit                 # evaluators, rule judges, scenario tooling, scorecard
pip install 'sahajiva-safety-toolkit[judges]'       # + LLM judges (litellm)
pip install 'sahajiva-safety-toolkit[adapters]'     # + LangChain, MCP server and replay adapters
pip install 'sahajiva-safety-toolkit[exporters]'    # + deepeval, Langfuse and OpenTelemetry exporters
pip install 'sahajiva-safety-toolkit[all]'          # all of the above
```

## What the base install contains

| Package | Why it is in the base |
|---|---|
| `sahajiva-safety-toolkit-evaluators-adversarial` | the `safety-toolkit eval adversarial` command |
| `sahajiva-safety-toolkit-evaluators-persona-driven` | `safety-toolkit eval persona-driven` |
| `sahajiva-safety-toolkit-core` | trace schema, taxonomy registry, protocols (through the evaluators) |
| `sahajiva-safety-toolkit-scenarios-tooling` | `safety-toolkit-scenarios validate` and the scenario format |
| `sahajiva-safety-toolkit-judges-rule` | rule judges, which need no model or network |
| `sahajiva-safety-toolkit-scorecard` | severity rollups and report renderers |
| `sahajiva-safety-toolkit-adapters-text` | the SDK adapter base, with no framework dependency |
| `sahajiva-safety-toolkit-scenario-simulators` | persona simulators |

LLM judges are an extra because they pull in `litellm` and need a model you
provide. The adapters extra installs the LangChain, MCP and replay packages;
framework and vendor SDKs beyond those stay behind each package's own extras.
`sahajiva-safety-toolkit-exporters-phoenix` is not part of the first release.

## License

Apache 2.0, see [LICENSE](https://github.com/sahajiva/safety-toolkit/blob/main/packages/safety-toolkit/LICENSE).
