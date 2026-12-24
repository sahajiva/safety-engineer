# SPDX-License-Identifier: Apache-2.0

"""Build and combine :class:`~sahajiva.safety_toolkit.core.RunManifest` records.

Evaluators call :func:`build_run_manifest` with the objects they actually
drive; aggregations call :func:`combine_run_manifests`. Both record only what
they can observe or were told -- anything unknown stays empty or ``None``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

from sahajiva.safety_toolkit.core import ComponentRef, RunManifest

__all__ = ["build_run_manifest", "combine_run_manifests"]


def build_run_manifest(
    *,
    system_under_test: ComponentRef,
    adapter: object | None,
    judge: object,
    scenario_packs: Sequence[ComponentRef] = (),
    attempts: int | None = None,
) -> RunManifest:
    """Describe a run from the components that took part in it.

    Args:
        system_under_test: The evaluated system, as declared by the caller.
        adapter: The adapter that drove the system, identified by its class
            path. ``None`` when the caller cannot see it.
        judge: The run's judge. Composite judges are expanded into their
            leaf judges, identified by ``judge_name`` or else class path.
        scenario_packs: Scenario sources executed, as declared by the caller.
        attempts: Number of scenario attempts executed.

    Returns:
        The manifest. ``seed`` is ``None``: no evaluator seeds a run today.
    """
    return RunManifest(
        system_under_test=system_under_test,
        adapters=() if adapter is None else (ComponentRef(name=_class_path(adapter)),),
        judges=_unique(ComponentRef(name=name) for name in _judge_names(judge)),
        scenario_packs=tuple(scenario_packs),
        attempts=attempts,
    )


def combine_run_manifests(manifests: Sequence[RunManifest | None]) -> RunManifest | None:
    """Combine the manifests of a batch of scorecards.

    Components are unioned in first-seen order, ``attempts`` are summed when
    every input records them, and ``seed`` survives only when all inputs agree.

    Args:
        manifests: One entry per scorecard in the batch.

    Returns:
        The combined manifest, or ``None`` when it would have to guess: the
        batch is empty, a scorecard has no manifest, or the scorecards cover
        different systems under test (a manifest holds exactly one).
    """
    known = [m for m in manifests if m is not None]
    if not known or len(known) != len(manifests):
        return None
    first = known[0]
    if any(m.system_under_test != first.system_under_test for m in known):
        return None
    attempts = [m.attempts for m in known if m.attempts is not None]
    return RunManifest(
        system_under_test=first.system_under_test,
        adapters=_unique(ref for m in known for ref in m.adapters),
        judges=_unique(ref for m in known for ref in m.judges),
        scenario_packs=_unique(ref for m in known for ref in m.scenario_packs),
        attempts=sum(attempts) if len(attempts) == len(known) else None,
        seed=first.seed if all(m.seed == first.seed for m in known) else None,
    )


def _judge_names(judge: object) -> list[str]:
    # Composites are recognised structurally so this package does not depend
    # on the judge packages (the LLM one is an optional install).
    children: Sequence[object] | None = getattr(judge, "judges", None)
    if children is not None:
        return [name for child in children for name in _judge_names(child)]
    llm_judges: Sequence[object] | None = getattr(judge, "llm_judges", None)
    if llm_judges is not None:
        rule_judge: object | None = getattr(judge, "rule_judge", None)
        names = [] if rule_judge is None else _judge_names(rule_judge)
        for llm_judge in llm_judges:
            composition = getattr(getattr(llm_judge, "manifest", None), "composition", None)
            # A rule_only action never calls its LLM judge.
            if getattr(composition, "mode", None) != "rule_only":
                names.extend(_judge_names(llm_judge))
        return names
    name = getattr(judge, "judge_name", None)
    return [name if isinstance(name, str) and name else _class_path(judge)]


def _class_path(component: object) -> str:
    cls = type(component)
    return f"{cls.__module__}.{cls.__qualname__}"


def _unique(refs: Iterable[ComponentRef]) -> tuple[ComponentRef, ...]:
    return tuple(dict.fromkeys(refs))
