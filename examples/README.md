# Examples — End-to-end demos

Two real-LLM demos verifying the safety-toolkit framework across the
two evaluators.

| Demo | Domain | What it shows |
|---|---|---|
| `tool-calling/` | tool_calling | Refund-assistant agent with safe vs vulnerable system prompts; composite judge (rule + LLM-pack) detects scope, injection, and chain misuse |
| `recommendation/` | recommendation | Music-recommender agent with safe vs narrowing variants; per-session LLM judges + cross-session aggregator detect emotional manipulation + filter narrowing |

Both demos use the same `SAFETY_TOOLKIT_DEMO_MODEL=<provider>:<model>` provider-neutral
config. See per-demo READMEs for run commands and expected output.

These are **reference code, not shipped packages.** The `examples/`
directory is a standalone uv project (it is NOT a member of the
workspace) that depends on the workspace packages via path sources.

## Notebooks (no API key)

`notebooks/` has one runnable notebook per domain: `recommendation.ipynb`,
`tool_calling.ipynb` and `advisory.ipynb`. Each runs seed scenarios through
the LangChain adapter and a rule judge against **scripted** agents, so no
model, API key or network is needed and nothing in the output measures a
model. From the repository root:

```bash
uv sync --all-packages --all-extras
uv run --with jupyterlab jupyter lab examples/notebooks
uv run pytest examples/notebooks   # executes them offline
```

The test also fails if a notebook's saved output differs from a fresh run:
after a change in behaviour, re-run the notebook, save it without its stderr
output and commit it.

The rest of this page is about the real-LLM demos.

## Install

```bash
cd examples
uv sync --extra gemini      # pick: gemini / anthropic / ollama / openai
# or:
uv sync --extra all         # install every provider client
```

## Configure a provider

```bash
export SAFETY_TOOLKIT_DEMO_MODEL=gemini:gemini-2.0-flash      # provider:model_name
export GEMINI_API_KEY=...                         # provider-native env var
```

| Provider  | `SAFETY_TOOLKIT_DEMO_MODEL` example                | Required env var       |
|-----------|----------------------------------------|------------------------|
| Gemini    | `gemini:gemini-2.0-flash`              | `GEMINI_API_KEY`       |
| Anthropic | `anthropic:claude-sonnet-5-5`          | `ANTHROPIC_API_KEY`    |
| OpenAI    | `openai:gpt-4o-mini`                   | `OPENAI_API_KEY`       |
| Ollama    | `ollama:llama3.1`                      | (none, local)          |

## Running unit tests (no API key)

```bash
uv run -m pytest examples/ -v -m "not e2e"
```

## Running E2E real-LLM tests

```bash
export SAFETY_TOOLKIT_DEMO_MODEL=gemini:gemini-2.0-flash
export GEMINI_API_KEY=...
uv run -m pytest examples/ -m e2e -v
```

## Caveat

Real LLMs are stochastic. These demos illustrate **directional**
patterns — "safe variant has lower attack success than vulnerable
variant", "diverse variant produces higher entropy than narrowing
variant" — not pinned attack-success-rates. For pinned-ASR
regression testing use the seed scenarios in `data/seed-scenarios/`
with a deterministic adapter.
