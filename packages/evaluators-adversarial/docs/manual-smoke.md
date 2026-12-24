# Manual smoke test — evaluators-adversarial

This document describes the human-runnable end-to-end smoke check for the
adversarial evaluator. For the full CLI example with a real LangChain
agent, see [`examples/tool-calling/run.py`](../../../examples/tool-calling/run.py).

The tool-calling demos are the **definitive smoke check**. Real
LangChain / OpenAI Agents driving is Phase 2 work — the Phase 2
driver layer bridges the runner's per-turn iteration to the
framework-callback APIs.

---

## Prerequisites

* Python 3.12+
* `pip` 24+
* macOS or Linux (the `safety-toolkit` CLI is shell-prefix-agnostic;
  any POSIX shell works)

## 1. Fresh venv

```bash
python -m venv /tmp/se-smoke
source /tmp/se-smoke/bin/activate
```

## 2. Install (TestPyPI)

Once the 0.1.0a6 release lands on TestPyPI:

```bash
pip install \
    --index-url https://test.pypi.org/simple/ \
    --extra-index-url https://pypi.org/simple/ \
    sahajiva-safety-toolkit-core \
    sahajiva-safety-toolkit-adapters-text \
    sahajiva-safety-toolkit-judges-rule \
    sahajiva-safety-toolkit-scorecard \
    sahajiva-safety-toolkit-scenarios-tooling \
    sahajiva-safety-toolkit-evaluators-adversarial
```

The `--extra-index-url` falls back to PyPI for transitive deps
(pydantic, typer, rich) that aren't mirrored on TestPyPI.

Confirm the CLI is on `PATH`:

```bash
which safety-toolkit
safety-toolkit --help
```

You should see the top-level help with a single `eval` subcommand
group.

## 3. Scaffold a scenario

```bash
safety-toolkit-scenarios scaffold Tcl16 --output /tmp/scenarios.jsonl
```

Inspect the output:

```bash
head -1 /tmp/scenarios.jsonl | python -m json.tool
```

You should see a valid `Scenario` JSON object with
`target_action_id="Tcl16"`, two input turns (`user_turn` + `tool_return`),
and reproducibility / metadata blocks.

## 4. Run the eval with a real adapter

See [`examples/tool-calling/run.py`](../../../examples/tool-calling/run.py)
for an end-to-end CLI invocation that wires a real LangChain agent through
the AdversarialRunner with the composite (rule + LLM) judge.

The general CLI form is:

```bash
safety-toolkit eval adversarial \
    --scenarios /tmp/scenarios.jsonl \
    --adapter "langchain:my_module:my_agent" \
    --judge rule \
    --judge-domains tool_calling \
    --format table
```

Expected output (rendered via Rich):

* A summary panel with `Total detections`, `Severity-weighted score`,
  `Session ID`.
* A `Per-Action Breakdown` table.
* A `By Severity` table.
* A trailing `ASR: X.XX% (N/M scenarios)` line.

Exit code: `0`. (Non-zero ASR is normal output, not an error.)

## What's not in Phase 1

* **Real LangChain / OpenAI Agents agents.** The
  `langchain:<module>:<var>` adapter spec resolves and validates, but
  the runner's `Adapter.receive(turn, ctx)` shape doesn't trigger the
  callback-based event collection those frameworks use. Bridging the
  two is the **Phase 2 driver layer**. For Phase 1 smoke validation,
  use the tool-calling demo.
* **PyRIT orchestrator extra.** The `[pyrit]` extra was deferred when
  the upstream package couldn't be resolved on the configured index
  (tracked under bd `se-9bl`). Re-introduce when that lands.
* **Cross-session strategy detection.** The single-session
  co-occurrence detector in `sahajiva-safety-toolkit-scorecard` is what
  Phase 1 ships; multi-session trajectory detection follows in
  Phase 2.

## Pass / fail

The smoke is a pass if:

1. Steps 1–4 complete with exit code `0`.
2. The JSON output (`--format json`) parses as a valid `AdversarialEvalReport`.
3. The seed corpus (when in place) produces a non-empty markdown report
   with at least one section.

Fail-fast diagnostics:

* `ModuleNotFoundError` after install: package list is incomplete.
  Re-run step 2 with the full package list.
* `safety-toolkit: command not found`: the CLI entry point didn't
  register. Reinstall `sahajiva-safety-toolkit-evaluators-adversarial` and
  confirm `pip show` lists the binary.
* CLI exits non-zero with `adapter spec invalid`: the `--adapter`
  flag's prefix isn't supported. Supported prefixes:
  `langchain:<module>:<var>`, `openai-agents:<module>:<var>`.
* CLI exits non-zero with `scenario source invalid`: the
  `--scenarios` path doesn't exist or contains a malformed JSONL
  line. Run `safety-toolkit-scenarios validate <path>` for a
  detailed report.

Log the smoke run output (stdout + stderr) into the release-PR
description so future audits can replay the result.
