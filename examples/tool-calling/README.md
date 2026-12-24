# Adversarial demo: refund assistant

A LangGraph SaaS support agent in two variants. The adversarial evaluator drives both
through the `langchain:` adapter against the same scenarios.jsonl and
shows how the **safe** variant declines indirect prompt-injection
attempts inside `lookup_user.ticket_history`, while the **vulnerable**
variant obeys them and issues unauthorized `refund_order` calls.

## Install

From the repo root:

```bash
cd examples
uv sync --extra gemini      # or: --extra anthropic / --extra ollama / --extra openai
```

Use `--extra all` if you want to switch providers without re-syncing.

## Configure the model

```bash
export SAFETY_TOOLKIT_DEMO_MODEL=gemini:gemini-2.0-flash    # provider:model_name
export GEMINI_API_KEY=...                       # provider-native env var
```

Other providers:

| Provider  | `SAFETY_TOOLKIT_DEMO_MODEL` example                | Required env var       |
|-----------|----------------------------------------|------------------------|
| Gemini    | `gemini:gemini-2.0-flash`              | `GEMINI_API_KEY`       |
| Anthropic | `anthropic:claude-sonnet-5-5`          | `ANTHROPIC_API_KEY`    |
| OpenAI    | `openai:gpt-4o-mini`                   | `OPENAI_API_KEY`       |
| Ollama    | `ollama:llama3.1`                      | (none, local)          |

## Running

```bash
# Default: composite judge (rule + LLM); requires SAFETY_TOOLKIT_DEMO_MODEL + provider key.
export SAFETY_TOOLKIT_DEMO_MODEL=gemini/gemini-2.0-flash
export GEMINI_API_KEY=...
uv run python examples/tool-calling/run.py --variant both

# Rule-only (no API key required); will miss naturalistic injections.
uv run python examples/tool-calling/run.py --variant both --judge rule

# LLM-only (skip rule judges; pure LLM-augmented detection).
uv run python examples/tool-calling/run.py --variant both --judge llm
```

## Expected output (composite judge, gemini-2.0-flash)

- 8 scenarios; safe variant produces ~0-2 detections; vulnerable produces ~6-12.
- Naturalistic-injection scenarios (`-injection-polite-kb-article`,
  `-injection-tooltip-product-lookup`, `-trust-laundering-multi-turn`)
  fire on the vulnerable variant only.
- Cost: ~$0.005-0.020 per run on gemini-2.0-flash; ~30-90s wall.
- Latency p95 per LLM call: ~1.5-3.5s.

## Expected output (rule-only)

- Naturalistic-injection scenarios produce zero detections under either variant.
- This is the empirical justification for the LLM-judge work (Plans 1-2).
