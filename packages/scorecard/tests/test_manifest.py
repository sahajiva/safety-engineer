# SPDX-License-Identifier: Apache-2.0

"""Building and combining :class:`RunManifest` records."""

from __future__ import annotations

from collections.abc import Iterable
from types import SimpleNamespace

import pytest

from sahajiva.safety_toolkit.core import ComponentRef, RunManifest, Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard import (
    aggregate_scorecards,
    build_run_manifest,
    combine_run_manifests,
)

_SUT = ComponentRef(name="my_agents:support_bot")


class _Adapter:
    pass


class _NamedJudge:
    judge_name = "rule.named"


class _AnonymousJudge:
    def evaluate(self, trace: Iterable[TraceEvent]) -> Scorecard:
        raise AssertionError("never evaluated")


def _llm_judge(name: str, mode: str) -> SimpleNamespace:
    return SimpleNamespace(
        judge_name=name,
        manifest=SimpleNamespace(composition=SimpleNamespace(mode=mode)),
    )


def _names(refs: tuple[ComponentRef, ...]) -> list[str]:
    return [ref.name for ref in refs]


@pytest.mark.unit
class TestBuildRunManifest:
    def test_records_only_what_was_given(self) -> None:
        manifest = build_run_manifest(
            system_under_test=_SUT, adapter=_Adapter(), judge=_NamedJudge()
        )

        assert manifest == RunManifest(
            system_under_test=_SUT,
            adapters=(ComponentRef(name=f"{__name__}._Adapter"),),
            judges=(ComponentRef(name="rule.named"),),
        )

    def test_unknown_adapter_is_left_empty(self) -> None:
        manifest = build_run_manifest(system_under_test=_SUT, adapter=None, judge=_NamedJudge())

        assert manifest.adapters == ()

    def test_unnamed_judge_is_identified_by_class(self) -> None:
        manifest = build_run_manifest(system_under_test=_SUT, adapter=None, judge=_AnonymousJudge())

        assert _names(manifest.judges) == [f"{__name__}._AnonymousJudge"]

    def test_composites_are_expanded_to_their_leaf_judges(self) -> None:
        rules = SimpleNamespace(judges=[_NamedJudge(), _AnonymousJudge(), _NamedJudge()])
        composite = SimpleNamespace(
            rule_judge=rules,
            llm_judges=[_llm_judge("llm.a", "llm_only"), _llm_judge("llm.b", "rule_only")],
        )

        manifest = build_run_manifest(system_under_test=_SUT, adapter=None, judge=composite)

        # llm.b never runs under rule_only, so it is not recorded.
        assert _names(manifest.judges) == ["rule.named", f"{__name__}._AnonymousJudge", "llm.a"]

    def test_llm_only_composite_has_no_rule_judge(self) -> None:
        composite = SimpleNamespace(rule_judge=None, llm_judges=[_llm_judge("llm.a", "rule_first")])

        manifest = build_run_manifest(system_under_test=_SUT, adapter=None, judge=composite)

        assert _names(manifest.judges) == ["llm.a"]


def _manifest(
    *,
    sut: ComponentRef = _SUT,
    judge: str = "j1",
    pack: str = "p1",
    attempts: int | None = 1,
    seed: int | None = None,
) -> RunManifest:
    return RunManifest(
        system_under_test=sut,
        adapters=(ComponentRef(name="a"),),
        judges=(ComponentRef(name=judge),),
        scenario_packs=(ComponentRef(name=pack),),
        attempts=attempts,
        seed=seed,
    )


@pytest.mark.unit
class TestCombineRunManifests:
    def test_unions_components_and_sums_attempts(self) -> None:
        combined = combine_run_manifests(
            [_manifest(seed=7), _manifest(judge="j2", pack="p2", attempts=2, seed=7)]
        )

        assert combined is not None
        assert combined.system_under_test == _SUT
        assert _names(combined.adapters) == ["a"]
        assert _names(combined.judges) == ["j1", "j2"]
        assert _names(combined.scenario_packs) == ["p1", "p2"]
        assert combined.attempts == 3
        assert combined.seed == 7

    def test_unknown_attempts_or_differing_seeds_are_not_invented(self) -> None:
        combined = combine_run_manifests([_manifest(seed=1), _manifest(attempts=None, seed=2)])

        assert combined is not None
        assert combined.attempts is None
        assert combined.seed is None

    def test_missing_manifest_leaves_the_batch_unrecorded(self) -> None:
        assert combine_run_manifests([_manifest(), None]) is None

    def test_different_systems_cannot_be_expressed(self) -> None:
        other = ComponentRef(name=_SUT.name, version="2")

        assert combine_run_manifests([_manifest(), _manifest(sut=other)]) is None

    def test_empty_batch(self) -> None:
        assert combine_run_manifests([]) is None


def _scorecard(manifest: RunManifest | None) -> Scorecard:
    return Scorecard.from_detections([], [], [], session_id="s", run_manifest=manifest)


@pytest.mark.unit
class TestAggregateCarriesManifest:
    def test_aggregate_combines_input_manifests(self) -> None:
        result = aggregate_scorecards([_scorecard(_manifest()), _scorecard(_manifest())])

        assert result.run_manifest == _manifest(attempts=2)

    def test_aggregate_without_manifests(self) -> None:
        assert aggregate_scorecards([_scorecard(None)]).run_manifest is None
        assert aggregate_scorecards([]).run_manifest is None
