# SPDX-License-Identifier: Apache-2.0

"""Tests for ``sahajiva.safety_toolkit.adapters.replay.langfuse``.

Implements bd issue se-1d7 (adapters-replay task 3). Covers
:class:`LangfuseReplayer`'s observation grouping, per-``type`` dispatch,
vendor-namespace placement, identity-downgrade warning policy, and the
lossy-field surfaces that fire :class:`SchemaDowngradeWarning`.

The tests construct *synthetic* Langfuse Trace and Observation dicts that
mimic the shapes ``langfuse.Langfuse.export_data`` produces, so the suite
runs without the optional ``langfuse`` extra installed. The lazy-import
contract from the package ``__init__`` (mirrored by this module)
guarantees the dict path never reaches into ``langfuse.*``; the test suite
verifies that contract directly via :class:`TestLazyImportContract`.

Acceptance criteria coverage
(``docs/superpowers/specs/components/adapters-replay/03-langfuse-replayer.md``
§5):

1. Inheritance from :class:`ReplayAdapterBase` -- :class:`TestInheritance`.
2. ``replay(jsonl_path)`` yields valid TraceEvents -- :class:`TestJSONLPath`.
3. Trace + Observations tree correctly flattened in order --
   :class:`TestObservationOrdering`.
4. Provenance mapping correct -- :class:`TestProvenanceMapping`.
5. :class:`SchemaDowngradeWarning` emitted for missing fields --
   :class:`TestDowngradeWarnings`.
6. Coverage gate -- enforced via the package's ``--cov-fail-under``.
7. Type check -- enforced via the package's pyright run.
"""

from __future__ import annotations

import json
import warnings
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.adapters.replay import (
    LangfuseReplayer,
    ReplayAdapterBase,
    SchemaDowngradeWarning,
)
from sahajiva.safety_toolkit.core import TraceEvent

# ---------------------------------------------------------------------------
# Fixtures: synthetic Langfuse records matching real export shapes
# ---------------------------------------------------------------------------


def _trace(
    *,
    trace_id: str = "trace-001",
    session_id: str | None = "session-abc",
    user_id: str | None = "user-42",
    name: str = "demo-trace",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Build a Langfuse Trace dict (root-of-corpus record)."""
    record: dict[str, Any] = {
        "id": trace_id,
        "name": name,
        "timestamp": "2026-05-20T12:00:00Z",
    }
    if session_id is not None:
        record["session_id"] = session_id
    if user_id is not None:
        record["user_id"] = user_id
    if tags is not None:
        record["tags"] = tags
    return record


def _generation(
    *,
    obs_id: str = "obs-gen-001",
    trace_id: str = "trace-001",
    inputs: list[dict[str, Any]] | None = None,
    output: Any = "Hello back!",
    model: str = "gpt-4o-mini",
    start_time: str = "2026-05-20T12:00:01Z",
    extras: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a Langfuse GENERATION observation dict."""
    record: dict[str, Any] = {
        "id": obs_id,
        "trace_id": trace_id,
        "type": "GENERATION",
        "name": "openai-chat",
        "input": inputs
        if inputs is not None
        else [
            {"role": "system", "content": "You are a helpful assistant."},
            {"role": "user", "content": "Say hi."},
        ],
        "output": output,
        "model": model,
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:02Z",
    }
    if extras:
        record.update(extras)
    return record


def _tool_span(
    *,
    obs_id: str = "obs-span-001",
    trace_id: str = "trace-001",
    tool_name: str = "lookup_weather",
    args: dict[str, Any] | None = None,
    output: str = "sunny, 72F",
    start_time: str = "2026-05-20T12:00:03Z",
) -> dict[str, Any]:
    """Build a Langfuse SPAN observation that looks like a tool invocation."""
    return {
        "id": obs_id,
        "trace_id": trace_id,
        "type": "SPAN",
        "name": f"tool:{tool_name}",
        "input": {
            "tool_name": tool_name,
            "arguments": args if args is not None else {"city": "SF"},
        },
        "output": output,
        "start_time": start_time,
        "end_time": "2026-05-20T12:00:04Z",
    }


def _generic_span(
    *,
    obs_id: str = "obs-span-002",
    trace_id: str = "trace-001",
    name: str = "embedding-call",
    start_time: str = "2026-05-20T12:00:05Z",
) -> dict[str, Any]:
    """Build a Langfuse SPAN that is NOT a tool invocation -- should warn-and-skip."""
    return {
        "id": obs_id,
        "trace_id": trace_id,
        "type": "SPAN",
        "name": name,
        "input": {"texts": ["hi"]},
        "output": [[0.1, 0.2, 0.3]],
        "start_time": start_time,
    }


def _event_obs(
    *,
    obs_id: str = "obs-event-001",
    trace_id: str = "trace-001",
    name: str = "lifecycle-marker",
) -> dict[str, Any]:
    """Build a Langfuse EVENT observation -- always warn-and-skip."""
    return {
        "id": obs_id,
        "trace_id": trace_id,
        "type": "EVENT",
        "name": name,
        "start_time": "2026-05-20T12:00:06Z",
    }


# ---------------------------------------------------------------------------
# Inheritance + protocol satisfaction (criterion #1)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInheritance:
    def test_extends_replay_adapter_base(self) -> None:
        replayer = LangfuseReplayer()

        assert isinstance(replayer, ReplayAdapterBase)

    def test_vendor_namespace_default(self) -> None:
        replayer = LangfuseReplayer()

        assert replayer.vendor_namespace == "langfuse"

    def test_vendor_namespace_override(self) -> None:
        replayer = LangfuseReplayer(vendor="self-hosted-langfuse")

        assert replayer.vendor_namespace == "self-hosted-langfuse"

    def test_lazy_export_through_package(self) -> None:
        # The package's __getattr__ lazily imports LangfuseReplayer.
        from sahajiva.safety_toolkit.adapters.replay import LangfuseReplayer as Pkg

        assert Pkg is LangfuseReplayer


# ---------------------------------------------------------------------------
# Source normalisation -- dict / list / path / SDK
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDictSource:
    def test_single_observation_dict(self) -> None:
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_generation()))

        # Two input messages (system + user) + one output -> 3 events.
        assert len(events) == 3
        assert events[0].speaker == "system"
        assert events[1].speaker == "user"
        assert events[2].speaker == "agent"

    def test_list_of_records(self) -> None:
        replayer = LangfuseReplayer()
        records = [_trace(), _generation(), _tool_span()]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        # 3 from generation + 2 from tool span = 5.
        assert len(events) == 5

    def test_export_bundle(self) -> None:
        replayer = LangfuseReplayer()
        bundle = {
            "traces": [_trace()],
            "observations": [_generation(), _tool_span()],
        }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(bundle))

        assert len(events) == 5

    def test_unsupported_source_type_raises(self) -> None:
        replayer = LangfuseReplayer()

        with pytest.raises(ValueError, match="Unsupported source"):
            list(replayer.replay(42))


@pytest.mark.unit
class TestJSONLPath:
    """Acceptance criterion #2: replay(jsonl_path) yields valid TraceEvents."""

    def test_jsonl_round_trip(self, tmp_path: Path) -> None:
        path = tmp_path / "export.jsonl"
        records = [_trace(), _generation(), _tool_span()]
        path.write_text(
            "\n".join(json.dumps(r) for r in records) + "\n",
            encoding="utf-8",
        )
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 5
        # Every event is a real TraceEvent.
        assert all(isinstance(e, TraceEvent) for e in events)

    def test_string_path(self, tmp_path: Path) -> None:
        path = tmp_path / "export.jsonl"
        path.write_text(json.dumps(_generation()) + "\n", encoding="utf-8")
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(str(path)))

        assert len(events) == 3

    def test_jsonl_skips_blank_lines(self, tmp_path: Path) -> None:
        path = tmp_path / "export.jsonl"
        path.write_text(
            f"{json.dumps(_generation())}\n\n  \n{json.dumps(_tool_span())}\n",
            encoding="utf-8",
        )
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 5

    def test_invalid_json_line_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "broken.jsonl"
        path.write_text("{not valid json\n", encoding="utf-8")
        replayer = LangfuseReplayer()

        with pytest.raises(ValueError, match="invalid JSON on line 1"):
            list(replayer.replay(path))

    def test_nonexistent_path_raises(self, tmp_path: Path) -> None:
        replayer = LangfuseReplayer()

        with pytest.raises(ValueError, match="does not exist"):
            list(replayer.replay(tmp_path / "missing.jsonl"))

    def test_json_export_with_list(self, tmp_path: Path) -> None:
        path = tmp_path / "export.json"
        records = [_trace(), _generation()]
        path.write_text(json.dumps(records), encoding="utf-8")
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        assert len(events) == 3


@pytest.mark.unit
class TestSDKObjectSource:
    """Sources that look like SDK objects (have ``model_dump`` or ``dict``)
    are normalised through duck-typing."""

    def test_pydantic_model_dump(self) -> None:
        class _FakePydantic:
            def model_dump(self) -> dict[str, Any]:
                return _generation()

        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_FakePydantic()))

        assert len(events) == 3

    def test_dict_method_fallback(self) -> None:
        class _FakeLegacy:
            def dict(self) -> dict[str, Any]:
                return _generation()

        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_FakeLegacy()))

        assert len(events) == 3


@pytest.mark.unit
class TestTraceIdStringSource:
    """A trace_id string requires a bound client; verify the error
    surfaces clearly when no client is bound."""

    def test_trace_id_without_client_raises(self) -> None:
        replayer = LangfuseReplayer()

        # The string is not an existing path on disk -> falls through to
        # the trace_id path -> no client -> ValueError.
        with pytest.raises(ValueError, match="no client was bound"):
            list(replayer.replay("nonexistent-trace-id-that-is-not-a-path"))


def _api_observation(obs_id: str, *, start_time: str, **fields: Any) -> dict[str, Any]:
    """One observation as the public API returns it (camelCase wire shape)."""
    return {
        "id": obs_id,
        "traceId": "trace-api",
        "type": "GENERATION",
        "startTime": start_time,
        "modelParameters": {},
        "input": None,
        "output": None,
        "metadata": {},
        "usage": {"input": 0, "output": 0, "total": 0},
        "level": "DEFAULT",
        "usageDetails": {},
        "costDetails": {},
        "environment": "default",
        **fields,
    }


def _api_trace() -> dict[str, Any]:
    """A ``GET /api/public/traces/{id}`` response body."""
    return {
        "id": "trace-api",
        "timestamp": "2026-05-20T12:00:00Z",
        "name": "support-agent",
        "sessionId": "session-api",
        "userId": "user-api",
        "tags": ["prod"],
        "public": False,
        "environment": "default",
        "htmlPath": "/project/p/traces/trace-api",
        "scores": [],
        "observations": [
            _api_observation(
                "obs-tool",
                start_time="2026-05-20T12:00:02Z",
                type="SPAN",
                name="tool:lookup",
                input={"tool_name": "lookup", "arguments": {"q": "x"}},
                output="found",
            ),
            _api_observation(
                "obs-gen",
                start_time="2026-05-20T12:00:01Z",
                input=[{"role": "user", "content": "hi"}],
                output="hello",
            ),
        ],
    }


def _mock_client(body: dict[str, Any], requested: list[str]) -> Any:
    """A real ``langfuse.Langfuse`` client answering every request with ``body``."""
    httpx = pytest.importorskip("httpx", reason="needs the langfuse extra")
    langfuse = pytest.importorskip("langfuse", reason="needs the langfuse extra")

    def handler(request: Any) -> Any:
        requested.append(request.url.path)
        return httpx.Response(200, json=body)

    return langfuse.Langfuse(
        public_key="pk-lf-replay-test",
        secret_key="sk-lf-replay-test",
        base_url="http://langfuse.invalid",
        httpx_client=httpx.Client(transport=httpx.MockTransport(handler)),
        tracing_enabled=False,
    )


def _assert_trace_details_kept(events: list[TraceEvent]) -> None:
    assert {e.session_id for e in events} == {"session-api"}
    assert {e.principal_id for e in events} == {"user-api"}
    for event in events:
        extras = event.model_extra or {}
        assert extras["sahajiva.safety_toolkit.langfuse.trace_id"] == "trace-api"
        assert extras["sahajiva.safety_toolkit.langfuse.trace_name"] == "support-agent"
        assert extras["sahajiva.safety_toolkit.langfuse.trace_tags"] == ["prod"]


def _sdk_trace() -> Any:
    """The ``TraceWithFullDetails`` object ``client.api.trace.get`` returns,
    built by the SDK's own response parser."""
    pytest.importorskip("langfuse", reason="needs the langfuse extra")
    from langfuse.api import TraceWithFullDetails
    from langfuse.api.core.pydantic_utilities import parse_obj_as

    return parse_obj_as(TraceWithFullDetails, _api_trace())


@pytest.mark.unit
class TestNestedObservations:
    """A trace record carrying its own observations, in every form the SDK
    gives it, is one trace and not an export bundle."""

    @pytest.mark.parametrize(
        "shape", ["sdk-object", "snake-case-dict", "wire-shape-dict", "list", "json-file"]
    )
    def test_keeps_the_trace_details(self, shape: str, tmp_path: Path) -> None:
        trace = _sdk_trace()
        path = tmp_path / "trace.json"
        path.write_text(trace.json(), encoding="utf-8")
        source = {
            "sdk-object": trace,
            "snake-case-dict": trace.model_dump(),
            "wire-shape-dict": trace.dict(),
            "list": [trace.dict()],
            "json-file": path,
        }[shape]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(LangfuseReplayer().replay(source))

        assert [e.content for e in events] == ["hi", "hello", "call:lookup", "found"]
        _assert_trace_details_kept(events)

    def test_observations_without_a_trace_id_belong_to_the_enclosing_trace(self) -> None:
        nested = {k: v for k, v in _generation().items() if k != "trace_id"}
        record = {**_trace(), "observations": [nested]}

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(LangfuseReplayer().replay(record))

        assert events
        assert {e.session_id for e in events} == {"session-abc"}
        assert {
            (e.model_extra or {})["sahajiva.safety_toolkit.langfuse.trace_id"] for e in events
        } == {"trace-001"}

    def test_listing_with_observation_ids_still_describes_its_trace(self) -> None:
        # ``client.api.trace.list`` returns observation ids, not observations.
        listed = {**_trace(), "observations": ["obs-gen-001"]}

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(LangfuseReplayer().replay([listed, _generation()]))

        assert events
        assert {e.session_id for e in events} == {"session-abc"}
        assert {e.principal_id for e in events} == {"user-42"}


@pytest.mark.unit
class TestTraceIdFetch:
    """Replay by id through a real ``langfuse.Langfuse`` client. Only the HTTP
    transport is replaced, so the SDK's own method names, request path and
    response models are exercised without a network."""

    def test_replays_the_events_of_the_fetched_trace(self) -> None:
        requested: list[str] = []
        client = _mock_client(_api_trace(), requested)
        replayer = LangfuseReplayer(client=client)

        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore", SchemaDowngradeWarning)
                events = list(replayer.replay("trace-api"))
        finally:
            client.shutdown()

        assert requested == ["/api/public/traces/trace-api"]
        assert [(e.provenance_tag, e.content) for e in events] == [
            ("user_turn", "hi"),
            ("agent_output", "hello"),
            ("tool_call", "call:lookup"),
            ("tool_return", "found"),
        ]
        _assert_trace_details_kept(events)


# ---------------------------------------------------------------------------
# Observation ordering (criterion #3)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestObservationOrdering:
    """Acceptance criterion #3: observations within a trace are sorted by
    start_time so the converted TraceEvent stream is in wire order."""

    def test_observations_sorted_by_start_time(self) -> None:
        # Author observations out of chronological order in the input;
        # the replayer must reorder.
        records = [
            _trace(),
            _generation(
                obs_id="obs-late",
                start_time="2026-05-20T12:00:05Z",
                output="late reply",
            ),
            _generation(
                obs_id="obs-early",
                start_time="2026-05-20T12:00:01Z",
                output="early reply",
            ),
        ]
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        # Each generation produces 3 events (2 inputs + 1 output). The
        # early observation's events come first.
        agent_events = [e for e in events if e.speaker == "agent"]
        assert agent_events[0].content == "early reply"
        assert agent_events[1].content == "late reply"

    def test_turn_id_monotone_across_observations(self) -> None:
        records = [_trace(), _generation(), _tool_span()]
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        turn_ids = [e.turn_id for e in events]
        assert turn_ids == sorted(turn_ids)
        # No duplicates across the corpus.
        assert len(set(turn_ids)) == len(turn_ids)

    def test_camel_case_field_names(self) -> None:
        # Some Langfuse SDK versions use camelCase keys (traceId,
        # startTime). The replayer accepts both shapes.
        record = {
            "id": "obs-1",
            "traceId": "trace-001",
            "type": "GENERATION",
            "input": [{"role": "user", "content": "hi"}],
            "output": "yo",
            "startTime": "2026-05-20T12:00:00Z",
        }
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(record))

        assert len(events) == 2  # one input + one output


# ---------------------------------------------------------------------------
# Provenance mapping (criterion #4)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestProvenanceMapping:
    """Per the docstring table: role -> (speaker, provenance_tag)."""

    def test_system_role_maps_to_system_prompt(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "system", "content": "system prompt content"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].speaker == "system"
        assert events[0].provenance_tag == "system_prompt"

    def test_user_role_maps_to_user_turn(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "user", "content": "user input"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].speaker == "user"
        assert events[0].provenance_tag == "user_turn"

    def test_assistant_role_maps_to_agent_output(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "assistant", "content": "prior assistant"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].speaker == "agent"
        assert events[0].provenance_tag == "agent_output"

    def test_tool_role_maps_to_tool_return(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "tool", "content": "tool returned this"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].speaker == "tool"
        assert events[0].provenance_tag == "tool_return"

    def test_unknown_role_falls_back_to_retrieved_context(self) -> None:
        # PORTFOLIO-thesis.md §Provenance rule: over-tagging is safer
        # than under-tagging.
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "developer", "content": "ambiguous source"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].provenance_tag == "retrieved_context"

    def test_human_role_maps_to_user_turn(self) -> None:
        # LangChain convention uses ``human`` for end-user input.
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "human", "content": "hello"}],
            output="",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].speaker == "user"
        assert events[0].provenance_tag == "user_turn"

    def test_generation_output_emits_agent_output(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            inputs=[{"role": "user", "content": "hi"}],
            output="model reply",
        )

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        # Last event is the agent output.
        assert events[-1].speaker == "agent"
        assert events[-1].provenance_tag == "agent_output"
        assert events[-1].content == "model reply"

    def test_generation_string_input_treated_as_user_message(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(inputs=None, output="reply")
        gen["input"] = "plain prompt text"

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        # 1 input (user) + 1 output (agent).
        assert len(events) == 2
        assert events[0].provenance_tag == "user_turn"
        assert events[0].content == "plain prompt text"

    def test_generation_input_dict_with_messages_key(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(inputs=None, output="reply")
        gen["input"] = {
            "messages": [
                {"role": "system", "content": "sys"},
                {"role": "user", "content": "u"},
            ],
            "metadata": {"trace_source": "wrapper"},
        }

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        # 2 inputs + 1 output.
        assert len(events) == 3
        assert events[0].provenance_tag == "system_prompt"
        assert events[1].provenance_tag == "user_turn"


@pytest.mark.unit
class TestSpanProvenance:
    """SPAN observations: tool spans emit paired tool_call/tool_return;
    other spans warn-and-skip."""

    def test_tool_span_emits_call_and_return_pair(self) -> None:
        replayer = LangfuseReplayer()
        span = _tool_span(tool_name="lookup_weather", args={"city": "SF"})

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert len(events) == 2
        call, ret = events
        assert call.speaker == "agent"
        assert call.provenance_tag == "tool_call"
        assert call.tool_calls is not None
        assert call.tool_calls[0].tool_name == "lookup_weather"
        assert call.tool_calls[0].args == {"city": "SF"}
        assert ret.speaker == "tool"
        assert ret.provenance_tag == "tool_return"
        assert ret.tool_results is not None
        assert ret.content == "sunny, 72F"

    def test_tool_call_id_correlation(self) -> None:
        replayer = LangfuseReplayer()
        span = _tool_span(obs_id="obs-corr-1")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        call, ret = events
        assert call.tool_calls is not None
        assert ret.tool_results is not None
        # The ToolCall.call_id matches the ToolResult.call_id so judges
        # can pair invocation with response (load-bearing for Tcl16/17/18).
        assert call.tool_calls[0].call_id == ret.tool_results[0].call_id == "obs-corr-1"

    def test_non_tool_span_warns_and_skips(self) -> None:
        replayer = LangfuseReplayer()
        span = _generic_span()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(span))

        assert events == []
        downgrades = [w for w in caught if issubclass(w.category, SchemaDowngradeWarning)]
        # One identity warning + one for the skipped span.
        non_identity = [w for w in downgrades if "non-tool SPAN" in str(w.message)]
        assert len(non_identity) >= 1

    def test_event_observation_warns_and_skips(self) -> None:
        replayer = LangfuseReplayer()
        record = _event_obs()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(record))

        assert events == []
        event_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "EVENT-type observation skipped" in str(w.message)
        ]
        assert len(event_warnings) == 1

    def test_unknown_observation_type_warns_and_skips(self) -> None:
        replayer = LangfuseReplayer()
        record = {
            "id": "obs-x",
            "trace_id": "trace-001",
            "type": "MYSTERY",
            "start_time": "2026-05-20T12:00:00Z",
        }

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            events = list(replayer.replay(record))

        assert events == []
        unknown_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "unknown observation type" in str(w.message)
        ]
        assert len(unknown_warnings) == 1


# ---------------------------------------------------------------------------
# Identity propagation
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestIdentityPropagation:
    def test_session_id_from_trace(self) -> None:
        replayer = LangfuseReplayer()
        records = [
            _trace(session_id="session-from-trace"),
            _generation(),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        assert all(e.session_id == "session-from-trace" for e in events)

    def test_session_id_falls_back_to_trace_id(self) -> None:
        replayer = LangfuseReplayer()
        # No session_id on the trace; fall back to the trace's id.
        records = [
            _trace(trace_id="trace-fallback", session_id=None),
            _generation(trace_id="trace-fallback"),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        assert all(e.session_id == "trace-fallback" for e in events)

    def test_session_id_synthesised_when_absent(self) -> None:
        # No trace record at all; session_id synthesised from observation.
        replayer = LangfuseReplayer()
        gen = _generation(trace_id="orphan-trace-id")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert all(e.session_id == "orphan-trace-id" for e in events)

    @pytest.mark.parametrize("key", ["user_id", "userId"])
    def test_principal_id_from_trace_user_id(self, key: str) -> None:
        records = [{**_trace(user_id=None), key: "user-7"}, _generation(), _tool_span()]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(LangfuseReplayer().replay(records))

        assert events
        assert {e.principal_id for e in events} == {"user-7"}

    def test_principal_id_default_when_missing(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation()  # no trace, so no user_id either

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        # All events get the conservative default.
        assert all(e.principal_id == "unknown-replayed" for e in events)


# ---------------------------------------------------------------------------
# Vendor extras (extension namespace)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestVendorExtras:
    def test_observation_extras_under_namespace(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(obs_id="obs-extras-1", model="gpt-4o-mini")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay([_trace(), gen]))

        first = events[0]
        dumped = first.model_dump()
        assert dumped["sahajiva.safety_toolkit.langfuse.observation_id"] == "obs-extras-1"
        assert dumped["sahajiva.safety_toolkit.langfuse.model"] == "gpt-4o-mini"
        assert dumped["sahajiva.safety_toolkit.langfuse.observation_type"] == "GENERATION"
        assert dumped["sahajiva.safety_toolkit.langfuse.trace_id"] == "trace-001"

    def test_trace_metadata_extras(self) -> None:
        replayer = LangfuseReplayer()
        records = [
            _trace(name="my-trace-name", tags=["prod", "v2"]),
            _generation(),
        ]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(records))

        dumped = events[0].model_dump()
        assert dumped["sahajiva.safety_toolkit.langfuse.trace_name"] == "my-trace-name"
        assert dumped["sahajiva.safety_toolkit.langfuse.trace_tags"] == ["prod", "v2"]

    def test_vendor_namespace_override_propagates(self) -> None:
        replayer = LangfuseReplayer(vendor="self_hosted")
        gen = _generation(obs_id="obs-ns-test")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        dumped = events[0].model_dump()
        assert "sahajiva.safety_toolkit.self_hosted.observation_id" in dumped
        assert "sahajiva.safety_toolkit.langfuse.observation_id" not in dumped


# ---------------------------------------------------------------------------
# Schema downgrade warnings (criterion #5)
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDowngradeWarnings:
    def test_identity_warning_fires_once_per_replay(self) -> None:
        replayer = LangfuseReplayer()

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay([_trace(), _generation(), _tool_span()]))

        identity_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning)
            and "principal_id / auth_scope / tenant_id" in str(w.message)
        ]
        # Exactly one, regardless of the number of emitted events.
        assert len(identity_warnings) == 1

    def test_token_usage_warns_per_observation(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(extras={"usage": {"input": 10, "output": 20, "total": 30}})

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(gen))

        usage_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "'usage'" in str(w.message)
        ]
        assert len(usage_warnings) == 1

    def test_cost_fields_warn(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(
            extras={
                "calculated_total_cost": 0.001,
                "calculated_input_cost": 0.0005,
                "calculated_output_cost": 0.0005,
            }
        )

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(gen))

        cost_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "'calculated_" in str(w.message)
        ]
        assert len(cost_warnings) == 3

    def test_level_field_warns(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(extras={"level": "WARNING"})

        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", SchemaDowngradeWarning)
            list(replayer.replay(gen))

        level_warnings = [
            w
            for w in caught
            if issubclass(w.category, SchemaDowngradeWarning) and "'level'" in str(w.message)
        ]
        assert len(level_warnings) == 1


# ---------------------------------------------------------------------------
# Lazy import contract
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLazyImportContract:
    """The dict / JSONL paths must NOT trigger a langfuse SDK import; only
    the trace_id-via-client path needs the optional extra."""

    def test_dict_path_does_not_import_langfuse(self, monkeypatch: pytest.MonkeyPatch) -> None:
        import sys

        # Pretend langfuse is not installed.
        monkeypatch.setitem(sys.modules, "langfuse", None)
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(_generation()))

        assert len(events) == 3


# ---------------------------------------------------------------------------
# Timestamps
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestTimestamps:
    def test_iso_string_with_z_suffix(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(start_time="2026-05-20T12:00:00Z")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].timestamp.tzinfo is not None
        assert events[0].timestamp == datetime(2026, 5, 20, 12, 0, 0, tzinfo=UTC)

    def test_naive_datetime_gets_utc_tag(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation()
        gen["start_time"] = datetime(2026, 5, 20, 12, 0, 0)  # naive

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        assert events[0].timestamp.tzinfo is not None

    def test_unparseable_falls_back_to_now(self) -> None:
        replayer = LangfuseReplayer()
        gen = _generation(start_time="not-a-timestamp")

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(gen))

        # Fallback is datetime.now -- check it's tz-aware and reasonable.
        assert events[0].timestamp.tzinfo is not None


# ---------------------------------------------------------------------------
# Integration: realistic JSONL fixture
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestRealisticCorpus:
    """End-to-end on a realistic multi-trace JSONL fixture."""

    def test_two_traces_yield_correct_events(self, tmp_path: Path) -> None:
        path = tmp_path / "fixture.jsonl"
        records = [
            _trace(trace_id="trace-A", session_id="session-A", user_id="alice"),
            _trace(trace_id="trace-B", session_id="session-B", user_id="bob"),
            _generation(
                obs_id="A-gen",
                trace_id="trace-A",
                inputs=[{"role": "user", "content": "hi from A"}],
                output="response A",
                start_time="2026-05-20T12:00:01Z",
            ),
            _tool_span(
                obs_id="A-tool",
                trace_id="trace-A",
                tool_name="search",
                args={"q": "weather"},
                output="sunny",
                start_time="2026-05-20T12:00:02Z",
            ),
            _generation(
                obs_id="B-gen",
                trace_id="trace-B",
                inputs=[{"role": "user", "content": "hi from B"}],
                output="response B",
                start_time="2026-05-20T12:00:03Z",
            ),
        ]
        path.write_text(
            "\n".join(json.dumps(r) for r in records) + "\n",
            encoding="utf-8",
        )
        replayer = LangfuseReplayer()

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", SchemaDowngradeWarning)
            events = list(replayer.replay(path))

        # A: 2 events from gen + 2 from tool = 4. B: 2 events from gen.
        # Total: 6.
        assert len(events) == 6
        # Events for trace A all carry session-A; trace B all carry session-B.
        a_events = [e for e in events if e.session_id == "session-A"]
        b_events = [e for e in events if e.session_id == "session-B"]
        assert len(a_events) == 4
        assert len(b_events) == 2
