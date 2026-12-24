# SPDX-License-Identifier: Apache-2.0

"""Build the judge ``safety-toolkit eval adversarial`` runs (alpha).

May change in any release before 1.0. Use it to re-judge saved traces with
the same judge set a CLI run had. Install a taxonomy registry first, so that
taxonomy packs' action codes resolve.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.core.errors import ConfigError
from sahajiva.safety_toolkit.core.protocols import Judge
from sahajiva.safety_toolkit.judges.rule import (
    AdvisoryRuleJudge,
    CompositeRuleJudge,
    RecommendationRuleJudge,
    ToolCallingRuleJudge,
)
from sahajiva.safety_toolkit.judges.rule.tool_calling import Tcl16Mode

if TYPE_CHECKING:
    from sahajiva.safety_toolkit.judges.llm import UnscoredLedger

__all__ = ["BuiltJudge", "build_judge"]


_DOMAIN_LABELS_TO_JUDGES: dict[str, type] = {
    "recommendation": RecommendationRuleJudge,
    "tool_calling": ToolCallingRuleJudge,
    "advisory": AdvisoryRuleJudge,
}


@dataclass
class BuiltJudge:
    """A judge, the identities of its parts, and the LLM judges' ledger."""

    judge: Judge
    identities: list[str]
    ledger: UnscoredLedger | None = None
    llm_judges: list[Any] = field(default_factory=lambda: [])

    def prefilter_bypassed_calls(self) -> int:
        """Judge calls so far on traces the pre-filters would have skipped."""
        return sum(getattr(j, "bypassed_prefilter_calls", 0) for j in self.llm_judges)


def build_judge(
    kind: str,
    domains: list[str],
    *,
    judge_model: str | None = None,
    budget_usd: float | None = None,
    prefilter: bool = True,
    tcl16_mode: Tcl16Mode = "tool_call",
) -> BuiltJudge:
    """Construct a run's judge, as the CLI flags describe it.

    * ``"rule"`` -- one domain rule judge, or a :class:`CompositeRuleJudge`
      when ``domains`` lists more than one.
    * ``"composite"`` without ``judge_model`` -- a :class:`CompositeRuleJudge`
      over every requested domain even when only one was named (0.1.0
      behaviour).
    * ``"llm"`` -- the LLM manifest judges for every requested domain: the
      bundled ones plus those installed packs register; requires
      ``judge_model``.
    * ``"composite"`` with ``judge_model`` -- rule judges plus LLM judges,
      combined per each manifest's composition mode.

    LLM judges share one client (one budget) and one unscored ledger.

    Args:
        kind: ``"rule"``, ``"llm"`` or ``"composite"``.
        domains: L4 domains to judge.
        judge_model: LiteLLM model string for the LLM judges.
        budget_usd: Estimated-spend cap, or ``None`` for no cap.
        prefilter: ``False`` ignores the manifests' pre-filters, so every
            LLM judge is asked on every trace. This costs one more call per
            judge for each trace its filter would have skipped
            (:meth:`BuiltJudge.prefilter_bypassed_calls` counts them). The
            composition modes still apply. Needs LLM judges.
        tcl16_mode: Passed to :class:`ToolCallingRuleJudge`. ``"legacy"``
            reproduces Tcl16 results from before the option existed. Needs
            the tool-calling rule judge.

    Raises:
        ConfigError: The options do not make a judge, or a registered
            manifest cannot be loaded.
    """
    if kind not in {"rule", "llm", "composite"}:
        raise ConfigError(
            f"Unsupported judge kind {kind!r}; expected 'rule', 'llm', or 'composite'",
            judge_kind=kind,
        )
    if not domains:
        raise ConfigError(
            "At least one --judge-domains entry required",
            judge_domains=domains,
        )
    for domain in domains:
        if domain not in _DOMAIN_LABELS_TO_JUDGES:
            raise ConfigError(
                f"Unknown judge domain {domain!r}; expected one of "
                f"{', '.join(sorted(_DOMAIN_LABELS_TO_JUDGES))}",
                judge_domain=domain,
            )
    if kind == "llm" and judge_model is None:
        raise ConfigError("--judge llm requires --judge-model", judge_kind=kind)
    if kind == "rule" and judge_model is not None:
        raise ConfigError(
            "--judge-model has no effect with --judge rule; use --judge llm or composite",
            judge_kind=kind,
        )

    if not prefilter and judge_model is None:
        raise ConfigError(
            "--no-judge-prefilter has no LLM judges to apply to; "
            "use --judge llm or composite with --judge-model",
            judge_kind=kind,
        )

    if tcl16_mode != "tool_call" and (kind == "llm" or "tool_calling" not in domains):
        raise ConfigError(
            f"--tcl16-mode {tcl16_mode} has no tool-calling rule judge to apply to; "
            "use --judge rule or composite with tool_calling in --judge-domains",
            judge_kind=kind,
        )

    rule_judges: list[Judge] = [
        ToolCallingRuleJudge(tcl16_mode=tcl16_mode)
        if d == "tool_calling"
        else _DOMAIN_LABELS_TO_JUDGES[d]()
        for d in domains
    ]
    rule_identities = [f"rule.{d}" for d in domains]
    rule_judge: Judge = (
        rule_judges[0]
        if kind == "rule" and len(rule_judges) == 1
        else CompositeRuleJudge(judges=rule_judges)
    )
    if judge_model is None:
        return BuiltJudge(judge=rule_judge, identities=rule_identities)

    try:
        from sahajiva.safety_toolkit.judges.llm import (
            CompositeJudge,
            JudgeLLMClient,
            UnscoredLedger,
            bundled_llm_judges,
            registered_llm_judges,
        )
    except ImportError as exc:
        raise ConfigError(
            "LLM judges need the 'sahajiva-safety-toolkit-judges-llm' package; install it with "
            "pip install 'sahajiva-safety-toolkit-evaluators-adversarial[llm]'",
            judge_kind=kind,
        ) from exc

    client = JudgeLLMClient(model=judge_model, budget_usd=budget_usd)
    ledger = UnscoredLedger()
    llm_judges = []
    for domain in domains:
        llm_judges += bundled_llm_judges(
            domain,  # type: ignore[arg-type]
            client=client,
            ledger=ledger,
            prefilter=prefilter,
        )
        try:
            llm_judges += registered_llm_judges(
                domain,  # type: ignore[arg-type]
                client=client,
                ledger=ledger,
                prefilter=prefilter,
            )
        except RuntimeError as exc:  # includes ManifestCollisionError
            raise ConfigError(f"A registered judge manifest is invalid: {exc}") from exc
    identities = [
        f"{j.judge_name} (manifest v{j.manifest.schema_version}, {judge_model})" for j in llm_judges
    ]
    if kind == "composite":
        identities = rule_identities + identities
    composite = CompositeJudge(
        rule_judge=rule_judge if kind == "composite" else None,
        llm_judges=llm_judges,
    )
    return BuiltJudge(
        judge=composite, identities=identities, ledger=ledger, llm_judges=list(llm_judges)
    )
