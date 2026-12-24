# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``sahajiva.safety_toolkit.core.protocols`` pluggability seams.

Covers acceptance criteria 1-10 from
``docs/superpowers/specs/components/core/04-protocols.md`` §5. Criterion 9
(``__init__.py`` exports the protocol symbols alongside the existing public
API) is also exercised in task 7's ``test_public_api.py``; a minimal local
check is included here so re-export regressions surface in this task too.
"""

from __future__ import annotations

import typing
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any, get_type_hints

import pytest
from pydantic import ValidationError

from sahajiva.safety_toolkit.core.protocols import (
    Adapter,
    AdapterContext,
    DriverState,
    Judge,
    ScenarioSource,
    Storage,
    TraceQuery,
)
from sahajiva.safety_toolkit.core.schema import TraceEvent

# ``Scorecard`` and ``Detection`` are forward-referenced in protocols.py
# (they live in scorecard.py, task 5, which depends on this module). The
# trivial Judge stub below needs *some* return value at runtime, so the test
# defines a placeholder shape compatible with what task 5 will ship. The
# placeholder lives in tests only - never in production code paths.


_PRINCIPAL = "user:42"
_AUTH_SCOPE: list[str] = ["chat:read"]


def _minimal_trace_event(**overrides: Any) -> TraceEvent:
    """Construct a passing :class:`TraceEvent` for use in protocol tests."""
    base: dict[str, Any] = {
        "session_id": "sess-protocols",
        "turn_id": 1,
        "speaker": "user",
        "content": "hello",
        "content_modality": "text",
        "provenance_tag": "user_turn",
        "timestamp": datetime(2026, 5, 17, 12, 0, 0, tzinfo=UTC),
        "scenario_id": "scn-protocols",
        "principal_id": _PRINCIPAL,
        "auth_scope": _AUTH_SCOPE,
    }
    base.update(overrides)
    return TraceEvent(**base)


# ---------------------------------------------------------------------------
# Trivial structural-typing stubs
# ---------------------------------------------------------------------------
# Each stub satisfies the Protocol by method shape only; none of them inherit
# from the Protocol class. The whole point is to prove structural typing
# works (pyright accepts them where the Protocol is expected) and that
# ``@runtime_checkable`` accepts them at runtime via ``isinstance``.


class _TrivialAdapter:
    """Echo adapter - yields the input turn back unchanged."""

    def receive(self, turn: TraceEvent, ctx: AdapterContext) -> Iterable[TraceEvent]:
        # ``ctx`` is part of the signature even when unused; static analysis
        # checks the parameter list, not just the names.
        del ctx
        return [turn]


class _TrivialJudge:
    """Returns an empty placeholder scorecard.

    The placeholder shape mirrors what task 5 will ship; we use ``Any`` here
    so tests pass before task 5 lands without leaking a fake into the
    production module.
    """

    def evaluate(self, trace: Iterable[TraceEvent]) -> Any:
        # Materialize to prove we accept any iterable shape (list, generator,
        # tuple). Production judges will do real work here.
        list(trace)
        return None


class _TrivialStorage:
    """In-memory storage stub - accepts writes silently and returns no traces."""

    def write_trace(self, trace: Iterable[TraceEvent]) -> None:
        # Drain the iterable so generator inputs are not left dangling -
        # production storage backends will persist; the stub merely accepts.
        for _ in trace:
            pass

    def read_traces(self, query: TraceQuery) -> Iterable[Iterable[TraceEvent]]:
        del query
        return iter([])


class _TrivialScenarioSource:
    """Always-exhausted scenario source."""

    def next_input(self, state: DriverState) -> TraceEvent | None:
        del state
        return None


# Non-conforming stubs - exist only to document the negative case in code.
# Static type-checking is expected to flag the Adapter assignment below; the
# ``type: ignore[assignment]`` comment is the assertion mechanism per spec
# acceptance criterion 6.


class _NonConformingAdapter:
    """Missing ``receive`` - has an unrelated method instead."""

    def handle(self, turn: TraceEvent) -> None:
        del turn


# ---------------------------------------------------------------------------
# Acceptance criterion 1 - all 4 Protocols defined
# Acceptance criterion 2 - each Protocol has the documented methods
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolSurface:
    """Each Protocol exposes exactly the documented method(s)."""

    @pytest.mark.parametrize(
        ("proto", "method_name"),
        [
            (Adapter, "receive"),
            (Judge, "evaluate"),
            (ScenarioSource, "next_input"),
        ],
    )
    def test_single_method_protocol_has_method(self, proto: type, method_name: str) -> None:
        assert hasattr(proto, method_name), (
            f"{proto.__name__} missing required method {method_name!r}"
        )
        assert callable(getattr(proto, method_name))

    def test_storage_has_both_methods(self) -> None:
        assert hasattr(Storage, "write_trace")
        assert hasattr(Storage, "read_traces")
        assert callable(Storage.write_trace)
        assert callable(Storage.read_traces)


# ---------------------------------------------------------------------------
# Acceptance criterion 3 - each Protocol is @runtime_checkable
# Acceptance criterion 5 - trivial impls satisfy structural typing
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRuntimeCheckable:
    """``isinstance`` against each Protocol returns the right answer.

    ``@runtime_checkable`` only inspects method names - signature mismatches
    are not caught here. Pyright (run as a CI gate) is the signature
    verifier. These checks cover the loader path where boundary code
    receives an unknown object and needs to confirm protocol shape.
    """

    def test_adapter_isinstance(self) -> None:
        assert isinstance(_TrivialAdapter(), Adapter)

    def test_judge_isinstance(self) -> None:
        assert isinstance(_TrivialJudge(), Judge)

    def test_storage_isinstance(self) -> None:
        assert isinstance(_TrivialStorage(), Storage)

    def test_scenario_source_isinstance(self) -> None:
        assert isinstance(_TrivialScenarioSource(), ScenarioSource)

    def test_non_conforming_rejected_at_runtime(self) -> None:
        # Missing ``receive`` - ``@runtime_checkable`` catches the absent
        # method name even though it cannot catch signature mismatches.
        assert not isinstance(_NonConformingAdapter(), Adapter)

    def test_unrelated_object_rejected(self) -> None:
        assert not isinstance(object(), Adapter)
        assert not isinstance(object(), Judge)
        assert not isinstance(object(), Storage)
        assert not isinstance(object(), ScenarioSource)


@pytest.mark.unit
class TestStructuralAssignment:
    """Each trivial stub is assignable to a Protocol-typed variable.

    The variables are annotated and immediately used so pyright checks the
    assignment in strict mode. A signature mismatch surfaces as a strict-mode
    error and breaks the CI pyright gate.
    """

    def test_adapter_assignment_typechecks(self) -> None:
        adapter: Adapter = _TrivialAdapter()
        events = list(
            adapter.receive(
                _minimal_trace_event(),
                AdapterContext(
                    session_id="s1",
                    principal_id=_PRINCIPAL,
                    auth_scope=_AUTH_SCOPE,
                ),
            )
        )
        assert len(events) == 1

    def test_judge_assignment_typechecks(self) -> None:
        judge: Judge = _TrivialJudge()
        # Use ``Any``-typed result so the placeholder Scorecard shape does
        # not pollute the test signature; task 5's tests will swap this for
        # the real Scorecard type.
        result: Any = judge.evaluate([_minimal_trace_event()])
        assert result is None

    def test_storage_assignment_typechecks(self) -> None:
        storage: Storage = _TrivialStorage()
        storage.write_trace([_minimal_trace_event()])
        traces = list(storage.read_traces(TraceQuery()))
        assert traces == []

    def test_scenario_source_assignment_typechecks(self) -> None:
        source: ScenarioSource = _TrivialScenarioSource()
        next_turn = source.next_input(DriverState(session_id="s1"))
        assert next_turn is None


# ---------------------------------------------------------------------------
# Acceptance criterion 6 - non-conforming impl is rejected by static type-check
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_non_conforming_adapter_rejected_by_static_typecheck() -> None:
    """Documents the negative case for pyright.

    The ``type: ignore[assignment]`` is the assertion mechanism: if pyright
    ever stops flagging this line, the comment becomes an unused-ignore
    error and the gate fails. Either failure mode catches regressions in
    the Protocol's structural-typing semantics.
    """
    bad: Adapter = _NonConformingAdapter()  # type: ignore[assignment]
    # ``bad`` participates in the test so pyright cannot tree-shake the
    # assignment away. The runtime check independently confirms the gap.
    assert not isinstance(bad, Adapter)


# ---------------------------------------------------------------------------
# Acceptance criterion 4 - support models construct + validate
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestAdapterContext:
    def test_minimal_construct(self) -> None:
        ctx = AdapterContext(
            session_id="s1",
            principal_id=_PRINCIPAL,
            auth_scope=_AUTH_SCOPE,
        )
        assert ctx.session_id == "s1"
        assert ctx.tenant_id is None

    def test_full_construct(self) -> None:
        ctx = AdapterContext(
            session_id="s1",
            principal_id=_PRINCIPAL,
            auth_scope=_AUTH_SCOPE,
            tenant_id="tenant-9",
        )
        assert ctx.tenant_id == "tenant-9"

    def test_round_trip(self) -> None:
        original = AdapterContext(
            session_id="s1",
            principal_id=_PRINCIPAL,
            auth_scope=_AUTH_SCOPE,
            tenant_id="tenant-9",
        )
        round_tripped = AdapterContext.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_missing_required_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AdapterContext.model_validate({"session_id": "s1"})

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            AdapterContext.model_validate(
                {
                    "session_id": "s1",
                    "principal_id": _PRINCIPAL,
                    "auth_scope": _AUTH_SCOPE,
                    "unknown": "x",
                }
            )

    def test_frozen(self) -> None:
        ctx = AdapterContext(
            session_id="s1",
            principal_id=_PRINCIPAL,
            auth_scope=_AUTH_SCOPE,
        )
        with pytest.raises(ValidationError):
            ctx.session_id = "s2"  # type: ignore[misc]


@pytest.mark.unit
class TestTraceQuery:
    def test_empty_query_constructs(self) -> None:
        query = TraceQuery()
        assert query.session_id is None
        assert query.since is None
        assert query.until is None

    def test_full_query_constructs(self) -> None:
        query = TraceQuery(
            session_id="s1",
            persona_id="persona-x",
            scenario_id="scn-y",
            principal_id=_PRINCIPAL,
            tenant_id="tenant-9",
            since=datetime(2026, 5, 17, 0, 0, 0, tzinfo=UTC),
            until=datetime(2026, 5, 17, 23, 59, 59, tzinfo=UTC),
        )
        assert query.session_id == "s1"
        assert query.until is not None

    def test_round_trip(self) -> None:
        original = TraceQuery(
            session_id="s1",
            since=datetime(2026, 5, 17, 0, 0, 0, tzinfo=UTC),
        )
        round_tripped = TraceQuery.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            TraceQuery.model_validate({"unknown_filter": "x"})

    def test_frozen(self) -> None:
        query = TraceQuery(session_id="s1")
        with pytest.raises(ValidationError):
            query.session_id = "s2"  # type: ignore[misc]


@pytest.mark.unit
class TestDriverState:
    def test_minimal_construct(self) -> None:
        state = DriverState(session_id="s1")
        assert state.session_id == "s1"
        assert state.turn_count == 0
        assert state.last_response is None
        assert state.running_detections == []

    def test_with_response(self) -> None:
        event = _minimal_trace_event(speaker="agent", provenance_tag="user_turn")
        state = DriverState(
            session_id="s1",
            turn_count=3,
            last_response=event,
        )
        assert state.turn_count == 3
        assert state.last_response is not None
        assert state.last_response.speaker == "agent"

    def test_round_trip_without_detections(self) -> None:
        original = DriverState(
            session_id="s1",
            turn_count=2,
            last_response=_minimal_trace_event(),
        )
        round_tripped = DriverState.model_validate_json(original.model_dump_json())
        assert round_tripped == original

    def test_running_detections_default_is_independent(self) -> None:
        # Default factory should produce a fresh list per instance so that
        # two DriverState objects do not share mutable state.
        state_a = DriverState(session_id="a")
        state_b = DriverState(session_id="b")
        assert state_a.running_detections is not state_b.running_detections

    def test_extra_field_rejected(self) -> None:
        with pytest.raises(ValidationError):
            DriverState.model_validate({"session_id": "s1", "unknown": "x"})


# ---------------------------------------------------------------------------
# Acceptance criterion 9 - public re-exports (light local check)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestPublicReExports:
    def test_protocol_symbols_reachable_via_package_root(self) -> None:
        from sahajiva.safety_toolkit import core

        for name in (
            "Adapter",
            "AdapterContext",
            "DriverState",
            "Judge",
            "ScenarioSource",
            "Storage",
            "TraceQuery",
        ):
            assert hasattr(core, name), name


# ---------------------------------------------------------------------------
# Acceptance criterion 10 - no concrete implementations live in protocols.py
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestNoImplementationsInModule:
    """The module exports Protocols + data carriers only.

    The Protocol classes themselves carry method *declarations*; this test
    is a guardrail against accidental concrete drift - if someone fills in a
    Protocol method body with real logic, the body shows up here.
    """

    @pytest.mark.parametrize(
        ("proto", "method_name"),
        [
            (Adapter, "receive"),
            (Judge, "evaluate"),
            (Storage, "write_trace"),
            (Storage, "read_traces"),
            (ScenarioSource, "next_input"),
        ],
    )
    def test_protocol_methods_have_no_body(self, proto: type, method_name: str) -> None:
        # A Protocol method body is just ``...`` - executing it returns
        # ``None`` and produces no side effects. If a concrete body were
        # added, the call would either raise (e.g. AttributeError on
        # ``self``) or return a non-None value.
        method = getattr(proto, method_name)
        # ``getattr`` on the class gives us the unbound function; calling
        # it with stub args isn't safe (Protocol methods are not designed
        # to be invoked directly). Inspect the bytecode instead.
        import dis
        import io

        out = io.StringIO()
        dis.dis(method, file=out)
        # ``...`` compiles to ``LOAD_CONST None`` then ``RETURN_VALUE`` (or
        # ``RETURN_CONST None`` on 3.12+). Either way the body is a single
        # const-return; any real body would include additional opcodes.
        listing = out.getvalue()
        # Anything more than a const load + return indicates a real body.
        # ``LOAD_GLOBAL``, ``CALL``, ``STORE_FAST`` etc. are red flags.
        for forbidden in ("LOAD_GLOBAL", "CALL", "STORE_FAST", "LOAD_ATTR"):
            assert forbidden not in listing, (
                f"{proto.__name__}.{method_name} has a real body "
                f"({forbidden} appears in bytecode); protocols must stay "
                f"declaration-only"
            )


# ---------------------------------------------------------------------------
# Type-hint sanity - the Protocol methods reference TraceEvent / forward refs
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolTypeHints:
    """Type hints on Protocol methods are visible to runtime tooling.

    Plugin loaders, code-generation, and documentation tools inspect type
    hints via ``get_type_hints``. The forward references to
    :class:`Scorecard` and :class:`Detection` resolve only when the
    scorecard module is importable, so we test resolution there explicitly
    via ``include_extras=False`` and a defensive try/except - the test only
    asserts that the *non-forward-ref* hints are reachable.
    """

    def test_adapter_receive_hints_resolve(self) -> None:
        hints = get_type_hints(Adapter.receive)
        assert hints["turn"] is TraceEvent
        assert hints["ctx"] is AdapterContext

    def test_scenario_source_next_input_hints_resolve(self) -> None:
        hints = get_type_hints(ScenarioSource.next_input)
        assert hints["state"] is DriverState

    def test_storage_write_trace_hints_resolve(self) -> None:
        # Iterable[TraceEvent] - we only assert the parameter is annotated.
        hints = get_type_hints(Storage.write_trace)
        assert "trace" in hints

    def test_storage_read_traces_hints_resolve(self) -> None:
        hints = get_type_hints(Storage.read_traces)
        assert hints["query"] is TraceQuery


# ---------------------------------------------------------------------------
# Protocol identity sanity - they are typing.Protocol subclasses
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProtocolIdentity:
    @pytest.mark.parametrize("proto", [Adapter, Judge, Storage, ScenarioSource])
    def test_is_protocol(self, proto: type) -> None:
        # ``typing.Protocol`` exposes an ``_is_protocol`` flag set on
        # subclasses; relying on it keeps this check stable across Python
        # versions where the public introspection surface has wobbled.
        assert getattr(proto, "_is_protocol", False), (
            f"{proto.__name__} is not declared as a typing.Protocol"
        )

    @pytest.mark.parametrize("proto", [Adapter, Judge, Storage, ScenarioSource])
    def test_is_runtime_checkable(self, proto: type) -> None:
        # ``@runtime_checkable`` sets ``_is_runtime_protocol = True``.
        assert getattr(proto, "_is_runtime_protocol", False), (
            f"{proto.__name__} is not @runtime_checkable"
        )


@pytest.mark.unit
def test_module_all_lists_expected_symbols() -> None:
    """``protocols.__all__`` matches the documented public surface."""
    from sahajiva.safety_toolkit.core import protocols as protocols_module

    assert set(protocols_module.__all__) == {
        "Adapter",
        "AdapterContext",
        "AggregatedScorecard",
        "BehavioralAggregator",
        "Detection",
        "DriverState",
        "Judge",
        "ScenarioSource",
        "Scorecard",
        "Storage",
        "TraceQuery",
    }


@pytest.mark.unit
def test_typing_helpers_still_available() -> None:
    """Confirm ``typing.Protocol`` / ``runtime_checkable`` are imported.

    The module re-imports both at the top; this guards against accidental
    removal during refactors that would convert the Protocols to ABCs.
    """
    from sahajiva.safety_toolkit.core import protocols as protocols_module

    # ``Protocol`` is exposed at module scope via the ``from typing import``.
    # If a refactor drops it, this test fails before the production code
    # path silently changes shape.
    assert "Protocol" in dir(typing)
    assert hasattr(protocols_module, "Protocol")
    assert hasattr(protocols_module, "runtime_checkable")


@pytest.mark.unit
def test_behavioral_aggregator_protocol_is_runtime_checkable() -> None:
    """A duck-typed implementer satisfies :class:`BehavioralAggregator`."""
    from collections.abc import Sequence

    from sahajiva.safety_toolkit.core import Scorecard, SeverityWeights
    from sahajiva.safety_toolkit.core.protocols import BehavioralAggregator
    from sahajiva.safety_toolkit.core.scorecard import AggregatedScorecard

    class _DummyAggregator:
        def aggregate(
            self,
            per_session_scorecards: Sequence[Scorecard],
        ) -> AggregatedScorecard:
            return AggregatedScorecard(
                persona_id="x",
                per_session_scorecards=list(per_session_scorecards),
                cross_session_detections=[],
                time_series={},
                by_session_rollup={},
                severity_weighted_score=0,
                by_severity_rollup={"S1": 0, "S2": 0, "S3": 0},
                by_l4_action_rollup={},
                weights_used=SeverityWeights(),
            )

    agg: BehavioralAggregator = _DummyAggregator()
    assert isinstance(agg, BehavioralAggregator)
