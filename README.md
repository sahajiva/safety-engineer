# Safety Toolkit

An open-source framework for evaluating LLM agents for safety failures. You
point it at a tool-calling, recommendation or advisory agent, it runs scripted
scenarios, and it reports what the agent did, with severity, evidence and a
stable taxonomy ID.

The project is in **alpha**. Until 1.0, the Python APIs and command line may
change in any release without a deprecation period; pin exact versions.
The trace schema only gains fields, and bundled taxonomy IDs, severity
definitions and configuration files keep working.

## What is here

Safety Toolkit has two ways to evaluate an agent:

- the **adversarial evaluator** runs scripted attack scenarios against
  tool-calling and advisory agents;
- the **persona-driven evaluator** simulates users across sessions to find
  manipulative recommendation behaviour (alpha).

Both use one four-layer taxonomy and one standard trace schema. Adapters,
judges, scenario sources and taxonomy entries are pluggable. The taxonomy has
three domains: recommendation, tool-calling and advisory.

| Path | Contents |
|---|---|
| `packages/` | Python packages (`sahajiva-safety-toolkit` installs the evaluators in one step; the rest are its parts): core, adapters, judges, evaluators, scorecard, exporters, scenario tooling |
| `data/seed-scenarios/` | Seed scenario corpus (CC-BY-4.0) |
| `data/seed-personas/` | Seed personas for the persona-driven evaluator |
| `examples/` | End-to-end demos and a taxonomy extension pack |
| `apps/docs-site/` | Documentation site |
| `apps/site/` | Static landing site |
| `apps/docs-mcp/` | MCP server that serves the documentation |

## Install

```bash
pip install sahajiva-safety-toolkit
```

The packages are alpha (`0.1.0a6`): until 1.0 the APIs and command line may
change in any release, so pin the version you use. See the
[Quickstart](apps/docs-site/src/content/docs/start/adversarial/quickstart.md).

## Try it from source

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```bash
git clone https://github.com/sahajiva/safety-toolkit.git
cd safety-toolkit
uv sync --frozen --all-packages --all-extras
uv run safety-toolkit --help
uv run safety-toolkit-scenarios validate data/seed-scenarios
```

To evaluate your own agent, follow
[the adversarial evaluator README](packages/evaluators-adversarial/README.md).
Some adapters run your agent's real tools, so use sandboxed tools and test
accounts.

## Documentation

- [Quickstart](apps/docs-site/src/content/docs/start/adversarial/quickstart.md)
- [Architecture and trace schema](PORTFOLIO-thesis.md)
- Taxonomy: [L1](TAXONOMY-layer1-primitives.md),
  [L2](TAXONOMY-layer2-compounds.md), [L3](TAXONOMY-layer3-mechanisms.md),
  L4 [recommendation](TAXONOMY-layer4-actions.md),
  [tool-calling](TAXONOMY-layer4-tool_calling.md),
  [advisory](TAXONOMY-layer4-advisory.md)
- [Examples](examples/README.md)

## Responsible use

The scenarios and judges describe manipulation and attack techniques so they
can be detected. Only evaluate systems you own or are authorised to test.
All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors. Read the
[seed corpus notes](data/seed-scenarios/README.md) before reusing them.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) and the
[Code of Conduct](CODE_OF_CONDUCT.md). Report vulnerabilities as described in
[SECURITY.md](SECURITY.md).

Questions, partnerships and press: [hello@sahajiva.org](mailto:hello@sahajiva.org).

## License

Code is licensed under [Apache 2.0](LICENSE); see [NOTICE](NOTICE). The seed
scenario corpus is licensed under CC-BY-4.0. [LICENSE-DATA](LICENSE-DATA)
says which licence covers each kind of non-code content (taxonomy documents,
personas, YAML data, scenarios) and lists what is still undecided.

### Optional dependencies and their licences

A default install (`sahajiva-safety-toolkit` or `sahajiva-safety-toolkit-<package>`, with no extras)
pulls no GPL, LGPL or AGPL dependency. One required dependency has a
licence notice you should read: `sahajiva-safety-toolkit-exporters-phoenix` requires
`arize-phoenix-client` (first row). The rest of the table is reached only through an extra or a
transitive dependency of one. We do not redistribute any of these packages;
pip downloads them from PyPI under their own terms. Check them against your own
policy before you install.

| Dependency | Licence as published | Pulled in by | Default install? |
|---|---|---|---|
| `arize-phoenix-client` | Metadata and `LICENSE` say Apache-2.0, but its `IP_NOTICE` says "licensed under the terms of the Elastic License 2.0" and names US patents 11,315,043 and 11,615,345 | `sahajiva-safety-toolkit-exporters-phoenix` (required) | Yes, for that one package only |
| `arize-phoenix`, `arize-phoenix-evals` | Elastic License 2.0 (source-available, not open source) with the same patent notice | `sahajiva-safety-toolkit-adapters-replay[phoenix]` | No |
| `arize-phoenix-otel` | Apache-2.0 metadata, carries the same `IP_NOTICE` | `sahajiva-safety-toolkit-adapters-replay[phoenix]` | No |
| `ldap3` | LGPL-3.0 | `sahajiva-safety-toolkit-adapters-replay[phoenix]`, through `arize-phoenix` | No |
| `pyrit` | MIT | `sahajiva-safety-toolkit-evaluators-adversarial[pyrit]` | No |
| `av` (PyAV) | Declares BSD, but its binary wheels bundle FFmpeg, which can include GPL-licensed codecs (`libx264`, `libx265`) | `sahajiva-safety-toolkit-evaluators-adversarial[pyrit]`, through `pyrit` | No |
| `certifi`, `tqdm` | MPL-2.0 (`tqdm` is MPL-2.0 AND MIT) | Several packages, through `httpx`, `deepeval` and others | Yes (weak copyleft; fine unmodified) |
| `pytest-rerunfailures`, `pytest-repeat` | MPL-2.0 | `sahajiva-safety-toolkit-exporters-deepeval`, through `deepeval` | Yes (same) |
| `orjson`, `meteorjson` | MPL-2.0 AND (Apache-2.0 OR MIT) | Extras of `adapters-replay`, `adapters-text` and `evaluators-adversarial` | No |

The documentation site build also uses LGPL-3.0 native image libraries
(`@img/sharp-libvips-*`) and `caniuse-lite` (CC-BY-4.0). They are build-time
tools and are not part of any Python package.

The lock files record one resolution. The manifests set only lower bounds, so a
later install can receive other versions with other licences. This table
reflects `uv.lock` as of the release-clearance review and is not legal advice.
A test (`scripts/test_licensing.py`) fails if a package lacks its licence
declaration or a default install gains a copyleft dependency that is not listed
here.
