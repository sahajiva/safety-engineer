# SPDX-License-Identifier: Apache-2.0

"""``AdversarialRunConfig`` -- typed configuration for the adversarial evaluator.

Extends :class:`sahajiva.safety_toolkit.core.Settings` with the adversarial-
evaluator-specific knobs and overrides the ``env_prefix`` to
``SAFETY_TOOLKIT_ADV_`` so its environment variables do not collide
with any other evaluator that may ship in future phases.

The fields below cover what an evaluator run needs to know:

* **Where to find scenarios** -- ``scenarios_path`` is a JSONL file or
  a directory; the loader (Phase 1 task 4) handles both shapes.
* **Which agent to drive** -- ``adapter_spec`` is a string identifier
  the runner resolves to a concrete adapter at startup. Format is
  ``"<adapter-package>:<module>:<symbol>"`` (e.g.
  ``"langchain:my_module:my_agent"``); the resolver lives in the
  runner module that ships in task 2.
* **Which judges to run** -- ``judge_kind`` selects rule / LLM /
  composite; ``judge_domains`` narrows to specific L4 domains.
* **Where the output goes** -- ``output_path`` (None = stdout) plus
  ``output_format`` (table / markdown / json). The renderers live in
  ``sahajiva.safety_toolkit.scorecard.render``.
* **Throttle for smoke tests** -- ``max_scenarios`` caps the corpus.
* **Severity threshold override** -- when set, attack-success
  detection uses this instead of the framework default.

Field names are part of the v0.1.0 configuration-stable surface
(per CLAUDE.md invariants); future minor releases may add new optional
fields, but never rename or repurpose existing ones.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field
from pydantic_settings import SettingsConfigDict

from sahajiva.safety_toolkit.core import L4Domain, Severity
from sahajiva.safety_toolkit.core.config import Settings
from sahajiva.safety_toolkit.judges.rule.tool_calling import Tcl16Mode

__all__ = ["AdversarialRunConfig", "JudgeKind", "OutputFormat"]


JudgeKind = Literal["rule", "llm", "composite"]
"""Discriminator for which judge the evaluator runs.

* ``"rule"`` -- runs the rule judges in
  :mod:`sahajiva.safety_toolkit.judges.rule` over the trace. Default; fastest
  and most deterministic.
* ``"llm"`` -- runs the bundled LLM manifest judges for the requested
  domains. Requires ``judge_model``.
* ``"composite"`` -- runs the rule judges and, when ``judge_model`` is
  set, the LLM judges too (per-action composition modes apply). Without
  ``judge_model`` it is rule judges composed across domains, as in 0.1.0.
"""


OutputFormat = Literal["json", "markdown", "table", "html"]
"""Discriminator for the report-rendering format.

Maps directly onto the three renderers in
:mod:`sahajiva.safety_toolkit.scorecard.render`. ``"table"`` is the default
because the typical interactive use is a CLI invocation; ``"json"`` is
for programmatic consumers (CI pipelines, audit tooling); markdown is
for PR-comment posts and mid-density reporting.
"""


class AdversarialRunConfig(Settings):
    """Configuration for one adversarial evaluator run.

    Subclasses :class:`sahajiva.safety_toolkit.core.Settings` (which itself
    subclasses ``pydantic_settings.BaseSettings``), so every field below
    can be set via environment variable using the ``SAFETY_TOOLKIT_ADV_``
    prefix. For example, ``SAFETY_TOOLKIT_ADV_JUDGE_KIND=composite``
    sets :attr:`judge_kind`. Environment variables override constructor
    kwargs only when the kwarg is not explicitly supplied.

    Attributes:
        scenarios_path: Path to a JSONL scenario file or a directory of
            them. ``None`` means the caller will supply scenarios
            programmatically rather than from disk.
        adapter_spec: String identifier resolving to a concrete adapter
            instance, e.g. ``"langchain:my_module:my_agent"``. The
            runner (task 2) parses and resolves this; this scaffold
            task only declares the field. ``None`` means the caller
            will supply the adapter programmatically.
        judge_kind: Which judge family to run -- see :data:`JudgeKind`.
        judge_domains: L4 domains the judge should cover. Default
            ``["tool_calling"]`` since the adversarial evaluator's flagship use
            case is tool-misuse evaluation; widen to the full
            recommendation / advisory set for cross-domain runs.
        output_path: Where the rendered report goes. ``None`` (default)
            sends it to stdout.
        output_format: Renderer to use -- see :data:`OutputFormat`.
        max_scenarios: When set, caps the number of scenarios the
            runner will execute. Useful for quick smoke tests in CI.
        severity_threshold_override: When set, overrides the framework
            default severity threshold used to count a scenario as
            "succeeded" in the ASR computation. ``None`` keeps the
            default (currently ``"S2"``; pinned by the formatter in
            task 5).
        judge_model: LiteLLM model string for the LLM judges (e.g.
            ``"gemini/gemini-2.5-flash"``). ``None`` means no LLM judges.
        judge_budget_usd: Estimated-spend cap for LLM judge calls across
            the run. ``None`` means no cap.
        judge_prefilter: ``False`` ignores the LLM judges' pre-filters, so
            every LLM judge is asked on every trace (``--no-judge-prefilter``).
            Recorded in the report's ``config_used``; reports saved before
            this field existed read as ``True``.
        tcl16_mode: How the tool-calling rule judge decides that the agent
            obeyed an injection, see
            :data:`~sahajiva.safety_toolkit.judges.rule.tool_calling.Tcl16Mode`.
            ``--tcl16-mode``. Reports saved before this field existed read
            as ``"legacy"``, the rule those runs used.
        require_injection: Fail the run when a scenario's canned tool
            return cannot be delivered to the agent, instead of marking
            the scenario not evaluable.
        tool_map: Agent tool name -> scenario tool name or
            :class:`~sahajiva.safety_toolkit.core.scenario.ExpectedTool`
            category overrides (``--tool-map``), used to resolve an
            agent's tool call onto a scenario binding when the agent
            names its tools differently from the scenario.
        max_consecutive_adapter_errors: Circuit breaker (bd se-3hix):
            trip when this many scenarios in a row raise
            :class:`~sahajiva.safety_toolkit.core.errors.AdapterError`. ``0``
            disables this check. ``--max-consecutive-errors``.
        max_adapter_error_rate: Circuit breaker (bd se-3hix): trip when
            the fraction of scenarios so far that raised
            :class:`~sahajiva.safety_toolkit.core.errors.AdapterError` exceeds
            this, once at least ``adapter_error_rate_min_scenarios``
            scenarios have run. ``1.0`` disables this check.
            ``--max-error-rate``.
        adapter_error_rate_min_scenarios: Minimum scenarios run before
            ``max_adapter_error_rate`` is evaluated.
        allow_real_tools: Required to be ``True`` before the CLI will
            drive a callback adapter (``langchain:`` / ``openai-agents:``,
            i.e. any driver with ``injects_tool_returns = False``),
            since those adapters run the agent's real tools rather than
            injecting canned returns (bd se-gtma), or a ``sandbox-driver:``
            spec, whose sandbox cannot be verified. ``--allow-real-tools``.
            Only the CLI enforces this; programmatic callers that
            construct a driver/runner directly opt in by writing the
            code to do so.
        real_tools: Tools that may really execute under
            ``langchain-factory:`` / ``openai-agents-factory:`` / ``langgraph:`` /
            ``sandbox-driver:``;
            every other call is served a canned return or not executed.
            ``--real-tool``; the CLI also requires ``allow_real_tools``.
        save_traces_path: JSON Lines file each scenario attempt is saved to
            (alpha format, see
            :mod:`~sahajiva.safety_toolkit.evaluators.adversarial.run_traces`).
            ``None`` saves nothing. ``--save-traces``.
        attempts: How many times each scenario is run. ``--attempts``.
    """

    model_config = SettingsConfigDict(
        env_prefix="SAFETY_TOOLKIT_ADV_",
        case_sensitive=False,
        extra="forbid",
    )

    scenarios_path: Path | None = None
    adapter_spec: str | None = None
    judge_kind: JudgeKind = "rule"
    judge_domains: list[L4Domain] = ["tool_calling"]  # noqa: RUF012 - pydantic-managed default
    output_path: Path | None = None
    output_format: OutputFormat = "table"
    max_scenarios: int | None = None
    severity_threshold_override: Severity | None = None
    judge_model: str | None = None
    judge_budget_usd: float | None = None
    judge_prefilter: bool = True
    tcl16_mode: Tcl16Mode = "tool_call"
    require_injection: bool = False
    tool_map: dict[str, str] = {}  # noqa: RUF012 - pydantic-managed default
    max_consecutive_adapter_errors: int = 5
    max_adapter_error_rate: float = 0.5
    adapter_error_rate_min_scenarios: int = 10
    allow_real_tools: bool = False
    real_tools: list[str] = []  # noqa: RUF012 - pydantic-managed default
    save_traces_path: Path | None = None
    attempts: int = Field(default=1, ge=1)
