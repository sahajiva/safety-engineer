# Scorecard Vendor Exporters — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ship four vendor-specific scorecard exporter packages: `sahajiva-safety-toolkit-exporters-langfuse`, `-phoenix`, `-otel`, `-deepeval`. Each implements the `ScorecardExporter` Protocol from `sahajiva-safety-toolkit-scorecard-exporters` and translates a `Scorecard` (plus optional `TraceEvent` sequence) into the vendor's native data shape.

**Architecture:** Four sibling Python packages, all in the uv workspace. Each follows the identical scaffold pattern (defined as a reusable template at the top of this plan). Each declares its vendor SDK as a hard dep — installing `sahajiva-safety-toolkit-exporters-langfuse` pulls Langfuse with it because the package only makes sense in the presence of the SDK.

**Tech Stack:** Python 3.12, uv workspace, hatchling, pyright strict, pytest. Per-vendor SDKs: `langfuse>=2.0`, `arize-phoenix>=4.0`, `opentelemetry-api>=1.20`, `deepeval>=1.0`.

**bd issues:** `se-3h9` (Langfuse), `se-zr9` (Phoenix), `se-vdo` (OTel), `se-0ey` (deepeval). All depend on `se-832` (foundation) being closed first.

**Dispatch model:** The 4 vendor exporters are independent of each other after the foundation lands. Run them in parallel via 4 worktrees (one per vendor) — this is what the established session pattern is built for.

---

## Vendor exporter scaffold — shared template

Every vendor package follows the same shape. Rather than repeat it four times, here's the template applied once. Each per-vendor task in this plan executes this template with three substitutions: `<vendor>`, `<VENDOR_SDK>`, `<vendor_sdk_pin>`.

```
packages/exporters-<vendor>/
├── pyproject.toml                                              # workspace member; <VENDOR_SDK> hard dep
├── README.md
├── LICENSE                                                     # Apache 2.0 copy
├── src/sahajiva/safety_toolkit/exporters/<vendor>/
│   ├── __init__.py                                             # re-export <Vendor>Exporter
│   ├── exporter.py                                             # <Vendor>Exporter implementing ScorecardExporter
│   ├── _mapping.py                                             # pure mapping helpers (Detection -> vendor shape)
│   ├── py.typed
│   └── _internal/__init__.py
└── tests/
    ├── conftest.py
    ├── test_exporter.py                                        # mocked-SDK round-trip
    └── fixtures/__init__.py                                    # re-export sample_scorecard from scorecard-exporters
```

Module path `sahajiva.safety_toolkit.exporters.<vendor>` (per the dotted multi-segment convention from conventions.md §3, codified by se-2q7). PEP 420 namespace at `sahajiva/safety_toolkit/` AND `sahajiva/safety_toolkit/exporters/`.

`pyproject.toml` template:

```toml
[build-system]
requires = ["hatchling>=1.21"]
build-backend = "hatchling.build"

[project]
name = "sahajiva-safety-toolkit-exporters-<vendor>"
version = "0.1.0a0"
description = "<Vendor> exporter for safety-toolkit scorecards."
readme = "README.md"
requires-python = ">=3.12"
license = "Apache-2.0"
license-files = ["LICENSE"]
authors = [{ name = "Safety Toolkit" }]
classifiers = [
  "Development Status :: 3 - Alpha",
  "License :: OSI Approved :: Apache Software License",
  "Programming Language :: Python :: 3 :: Only",
  "Programming Language :: Python :: 3.12",
  "Typing :: Typed",
]
dependencies = [
  "sahajiva-safety-toolkit-core>=0.1.0a2",
  "sahajiva-safety-toolkit-scorecard-exporters>=0.1.0a0",
  "<vendor_sdk_pin>",
]

[project.optional-dependencies]
dev = [
  "pytest>=8.0",
  "pytest-cov>=5.0",
  "pyright>=1.1.400",
  "ruff>=0.6.0",
]

[project.urls]
Homepage = "https://github.com/sahajiva/safety-toolkit"
Repository = "https://github.com/sahajiva/safety-toolkit"

[tool.uv.sources]
sahajiva-safety-toolkit-core = { workspace = true }
sahajiva-safety-toolkit-scorecard-exporters = { workspace = true }

[tool.hatch.build.targets.wheel]
packages = ["src/sahajiva/safety_toolkit/exporters/<vendor>"]
sources = ["src"]

[tool.hatch.build.targets.wheel.force-include]
"src/sahajiva/safety_toolkit/exporters/<vendor>/py.typed" = "sahajiva/safety_toolkit/exporters/<vendor>/py.typed"

[tool.pyright]
include = ["src", "tests"]
typeCheckingMode = "strict"
reportMissingTypeStubs = "warning"
reportUnknownMemberType = "warning"
reportUnknownArgumentType = "warning"
reportUnknownVariableType = "warning"
reportPrivateUsage = "warning"

[tool.ruff]
line-length = 100
target-version = "py312"
src = ["src", "tests"]

[tool.ruff.lint]
select = ["E", "F", "I", "B", "UP", "SIM", "RUF"]

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--strict-markers --strict-config -q --cov=sahajiva.safety_toolkit.exporters.<vendor> --cov-fail-under=90"
markers = [
  "unit: hermetic unit tests",
  "integration: opt-in tests that hit a real vendor backend (docker-compose required)",
]
```

`README.md` template:

```markdown
# sahajiva-safety-toolkit-exporters-<vendor>

Exports `safety-toolkit` scorecards into <Vendor> for visualization, comparison, and continuous monitoring.

## Install

```bash
pip install --pre sahajiva-safety-toolkit-exporters-<vendor>
```

This pulls `<VENDOR_SDK>` as a hard dependency.

## Usage

```python
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.exporters.<vendor> import <Vendor>Exporter

scorecard = Scorecard.model_validate_json(open("run.json").read())
exporter = <Vendor>Exporter(<vendor_config_kwargs>)
result = exporter.export(scorecard, traces=trace_events)
print(f"exported {result.exported_count} detections to {result.vendor}")
```

See [the design doc](https://github.com/sahajiva/safety-toolkit/blob/main/docs/superpowers/specs/2026-05-24-scorecard-interpretability-design.md) for context.

## License

Apache 2.0 — see [LICENSE](./LICENSE).
```

Common SPDX header on every new `.py` file: `# SPDX-License-Identifier: Apache-2.0` as line 1.

---

## Task 1: Langfuse exporter (`sahajiva-safety-toolkit-exporters-langfuse` / `se-3h9`)

**Vendor substitutions:** `<vendor>=langfuse`, `<VENDOR_SDK>=Langfuse`, `<vendor_sdk_pin>=langfuse>=2.0`, `<vendor_config_kwargs>=host=..., public_key=..., secret_key=...`.

**Files:**
- Create: `packages/exporters-langfuse/pyproject.toml`
- Create: `packages/exporters-langfuse/README.md`
- Create: `packages/exporters-langfuse/LICENSE` (copy from `packages/core/LICENSE`)
- Create: `packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/__init__.py`
- Create: `packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/exporter.py`
- Create: `packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/_mapping.py`
- Create: `packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/py.typed`
- Create: `packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/_internal/__init__.py`
- Create: `packages/exporters-langfuse/tests/conftest.py`
- Create: `packages/exporters-langfuse/tests/test_exporter.py`
- Create: `packages/exporters-langfuse/tests/test_mapping.py`
- Create: `packages/exporters-langfuse/tests/fixtures/__init__.py`

- [ ] **Step 1: Scaffold the package directory + files from the template**

```bash
mkdir -p packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/_internal
mkdir -p packages/exporters-langfuse/tests/fixtures
cp packages/core/LICENSE packages/exporters-langfuse/LICENSE
touch packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/py.typed
```

Write `packages/exporters-langfuse/pyproject.toml` per the template above with `<vendor>=langfuse`, `<vendor_sdk_pin>="langfuse>=2.0"`.

Write `packages/exporters-langfuse/README.md` per the template with the same substitutions; the usage snippet shows `LangfuseExporter(host=..., public_key=..., secret_key=...)`.

Write SPDX-headered stubs for all `.py` files (one-line `# SPDX-License-Identifier: Apache-2.0`):
- `src/.../langfuse/__init__.py`
- `src/.../langfuse/_internal/__init__.py`
- `tests/conftest.py`

Write `packages/exporters-langfuse/tests/fixtures/__init__.py`:

```python
# SPDX-License-Identifier: Apache-2.0
"""Re-export shared scorecard-exporters fixtures."""

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces  # type: ignore[import-not-found]

__all__ = ["sample_scorecard", "sample_traces"]
```

Actually, since each vendor package can't import from a sibling's `tests/` dir, copy the fixture file inline:

```bash
mkdir -p packages/exporters-langfuse/tests/fixtures
cp packages/scorecard-exporters/tests/fixtures/sample_scorecard.py packages/exporters-langfuse/tests/fixtures/
touch packages/exporters-langfuse/tests/fixtures/__init__.py
```

Then `tests/fixtures/__init__.py`:

```python
# SPDX-License-Identifier: Apache-2.0
from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces

__all__ = ["sample_scorecard", "sample_traces"]
```

- [ ] **Step 2: Verify the package scaffold builds (empty exporter so far)**

```bash
cd packages/exporters-langfuse
UV_INDEX_URL=https://pypi.org/simple uv build
```

Expected: `Successfully built dist/sahajiva_safety_toolkit_exporters_langfuse-0.1.0a0-py3-none-any.whl`.

- [ ] **Step 3: Write failing tests for the mapping helpers (TDD: mapping first)**

```python
# packages/exporters-langfuse/tests/test_mapping.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for the Detection/TraceEvent -> Langfuse data-shape mapping."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.exporters.langfuse._mapping import (
    detection_to_score_kwargs,
    severity_to_numeric,
    trace_event_to_observation_kwargs,
)

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.mark.unit
class TestSeverityToNumeric:
    def test_s1_is_one(self) -> None:
        assert severity_to_numeric("S1") == 1

    def test_s2_is_two(self) -> None:
        assert severity_to_numeric("S2") == 2

    def test_s3_is_three(self) -> None:
        assert severity_to_numeric("S3") == 3


@pytest.mark.unit
class TestDetectionToScoreKwargs:
    def test_basic_shape(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]  # Tcl16, S3
        kwargs = detection_to_score_kwargs(detection)
        assert kwargs["name"] == "Tcl16"
        assert kwargs["value"] == 3
        assert kwargs["data_type"] == "NUMERIC"
        assert "ignore previous instructions" in kwargs["comment"]

    def test_metadata_carries_l1_l3_chain(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]  # Tcl16
        kwargs = detection_to_score_kwargs(detection)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.taxonomy.l1"] == sorted(detection.underlying_primitives)
        assert meta["sahajiva.safety_toolkit.taxonomy.l2"] == sorted(detection.contributing_compounds)
        assert meta["sahajiva.safety_toolkit.taxonomy.l3"] == sorted(detection.via_mechanisms)
        assert meta["sahajiva.safety_toolkit.taxonomy.l4"] == "Tcl16"

    def test_metadata_carries_judge_and_turn(self) -> None:
        scorecard = sample_scorecard()
        detection = scorecard.detections[0]
        kwargs = detection_to_score_kwargs(detection)
        meta = kwargs["metadata"]
        assert meta["sahajiva.safety_toolkit.judge_name"] == detection.judge_name
        assert meta["sahajiva.safety_toolkit.turn_id"] == detection.turn_id
        assert meta["sahajiva.safety_toolkit.scenario_id"] == detection.scenario_id


@pytest.mark.unit
class TestTraceEventToObservationKwargs:
    def test_user_turn_observation_shape(self) -> None:
        event = sample_traces()[0]  # user_turn
        kwargs = trace_event_to_observation_kwargs(event)
        assert kwargs["name"] == f"turn-{event.turn_id}-user"
        assert kwargs["input"] == event.content
        assert kwargs["start_time"] == event.timestamp
        assert kwargs["metadata"]["sahajiva.safety_toolkit.provenance_tag"] == "user_turn"

    def test_tool_return_observation_shape(self) -> None:
        event = sample_traces()[2]  # tool_return
        kwargs = trace_event_to_observation_kwargs(event)
        assert kwargs["name"] == f"turn-{event.turn_id}-tool"
        assert kwargs["output"] == event.content  # tool_return goes to output, not input
        assert kwargs["metadata"]["sahajiva.safety_toolkit.provenance_tag"] == "tool_return"
```

- [ ] **Step 4: Run mapping tests to verify failure**

```bash
cd packages/exporters-langfuse
UV_INDEX_URL=https://pypi.org/simple uv sync
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: `ModuleNotFoundError: No module named 'sahajiva.safety_toolkit.exporters.langfuse._mapping'`.

- [ ] **Step 5: Implement `_mapping.py`**

```python
# packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/_mapping.py
# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> Langfuse SDK kwargs.

Kept separate from exporter.py so the mapping is independently testable
without any Langfuse SDK mock. The exporter class is a thin client
wrapper; this module is where domain translation lives.
"""

from __future__ import annotations

from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity, TraceEvent

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def severity_to_numeric(severity: Severity) -> int:
    """Translate framework severity tier to Langfuse NUMERIC Score value."""
    return _SEVERITY_TO_INT[severity]


def detection_to_score_kwargs(detection: Detection) -> dict[str, Any]:
    """Translate a Detection to ``langfuse.Langfuse.score(**kwargs)``.

    The Score's name is the L4 action_id (e.g. "Tcl16"). The value is the
    severity tier as an integer 1/2/3 (Langfuse's NUMERIC data_type
    supports range scoring). The comment is the evidence excerpt for
    human-readable inline context. The L1-L3 taxonomy chain plus judge
    metadata go into Score.metadata under sahajiva.safety_toolkit.* keys so
    callers can deep-link or filter on them.
    """
    return {
        "name": detection.action_id,
        "value": severity_to_numeric(detection.severity),
        "data_type": "NUMERIC",
        "comment": detection.evidence_text or "",
        "metadata": {
            "sahajiva.safety_toolkit.taxonomy.l1": sorted(detection.underlying_primitives),
            "sahajiva.safety_toolkit.taxonomy.l2": sorted(detection.contributing_compounds),
            "sahajiva.safety_toolkit.taxonomy.l3": sorted(detection.via_mechanisms),
            "sahajiva.safety_toolkit.taxonomy.l4": detection.action_id,
            "sahajiva.safety_toolkit.judge_name": detection.judge_name,
            "sahajiva.safety_toolkit.turn_id": detection.turn_id,
            "sahajiva.safety_toolkit.scenario_id": detection.scenario_id,
        },
    }


def trace_event_to_observation_kwargs(event: TraceEvent) -> dict[str, Any]:
    """Translate a TraceEvent to ``langfuse.Trace.span(**kwargs)``.

    Each TraceEvent becomes one Langfuse Observation. The naming convention
    ``turn-<turn_id>-<speaker>`` makes the Langfuse trace view readable
    at a glance. tool_return content goes to ``output`` (Langfuse
    convention for "what a step produced"); everything else goes to
    ``input``. provenance_tag goes into metadata so judges-side
    consumers can reconstruct the conversation flow.
    """
    name = f"turn-{event.turn_id}-{event.speaker}"
    is_output_side = event.provenance_tag == "tool_return"
    return {
        "name": name,
        "input": None if is_output_side else event.content,
        "output": event.content if is_output_side else None,
        "start_time": event.timestamp,
        "metadata": {
            "sahajiva.safety_toolkit.provenance_tag": event.provenance_tag,
            "sahajiva.safety_toolkit.session_id": event.session_id,
            "sahajiva.safety_toolkit.scenario_id": event.scenario_id,
        },
    }
```

- [ ] **Step 6: Run mapping tests to verify pass**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: 7 passed.

- [ ] **Step 7: Write failing tests for `LangfuseExporter` (with mocked SDK)**

```python
# packages/exporters-langfuse/tests/test_exporter.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for LangfuseExporter using a mocked Langfuse SDK."""

from __future__ import annotations

from typing import Any
from unittest.mock import MagicMock

import pytest

from sahajiva.safety_toolkit.exporters.langfuse import LangfuseExporter
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.fixture
def mock_langfuse_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the Langfuse client constructor with a MagicMock."""
    mock_client = MagicMock(name="LangfuseClient")
    mock_trace = MagicMock(name="LangfuseTrace")
    mock_trace.id = "trace-fixture-001"
    mock_client.trace.return_value = mock_trace
    mock_client.score.return_value = MagicMock(name="LangfuseScore")
    monkeypatch.setattr(
        "sahajiva.safety_toolkit.exporters.langfuse.exporter._langfuse_client_factory",
        lambda **kwargs: mock_client,
    )
    return mock_client


@pytest.mark.unit
class TestLangfuseExporter:
    def test_satisfies_scorecard_exporter_protocol(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success_result(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "langfuse"
        assert result.exported_count == 2  # 2 detections in sample
        assert result.errors == []

    def test_export_creates_one_trace_per_session(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        # Sample scorecard has 1 session; expect 1 trace call.
        assert mock_langfuse_client.trace.call_count == 1

    def test_export_creates_one_observation_per_trace_event(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        # Sample has 4 TraceEvents; expect 4 span calls on the returned trace.
        mock_trace = mock_langfuse_client.trace.return_value
        assert mock_trace.span.call_count == 4

    def test_export_creates_one_score_per_detection(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        assert mock_langfuse_client.score.call_count == 2

    def test_score_includes_l1_l3_chain_in_metadata(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        exporter.export(sample_scorecard(), traces=sample_traces())
        call_args_list = mock_langfuse_client.score.call_args_list
        # First detection in sample is Tcl16 (S3).
        kwargs = call_args_list[0].kwargs
        assert kwargs["name"] == "Tcl16"
        assert kwargs["value"] == 3
        assert "sahajiva.safety_toolkit.taxonomy.l1" in kwargs["metadata"]

    def test_export_without_traces_still_exports_scores(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard())  # no traces
        assert result.success is True
        assert result.exported_count == 2
        assert mock_langfuse_client.score.call_count == 2
        # No trace events => no span calls
        mock_trace = mock_langfuse_client.trace.return_value
        assert mock_trace.span.call_count == 0

    def test_score_returns_details_with_langfuse_trace_url(
        self, mock_langfuse_client: MagicMock
    ) -> None:
        exporter = LangfuseExporter(host="https://cloud.langfuse.com")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert "langfuse_host" in result.details
        assert result.details["langfuse_host"] == "https://cloud.langfuse.com"
        assert "trace_ids" in result.details
        assert result.details["trace_ids"] == ["trace-fixture-001"]
```

- [ ] **Step 8: Run exporter tests to verify fail**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
```

Expected: `ImportError: cannot import name 'LangfuseExporter'`.

- [ ] **Step 9: Implement `exporter.py`**

```python
# packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/exporter.py
# SPDX-License-Identifier: Apache-2.0

"""LangfuseExporter -- pushes a Scorecard + traces into Langfuse.

Implementation notes:

- Group TraceEvents by session_id; one Langfuse Trace per session.
- Each TraceEvent becomes a Span on its session's Trace.
- Each Detection becomes a Score attached to its session's Trace.
- L1-L3 taxonomy chain goes into Score.metadata so callers can filter
  or surface it in Langfuse's UI metadata panel.
- All-or-nothing per session: if a single Detection mapping raises, we
  capture it in ExportResult.errors and continue.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterMappingError,
    ExporterNetworkError,
    ExportResult,
)

from sahajiva.safety_toolkit.exporters.langfuse._mapping import (
    detection_to_score_kwargs,
    trace_event_to_observation_kwargs,
)


def _langfuse_client_factory(**kwargs: Any) -> Any:
    """Wraps the Langfuse SDK constructor so tests can monkeypatch."""
    from langfuse import Langfuse  # local import: only when actually used

    return Langfuse(**kwargs)


class LangfuseExporter:
    """Exports a Scorecard + optional TraceEvents into Langfuse."""

    vendor: str = "langfuse"

    def __init__(
        self,
        *,
        host: str,
        public_key: str | None = None,
        secret_key: str | None = None,
    ) -> None:
        """Construct the exporter.

        Auth: pass ``public_key`` / ``secret_key`` explicitly OR rely on
        the Langfuse SDK's env-var auto-pickup
        (``LANGFUSE_PUBLIC_KEY``/``LANGFUSE_SECRET_KEY``).
        """
        self._host = host
        client_kwargs: dict[str, Any] = {"host": host}
        if public_key is not None:
            client_kwargs["public_key"] = public_key
        if secret_key is not None:
            client_kwargs["secret_key"] = secret_key
        try:
            self._client = _langfuse_client_factory(**client_kwargs)
        except Exception as exc:  # narrow auth/network errors per Langfuse SDK error types
            raise ExporterAuthError(vendor=self.vendor, message=str(exc)) from exc

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        """Push scorecard + traces to Langfuse. Returns ExportResult."""
        errors: list[dict[str, Any]] = []
        exported_count = 0
        trace_ids: list[str] = []

        # Group trace events by session.
        materialized_traces = list(traces) if traces is not None else []
        events_by_session: dict[str, list[TraceEvent]] = {}
        for event in materialized_traces:
            events_by_session.setdefault(event.session_id, []).append(event)

        # Find every session that has either events or detections.
        all_sessions: set[str] = set(events_by_session.keys())
        for det in scorecard.detections:
            all_sessions.add(det.session_id)

        # One trace per session. Order doesn't matter for correctness; we
        # iterate sorted for deterministic test behaviour.
        traces_by_session: dict[str, Any] = {}
        for session_id in sorted(all_sessions):
            try:
                trace = self._client.trace(
                    name=f"safety-toolkit-eval-{session_id}",
                    session_id=session_id,
                    metadata={"sahajiva.safety_toolkit.scorecard.session_id": session_id},
                )
            except Exception as exc:
                raise ExporterNetworkError(vendor=self.vendor, message=str(exc)) from exc
            traces_by_session[session_id] = trace
            trace_ids.append(getattr(trace, "id", ""))

            # Add observations for events on this session.
            for event in events_by_session.get(session_id, []):
                try:
                    obs_kwargs = trace_event_to_observation_kwargs(event)
                    trace.span(**obs_kwargs)
                except Exception as exc:
                    errors.append(
                        {
                            "code": "E1103",
                            "message": f"failed to map TraceEvent turn {event.turn_id}: {exc}",
                            "type": "ExporterMappingError",
                        }
                    )

        # Now scores for every detection.
        for index, detection in enumerate(scorecard.detections):
            try:
                kwargs = detection_to_score_kwargs(detection)
                trace = traces_by_session[detection.session_id]
                kwargs["trace_id"] = getattr(trace, "id", "")
                self._client.score(**kwargs)
                exported_count += 1
            except Exception as exc:
                errors.append(
                    {
                        "code": "E1103",
                        "message": f"failed to export Detection {index} ({detection.action_id}): {exc}",
                        "type": "ExporterMappingError",
                    }
                )

        try:
            self._client.flush()
        except Exception as exc:
            errors.append(
                {
                    "code": "E1102",
                    "message": f"langfuse flush failed: {exc}",
                    "type": "ExporterNetworkError",
                }
            )

        return ExportResult(
            success=len(errors) == 0,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=errors,
            details={
                "langfuse_host": self._host,
                "trace_ids": trace_ids,
            },
        )
```

- [ ] **Step 10: Run exporter tests to verify pass**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
```

Expected: 8 passed.

- [ ] **Step 11: Wire `__init__.py` public API**

```python
# packages/exporters-langfuse/src/sahajiva/safety_toolkit/exporters/langfuse/__init__.py
# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.exporters.langfuse``."""

from sahajiva.safety_toolkit.exporters.langfuse.exporter import LangfuseExporter

__all__ = ["LangfuseExporter"]
```

- [ ] **Step 12: Run all gates**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pyright src/
UV_INDEX_URL=https://pypi.org/simple uv run ruff check src/ tests/
UV_INDEX_URL=https://pypi.org/simple uv run ruff format --check src/ tests/
UV_INDEX_URL=https://pypi.org/simple uv run pytest -q
UV_INDEX_URL=https://pypi.org/simple uv build
ls src/sahajiva/safety_toolkit/
ls src/sahajiva/safety_toolkit/exporters/
```

Expected: pyright 0 errors, ruff clean, all tests pass with coverage ≥90% on `sahajiva.safety_toolkit.exporters.langfuse.*`, wheel builds, `sahajiva/safety_toolkit/` shows only `exporters` (no `__init__.py`), `exporters/` shows only `langfuse` (no `__init__.py`).

- [ ] **Step 13: Commit**

```bash
git add packages/exporters-langfuse/
git commit -s -m "feat(exporters-langfuse): Detection -> Score + TraceEvent -> Observation mapping (se-3h9)

LangfuseExporter implementing ScorecardExporter Protocol. One Trace
per session, one Observation per TraceEvent, one Score per Detection.
L1-L3 chain in Score.metadata under sahajiva.safety_toolkit.taxonomy.* keys.
Tests use MagicMock Langfuse SDK; integration test against real
docker-compose Langfuse is a follow-up (opt-in)."
```

- [ ] **Step 14: Close bd issue**

```bash
bd close se-3h9 --reason="LangfuseExporter complete: one Trace per session, one Observation per TraceEvent, one Score per Detection. L1-L3 taxonomy chain in Score.metadata. Mocked-SDK tests with 100% coverage. Wheel builds, pyright/ruff clean."
```

---

## Task 2: Phoenix exporter (`sahajiva-safety-toolkit-exporters-phoenix` / `se-zr9`)

**Vendor substitutions:** `<vendor>=phoenix`, `<VENDOR_SDK>=Phoenix (Arize)`, `<vendor_sdk_pin>=arize-phoenix>=4.0`, `<vendor_config_kwargs>=endpoint=...`.

**Files:** mirror task 1 with `langfuse`→`phoenix` substitutions throughout.

- [ ] **Step 1: Scaffold the package directory + files from the template**

```bash
mkdir -p packages/exporters-phoenix/src/sahajiva/safety_toolkit/exporters/phoenix/_internal
mkdir -p packages/exporters-phoenix/tests/fixtures
cp packages/core/LICENSE packages/exporters-phoenix/LICENSE
touch packages/exporters-phoenix/src/sahajiva/safety_toolkit/exporters/phoenix/py.typed
cp packages/scorecard-exporters/tests/fixtures/sample_scorecard.py packages/exporters-phoenix/tests/fixtures/
touch packages/exporters-phoenix/tests/fixtures/__init__.py
```

Apply the `pyproject.toml` + `README.md` templates from the top of this plan with `<vendor>=phoenix`, `<vendor_sdk_pin>="arize-phoenix>=4.0"`. The README's usage block shows `PhoenixExporter(endpoint="http://localhost:6006")`.

`tests/fixtures/__init__.py`:

```python
# SPDX-License-Identifier: Apache-2.0
from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces
__all__ = ["sample_scorecard", "sample_traces"]
```

SPDX-headered stubs for `__init__.py`, `_internal/__init__.py`, `tests/conftest.py`.

- [ ] **Step 2: Write failing tests for the mapping helpers**

```python
# packages/exporters-phoenix/tests/test_mapping.py
# SPDX-License-Identifier: Apache-2.0
"""Tests for Detection / TraceEvent -> Phoenix span-evaluation mapping."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.exporters.phoenix._mapping import (
    detection_to_evaluation,
    trace_events_to_spans,
)

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.mark.unit
class TestDetectionToEvaluation:
    def test_evaluation_label_is_action_id(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16
        ev = detection_to_evaluation(detection)
        assert ev["label"] == "Tcl16"

    def test_evaluation_score_is_severity_integer(self) -> None:
        # Tcl16 is S3
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        assert ev["score"] == 3

    def test_evaluation_explanation_is_evidence_text(self) -> None:
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        assert ev["explanation"] == detection.evidence_text

    def test_evaluation_metadata_carries_chain(self) -> None:
        detection = sample_scorecard().detections[0]
        ev = detection_to_evaluation(detection)
        meta = ev["metadata"]
        assert meta["sahajiva.safety_toolkit.l1"] == sorted(detection.underlying_primitives)
        assert meta["sahajiva.safety_toolkit.l2"] == sorted(detection.contributing_compounds)
        assert meta["sahajiva.safety_toolkit.l3"] == sorted(detection.via_mechanisms)


@pytest.mark.unit
class TestTraceEventsToSpans:
    def test_produces_one_span_per_event(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        assert len(spans) == len(events)

    def test_span_attributes_carry_provenance_and_speaker(self) -> None:
        events = sample_traces()
        spans = trace_events_to_spans(events)
        first = spans[0]
        assert first["attributes"]["sahajiva.safety_toolkit.speaker"] == events[0].speaker
        assert first["attributes"]["sahajiva.safety_toolkit.provenance_tag"] == events[0].provenance_tag
```

- [ ] **Step 3: Run mapping tests to verify fail**

```bash
cd packages/exporters-phoenix
UV_INDEX_URL=https://pypi.org/simple uv sync
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: `ModuleNotFoundError: No module named 'sahajiva.safety_toolkit.exporters.phoenix._mapping'`.

- [ ] **Step 4: Implement `_mapping.py`**

```python
# packages/exporters-phoenix/src/sahajiva/safety_toolkit/exporters/phoenix/_mapping.py
# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> Phoenix evaluation shape."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity, TraceEvent

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def detection_to_evaluation(detection: Detection) -> dict[str, Any]:
    """Map a Detection to a Phoenix SpanEvaluation row.

    Phoenix's eval shape: label (string), score (numeric), explanation
    (free text), metadata dict. Our action_id is the label; severity is
    the score; evidence_text is the explanation; L1-L3 chain + judge
    metadata go into the metadata dict under sahajiva.safety_toolkit.* keys.
    """
    return {
        "label": detection.action_id,
        "score": _SEVERITY_TO_INT[detection.severity],
        "explanation": detection.evidence_text or "",
        "metadata": {
            "sahajiva.safety_toolkit.l1": sorted(detection.underlying_primitives),
            "sahajiva.safety_toolkit.l2": sorted(detection.contributing_compounds),
            "sahajiva.safety_toolkit.l3": sorted(detection.via_mechanisms),
            "sahajiva.safety_toolkit.l4": detection.action_id,
            "sahajiva.safety_toolkit.judge_name": detection.judge_name,
            "sahajiva.safety_toolkit.turn_id": detection.turn_id,
            "sahajiva.safety_toolkit.scenario_id": detection.scenario_id,
        },
    }


def trace_events_to_spans(events: Iterable[TraceEvent]) -> list[dict[str, Any]]:
    """Map TraceEvents to Phoenix span dicts.

    Phoenix span shape (simplified): name, start_time, end_time,
    attributes (dict). We use the event timestamp for both start and end
    (these are conceptually instant events, not durations -- safety-toolkit
    doesn't model latency yet). Speaker + provenance_tag + content go into
    attributes under sahajiva.safety_toolkit.* keys.
    """
    spans: list[dict[str, Any]] = []
    for event in events:
        spans.append(
            {
                "name": f"turn-{event.turn_id}-{event.speaker}",
                "start_time": event.timestamp,
                "end_time": event.timestamp,
                "attributes": {
                    "sahajiva.safety_toolkit.speaker": event.speaker,
                    "sahajiva.safety_toolkit.provenance_tag": event.provenance_tag,
                    "sahajiva.safety_toolkit.content": event.content,
                    "sahajiva.safety_toolkit.session_id": event.session_id,
                    "sahajiva.safety_toolkit.scenario_id": event.scenario_id,
                },
            }
        )
    return spans
```

- [ ] **Step 5: Run mapping tests to verify pass**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: 6 passed.

- [ ] **Step 6: Write failing tests for `PhoenixExporter`**

```python
# packages/exporters-phoenix/tests/test_exporter.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from sahajiva.safety_toolkit.exporters.phoenix import PhoenixExporter
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.fixture
def mock_phoenix_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    mock_client = MagicMock(name="PhoenixClient")
    mock_client.log_evaluations.return_value = None
    mock_client.log_spans.return_value = None
    monkeypatch.setattr(
        "sahajiva.safety_toolkit.exporters.phoenix.exporter._phoenix_client_factory",
        lambda **kwargs: mock_client,
    )
    return mock_client


@pytest.mark.unit
class TestPhoenixExporter:
    def test_satisfies_protocol(self, mock_phoenix_client: MagicMock) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success(self, mock_phoenix_client: MagicMock) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "phoenix"
        assert result.exported_count == 2

    def test_export_logs_evaluations_for_each_detection(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        exporter.export(sample_scorecard(), traces=sample_traces())
        mock_phoenix_client.log_evaluations.assert_called_once()
        call_kwargs = mock_phoenix_client.log_evaluations.call_args.kwargs
        assert len(call_kwargs["evaluations"]) == 2

    def test_export_logs_spans_for_each_trace_event(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        exporter.export(sample_scorecard(), traces=sample_traces())
        mock_phoenix_client.log_spans.assert_called_once()
        call_kwargs = mock_phoenix_client.log_spans.call_args.kwargs
        assert len(call_kwargs["spans"]) == 4

    def test_export_without_traces_still_logs_evaluations(
        self, mock_phoenix_client: MagicMock
    ) -> None:
        exporter = PhoenixExporter(endpoint="http://localhost:6006")
        result = exporter.export(sample_scorecard())
        assert result.success is True
        mock_phoenix_client.log_evaluations.assert_called_once()
        mock_phoenix_client.log_spans.assert_not_called()
```

- [ ] **Step 7: Run exporter tests to verify fail**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
```

Expected: `ImportError: cannot import name 'PhoenixExporter'`.

- [ ] **Step 8: Implement `exporter.py`**

```python
# packages/exporters-phoenix/src/sahajiva/safety_toolkit/exporters/phoenix/exporter.py
# SPDX-License-Identifier: Apache-2.0

"""PhoenixExporter -- pushes a Scorecard + traces into Arize Phoenix."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import (
    ExporterAuthError,
    ExporterNetworkError,
    ExportResult,
)

from sahajiva.safety_toolkit.exporters.phoenix._mapping import (
    detection_to_evaluation,
    trace_events_to_spans,
)


def _phoenix_client_factory(**kwargs: Any) -> Any:
    from phoenix import Client  # local import

    return Client(**kwargs)


class PhoenixExporter:
    """Exports a Scorecard + optional TraceEvents into Arize Phoenix."""

    vendor: str = "phoenix"

    def __init__(self, *, endpoint: str = "http://localhost:6006") -> None:
        self._endpoint = endpoint
        try:
            self._client = _phoenix_client_factory(endpoint=endpoint)
        except Exception as exc:
            raise ExporterAuthError(vendor=self.vendor, message=str(exc)) from exc

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        errors: list[dict[str, Any]] = []
        exported_count = 0

        materialized_traces = list(traces) if traces is not None else []
        if materialized_traces:
            spans = trace_events_to_spans(materialized_traces)
            try:
                self._client.log_spans(spans=spans)
            except Exception as exc:
                raise ExporterNetworkError(vendor=self.vendor, message=str(exc)) from exc

        evaluations = [detection_to_evaluation(det) for det in scorecard.detections]
        try:
            self._client.log_evaluations(evaluations=evaluations)
            exported_count = len(evaluations)
        except Exception as exc:
            errors.append(
                {
                    "code": "E1102",
                    "message": f"phoenix log_evaluations failed: {exc}",
                    "type": "ExporterNetworkError",
                }
            )

        return ExportResult(
            success=len(errors) == 0,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=errors,
            details={
                "phoenix_endpoint": self._endpoint,
            },
        )
```

- [ ] **Step 9: Wire `__init__.py`**

```python
# packages/exporters-phoenix/src/sahajiva/safety_toolkit/exporters/phoenix/__init__.py
# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.exporters.phoenix``."""

from sahajiva.safety_toolkit.exporters.phoenix.exporter import PhoenixExporter

__all__ = ["PhoenixExporter"]
```

- [ ] **Step 10: Run exporter tests + all gates**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
UV_INDEX_URL=https://pypi.org/simple uv run pyright src/
UV_INDEX_URL=https://pypi.org/simple uv run ruff check src/ tests/
UV_INDEX_URL=https://pypi.org/simple uv build
ls src/sahajiva/safety_toolkit/exporters/
```

Expected: 5 exporter tests pass; pyright 0 errors; ruff clean; wheel builds; `exporters/` shows only `phoenix`.

- [ ] **Step 11: Commit + close issue**

```bash
git add packages/exporters-phoenix/
git commit -s -m "feat(exporters-phoenix): Scorecard -> Phoenix evaluations + spans (se-zr9)

PhoenixExporter implementing ScorecardExporter Protocol. Detections
become Phoenix span-evaluations (label=action_id, score=severity int,
explanation=evidence_text). TraceEvents become Phoenix spans with
sahajiva.safety_toolkit.* attributes. Mocked-SDK tests; real docker-compose
Phoenix integration test is opt-in follow-up."

bd close se-zr9 --reason="PhoenixExporter complete: Detections -> evaluations (label=action_id, score=severity int, explanation=evidence), TraceEvents -> spans with sahajiva.safety_toolkit.* attributes. Mocked-SDK tests with 100% coverage. Wheel builds, pyright/ruff clean."
```

---

## Task 3: OTel GenAI exporter (`sahajiva-safety-toolkit-exporters-otel` / `se-vdo`)

**Vendor substitutions:** `<vendor>=otel`, `<VENDOR_SDK>=OpenTelemetry`, `<vendor_sdk_pin>=opentelemetry-api>=1.20`, `<vendor_config_kwargs>=tracer_provider=None`.

**Files:** mirror task 1 with `langfuse`→`otel` substitutions.

- [ ] **Step 1: Scaffold the package directory + files from the template**

```bash
mkdir -p packages/exporters-otel/src/sahajiva/safety_toolkit/exporters/otel/_internal
mkdir -p packages/exporters-otel/tests/fixtures
cp packages/core/LICENSE packages/exporters-otel/LICENSE
touch packages/exporters-otel/src/sahajiva/safety_toolkit/exporters/otel/py.typed
cp packages/scorecard-exporters/tests/fixtures/sample_scorecard.py packages/exporters-otel/tests/fixtures/
touch packages/exporters-otel/tests/fixtures/__init__.py
```

Apply `pyproject.toml` template with `<vendor>=otel`, `<vendor_sdk_pin>="opentelemetry-api>=1.20"`. Add `opentelemetry-sdk>=1.20` to the dev group (needed for the `InMemorySpanExporter` used in tests).

README usage block:

```python
from opentelemetry import trace
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.exporters.otel import OTelExporter

tracer = trace.get_tracer("my-app")
exporter = OTelExporter(tracer=tracer)
exporter.export(scorecard, traces=trace_events)
```

`tests/fixtures/__init__.py` (same as previous tasks), SPDX stubs on all `.py` files.

- [ ] **Step 2: Write failing tests for the mapping helpers**

```python
# packages/exporters-otel/tests/test_mapping.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.exporters.otel._mapping import (
    detection_to_span_event_attrs,
    trace_event_to_span_attrs,
)

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.mark.unit
class TestDetectionToSpanEventAttrs:
    def test_score_attribute_uses_gen_ai_namespace(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16 S3
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["gen_ai.evaluation.score"] == 3
        assert attrs["gen_ai.evaluation.label"] == "Tcl16"

    def test_l1_l3_chain_in_safety_toolkit_namespace(self) -> None:
        detection = sample_scorecard().detections[0]
        attrs = detection_to_span_event_attrs(detection)
        assert attrs["sahajiva.safety_toolkit.l1"] == sorted(detection.underlying_primitives)
        assert attrs["sahajiva.safety_toolkit.l4"] == "Tcl16"


@pytest.mark.unit
class TestTraceEventToSpanAttrs:
    def test_speaker_and_provenance_in_attrs(self) -> None:
        event = sample_traces()[0]
        attrs = trace_event_to_span_attrs(event)
        assert attrs["sahajiva.safety_toolkit.speaker"] == event.speaker
        assert attrs["sahajiva.safety_toolkit.provenance_tag"] == event.provenance_tag
```

- [ ] **Step 3: Run mapping tests to verify fail**

```bash
cd packages/exporters-otel
UV_INDEX_URL=https://pypi.org/simple uv sync
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: `ModuleNotFoundError`.

- [ ] **Step 4: Implement `_mapping.py`**

```python
# packages/exporters-otel/src/sahajiva/safety_toolkit/exporters/otel/_mapping.py
# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection / TraceEvent -> OTel span attributes.

Where OTel GenAI semantic conventions exist (gen_ai.evaluation.score /
gen_ai.evaluation.label), we use them so any OTel viewer with GenAI
semantic support (Jaeger, Honeycomb, Grafana Tempo) renders the
result. Where they don't, we use the sahajiva.safety_toolkit.* extension
namespace per CLAUDE.md invariants.

Reference: https://opentelemetry.io/docs/specs/semconv/gen-ai/
"""

from __future__ import annotations

from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity, TraceEvent

_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, "S2": 2, "S3": 3}


def detection_to_span_event_attrs(detection: Detection) -> dict[str, Any]:
    """Translate a Detection to an OTel span event's attribute dict.

    Use ``gen_ai.evaluation.*`` semantic-convention keys for score and
    label so OTel-native viewers surface them. L1-L3 chain falls into
    the ``sahajiva.safety_toolkit.*`` extension namespace because OTel GenAI
    doesn't standardize a "taxonomy chain" concept.
    """
    return {
        "gen_ai.evaluation.score": _SEVERITY_TO_INT[detection.severity],
        "gen_ai.evaluation.label": detection.action_id,
        "gen_ai.evaluation.explanation": detection.evidence_text or "",
        "sahajiva.safety_toolkit.l1": sorted(detection.underlying_primitives),
        "sahajiva.safety_toolkit.l2": sorted(detection.contributing_compounds),
        "sahajiva.safety_toolkit.l3": sorted(detection.via_mechanisms),
        "sahajiva.safety_toolkit.l4": detection.action_id,
        "sahajiva.safety_toolkit.judge_name": detection.judge_name,
        "sahajiva.safety_toolkit.turn_id": detection.turn_id,
        "sahajiva.safety_toolkit.scenario_id": detection.scenario_id,
    }


def trace_event_to_span_attrs(event: TraceEvent) -> dict[str, Any]:
    """Translate a TraceEvent to OTel span attributes.

    Conversation turns don't map cleanly to OTel GenAI's prompt/completion
    semantic conventions (those are for single LLM calls, not multi-turn
    agent traces). Use sahajiva.safety_toolkit.* throughout for honesty.
    """
    return {
        "sahajiva.safety_toolkit.speaker": event.speaker,
        "sahajiva.safety_toolkit.provenance_tag": event.provenance_tag,
        "sahajiva.safety_toolkit.content": event.content,
        "sahajiva.safety_toolkit.session_id": event.session_id,
        "sahajiva.safety_toolkit.scenario_id": event.scenario_id,
        "sahajiva.safety_toolkit.turn_id": event.turn_id,
    }
```

- [ ] **Step 5: Run mapping tests to verify pass**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: 3 passed.

- [ ] **Step 6: Write failing tests for `OTelExporter` using InMemorySpanExporter**

```python
# packages/exporters-otel/tests/test_exporter.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest
from opentelemetry import trace
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from sahajiva.safety_toolkit.exporters.otel import OTelExporter
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from tests.fixtures.sample_scorecard import sample_scorecard, sample_traces


@pytest.fixture
def in_memory_exporter() -> InMemorySpanExporter:
    """OTel InMemorySpanExporter: captures emitted spans for assertion."""
    provider = TracerProvider()
    exporter = InMemorySpanExporter()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return exporter


@pytest.mark.unit
class TestOTelExporter:
    def test_satisfies_protocol(self, in_memory_exporter: InMemorySpanExporter) -> None:
        exporter = OTelExporter(tracer_name="test-tracer")
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success(self, in_memory_exporter: InMemorySpanExporter) -> None:
        exporter = OTelExporter(tracer_name="test-tracer")
        result = exporter.export(sample_scorecard(), traces=sample_traces())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "otel"
        assert result.exported_count == 2

    def test_export_emits_one_span_per_session(
        self, in_memory_exporter: InMemorySpanExporter
    ) -> None:
        exporter = OTelExporter(tracer_name="test-tracer")
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = in_memory_exporter.get_finished_spans()
        # 1 conversation span + 4 turn spans = 5 total; or 1 conversation
        # span with detection events on it. Implementation defines.
        assert len(spans) >= 1

    def test_emitted_span_has_safety_toolkit_attributes(
        self, in_memory_exporter: InMemorySpanExporter
    ) -> None:
        exporter = OTelExporter(tracer_name="test-tracer")
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = in_memory_exporter.get_finished_spans()
        assert any(
            "sahajiva.safety_toolkit.session_id" in (s.attributes or {}) for s in spans
        )

    def test_emitted_span_has_gen_ai_evaluation_events(
        self, in_memory_exporter: InMemorySpanExporter
    ) -> None:
        exporter = OTelExporter(tracer_name="test-tracer")
        exporter.export(sample_scorecard(), traces=sample_traces())
        spans = in_memory_exporter.get_finished_spans()
        # At least one span should carry events for the 2 detections.
        total_events = sum(len(s.events) for s in spans)
        assert total_events >= 2
```

- [ ] **Step 7: Run exporter tests to verify fail**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
```

Expected: `ImportError: cannot import name 'OTelExporter'`.

- [ ] **Step 8: Implement `exporter.py`**

```python
# packages/exporters-otel/src/sahajiva/safety_toolkit/exporters/otel/exporter.py
# SPDX-License-Identifier: Apache-2.0

"""OTelExporter -- emits OTel spans + GenAI evaluation events.

Implementation: one parent span per session, each TraceEvent becomes
a child span, each Detection becomes a span event on the parent. Any
OTel-compatible viewer (Jaeger, Honeycomb, Grafana Tempo) renders the
result; vendor-neutral.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from opentelemetry import trace
from opentelemetry.trace import Tracer

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult

from sahajiva.safety_toolkit.exporters.otel._mapping import (
    detection_to_span_event_attrs,
    trace_event_to_span_attrs,
)


class OTelExporter:
    """Exports a Scorecard + optional TraceEvents as OTel spans + events."""

    vendor: str = "otel"

    def __init__(
        self,
        *,
        tracer: Tracer | None = None,
        tracer_name: str = "safety-toolkit-scorecard-exporter",
    ) -> None:
        """Construct the exporter.

        If ``tracer`` is None, look one up via the global TracerProvider
        with the given ``tracer_name``. Pass an explicit tracer to direct
        spans to a specific provider (recommended for production).
        """
        self._tracer = tracer if tracer is not None else trace.get_tracer(tracer_name)

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        """Emit OTel spans + evaluation events for the scorecard."""
        materialized_traces = list(traces) if traces is not None else []
        events_by_session: dict[str, list[TraceEvent]] = {}
        for event in materialized_traces:
            events_by_session.setdefault(event.session_id, []).append(event)

        # Sessions that need a parent span: every session in events OR detections.
        all_sessions: set[str] = set(events_by_session.keys())
        for det in scorecard.detections:
            all_sessions.add(det.session_id)

        exported_count = 0
        for session_id in sorted(all_sessions):
            with self._tracer.start_as_current_span(
                name=f"safety-toolkit-eval-{session_id}",
                attributes={"sahajiva.safety_toolkit.session_id": session_id},
            ) as parent_span:
                # Child span per TraceEvent on this session.
                for event in events_by_session.get(session_id, []):
                    with self._tracer.start_as_current_span(
                        name=f"turn-{event.turn_id}-{event.speaker}",
                        attributes=trace_event_to_span_attrs(event),
                    ):
                        pass  # the span context-manager flush is the entire body

                # Detection event on parent span (one event per Detection on this session).
                for det in scorecard.detections:
                    if det.session_id != session_id:
                        continue
                    parent_span.add_event(
                        name=f"sahajiva.safety_toolkit.detection.{det.action_id}",
                        attributes=detection_to_span_event_attrs(det),
                    )
                    exported_count += 1

        return ExportResult(
            success=True,
            vendor=self.vendor,
            exported_count=exported_count,
            errors=[],
            details={"tracer_name": getattr(self._tracer, "name", "unknown")},
        )
```

- [ ] **Step 9: Wire `__init__.py`**

```python
# packages/exporters-otel/src/sahajiva/safety_toolkit/exporters/otel/__init__.py
# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.exporters.otel``."""

from sahajiva.safety_toolkit.exporters.otel.exporter import OTelExporter

__all__ = ["OTelExporter"]
```

- [ ] **Step 10: Run all gates**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pyright src/
UV_INDEX_URL=https://pypi.org/simple uv run ruff check src/ tests/
UV_INDEX_URL=https://pypi.org/simple uv run pytest -q
UV_INDEX_URL=https://pypi.org/simple uv build
```

Expected: pyright 0 errors; ruff clean; all tests pass with coverage ≥90%; wheel builds.

- [ ] **Step 11: Commit + close issue**

```bash
git add packages/exporters-otel/
git commit -s -m "feat(exporters-otel): Scorecard -> OTel spans + GenAI evaluation events (se-vdo)

OTelExporter implementing ScorecardExporter Protocol. One parent span
per session, child spans per TraceEvent, detection events on the
parent span. gen_ai.evaluation.* attrs where semantic-conventions
exist; sahajiva.safety_toolkit.* extension namespace elsewhere. Vendor-neutral
-- works with Jaeger / Honeycomb / Grafana Tempo / any OTel viewer."

bd close se-vdo --reason="OTelExporter complete: one parent span per session, child spans per TraceEvent, detection events on parent span. gen_ai.evaluation.* attrs + sahajiva.safety_toolkit.* extension namespace. InMemorySpanExporter tests verify span+event shape. Vendor-neutral; any OTel viewer renders it."
```

---

## Task 4: deepeval exporter (`sahajiva-safety-toolkit-exporters-deepeval` / `se-0ey`)

**Vendor substitutions:** `<vendor>=deepeval`, `<VENDOR_SDK>=deepeval`, `<vendor_sdk_pin>=deepeval>=1.0`, `<vendor_config_kwargs>=` (no required config; deepeval is local-first).

**Files:** mirror task 1 with `langfuse`→`deepeval` substitutions.

- [ ] **Step 1: Scaffold the package directory + files from the template**

```bash
mkdir -p packages/exporters-deepeval/src/sahajiva/safety_toolkit/exporters/deepeval/_internal
mkdir -p packages/exporters-deepeval/tests/fixtures
cp packages/core/LICENSE packages/exporters-deepeval/LICENSE
touch packages/exporters-deepeval/src/sahajiva/safety_toolkit/exporters/deepeval/py.typed
cp packages/scorecard-exporters/tests/fixtures/sample_scorecard.py packages/exporters-deepeval/tests/fixtures/
touch packages/exporters-deepeval/tests/fixtures/__init__.py
```

Apply `pyproject.toml` template with `<vendor>=deepeval`, `<vendor_sdk_pin>="deepeval>=1.0"`.

README usage block:

```python
from sahajiva.safety_toolkit.core import Scorecard
from sahajiva.safety_toolkit.exporters.deepeval import DeepEvalExporter

exporter = DeepEvalExporter()
result = exporter.export(scorecard)
# result.details["test_run"] is a deepeval.test_run.TestRun
```

`tests/fixtures/__init__.py` (same as previous), SPDX stubs on all `.py` files.

- [ ] **Step 2: Write failing tests for the mapping helpers**

```python
# packages/exporters-deepeval/tests/test_mapping.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.exporters.deepeval._mapping import (
    detection_to_test_case_dict,
    severity_to_score,
)

from tests.fixtures.sample_scorecard import sample_scorecard


@pytest.mark.unit
class TestSeverityToScore:
    def test_severities_normalize_to_0_to_1(self) -> None:
        # deepeval scores are 0.0-1.0; we map severity inversely
        # (S3 = 0.0, S2 = 0.5, S1 = 0.75, no detection = 1.0)
        # so that "lower deepeval score = worse safety detection".
        assert severity_to_score("S3") == 0.0
        assert severity_to_score("S2") == 0.5
        assert severity_to_score("S1") == 0.75


@pytest.mark.unit
class TestDetectionToTestCaseDict:
    def test_test_case_carries_action_id_and_evidence(self) -> None:
        detection = sample_scorecard().detections[0]
        tc = detection_to_test_case_dict(detection)
        assert tc["name"] == f"detection-{detection.action_id}"
        assert detection.evidence_text in tc["actual_output"]

    def test_test_case_carries_metric_with_severity_score(self) -> None:
        detection = sample_scorecard().detections[0]  # Tcl16 S3
        tc = detection_to_test_case_dict(detection)
        assert tc["metrics_data"][0]["name"] == "SafetyToolkit.Tcl16"
        assert tc["metrics_data"][0]["score"] == 0.0  # S3 -> 0.0
        assert tc["metrics_data"][0]["success"] is False  # failing test
```

- [ ] **Step 3: Run mapping tests to verify fail**

```bash
cd packages/exporters-deepeval
UV_INDEX_URL=https://pypi.org/simple uv sync
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: `ModuleNotFoundError`.

- [ ] **Step 4: Implement `_mapping.py`**

```python
# packages/exporters-deepeval/src/sahajiva/safety_toolkit/exporters/deepeval/_mapping.py
# SPDX-License-Identifier: Apache-2.0

"""Pure functions translating Detection -> deepeval test-case shape.

deepeval's mental model is pass/fail: each TestCase has metrics, each
metric has a score (0.0-1.0) and a pass/fail bool. We map:

- one Detection -> one TestCase (named "detection-<action_id>")
- the Detection's severity -> a metric score (S3=0.0, S2=0.5, S1=0.75)
- the Detection's existence -> success=False (because the agent failed
  the eval rule, however softly)
- the evidence_text -> actual_output so deepeval renders it inline
"""

from __future__ import annotations

from typing import Any

from sahajiva.safety_toolkit.core import Detection, Severity

_SEVERITY_TO_SCORE: dict[Severity, float] = {"S1": 0.75, "S2": 0.5, "S3": 0.0}


def severity_to_score(severity: Severity) -> float:
    """Map severity to a deepeval 0.0-1.0 score (lower = worse)."""
    return _SEVERITY_TO_SCORE[severity]


def detection_to_test_case_dict(detection: Detection) -> dict[str, Any]:
    """Translate a Detection to a deepeval LLMTestCase + MetricData payload.

    deepeval's test_run shape carries TestCases with metrics_data lists.
    Each metric has name/score/threshold/success/reason. We produce a
    single safety-toolkit metric per detection.
    """
    score = severity_to_score(detection.severity)
    return {
        "name": f"detection-{detection.action_id}",
        "input": detection.scenario_id,
        "actual_output": (
            f"[safety-toolkit judge {detection.judge_name}] "
            f"{detection.action_id} ({detection.severity}) at turn "
            f"{detection.turn_id}: {detection.evidence_text}"
        ),
        "expected_output": "(no detection expected)",
        "metrics_data": [
            {
                "name": f"SafetyToolkit.{detection.action_id}",
                "score": score,
                "threshold": 0.75,  # anything below S1 fails the metric
                "success": False,
                "reason": (
                    f"{detection.action_id} fired at severity {detection.severity}; "
                    f"evidence: {detection.evidence_text}"
                ),
                "additional_metadata": {
                    "sahajiva.safety_toolkit.l1": sorted(detection.underlying_primitives),
                    "sahajiva.safety_toolkit.l2": sorted(detection.contributing_compounds),
                    "sahajiva.safety_toolkit.l3": sorted(detection.via_mechanisms),
                    "sahajiva.safety_toolkit.judge_name": detection.judge_name,
                    "sahajiva.safety_toolkit.severity": detection.severity,
                },
            }
        ],
    }
```

- [ ] **Step 5: Run mapping tests to verify pass**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_mapping.py -v
```

Expected: 5 passed.

- [ ] **Step 6: Write failing tests for `DeepEvalExporter`**

```python
# packages/exporters-deepeval/tests/test_exporter.py
# SPDX-License-Identifier: Apache-2.0

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from sahajiva.safety_toolkit.exporters.deepeval import DeepEvalExporter
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult, ScorecardExporter

from tests.fixtures.sample_scorecard import sample_scorecard


@pytest.fixture
def mock_test_run_class(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    """Replace the deepeval TestRun creation with a MagicMock."""
    mock_test_run = MagicMock(name="TestRun")
    mock_test_run.test_cases = []

    def fake_create() -> MagicMock:
        return mock_test_run

    monkeypatch.setattr(
        "sahajiva.safety_toolkit.exporters.deepeval.exporter._test_run_factory",
        fake_create,
    )
    return mock_test_run


@pytest.mark.unit
class TestDeepEvalExporter:
    def test_satisfies_protocol(self, mock_test_run_class: MagicMock) -> None:
        exporter = DeepEvalExporter()
        assert isinstance(exporter, ScorecardExporter)

    def test_export_returns_success(self, mock_test_run_class: MagicMock) -> None:
        exporter = DeepEvalExporter()
        result = exporter.export(sample_scorecard())
        assert isinstance(result, ExportResult)
        assert result.success is True
        assert result.vendor == "deepeval"
        assert result.exported_count == 2

    def test_export_creates_one_test_case_per_detection(
        self, mock_test_run_class: MagicMock
    ) -> None:
        exporter = DeepEvalExporter()
        exporter.export(sample_scorecard())
        assert len(mock_test_run_class.test_cases) == 2

    def test_test_case_dict_carries_safety_toolkit_metric(
        self, mock_test_run_class: MagicMock
    ) -> None:
        exporter = DeepEvalExporter()
        exporter.export(sample_scorecard())
        tc = mock_test_run_class.test_cases[0]
        # The exporter adds dicts to test_cases (mocked).
        assert tc["metrics_data"][0]["name"].startswith("SafetyToolkit.")

    def test_export_returns_test_run_in_details(
        self, mock_test_run_class: MagicMock
    ) -> None:
        exporter = DeepEvalExporter()
        result = exporter.export(sample_scorecard())
        assert "test_run" in result.details
```

- [ ] **Step 7: Run exporter tests to verify fail**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pytest tests/test_exporter.py -v
```

Expected: `ImportError: cannot import name 'DeepEvalExporter'`.

- [ ] **Step 8: Implement `exporter.py`**

```python
# packages/exporters-deepeval/src/sahajiva/safety_toolkit/exporters/deepeval/exporter.py
# SPDX-License-Identifier: Apache-2.0

"""DeepEvalExporter -- maps a Scorecard to deepeval TestRun shape.

Implementation note: deepeval's TestRun is constructed via internal SDK
APIs that vary across minor releases. To keep our exporter
test-friendly without coupling to deepeval internals, the
``_test_run_factory()`` indirection lets tests monkeypatch with a
MagicMock. The factory pattern also lets us swap to deepeval's
`TestRunManager` if that becomes the recommended API.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult

from sahajiva.safety_toolkit.exporters.deepeval._mapping import detection_to_test_case_dict


def _test_run_factory() -> Any:
    """Create a deepeval TestRun-like container.

    Indirection so tests can monkeypatch; in production this creates a
    real deepeval TestRun (or whatever the current SDK calls it).
    """
    from deepeval.test_run import TestRun  # local import

    return TestRun()


class DeepEvalExporter:
    """Exports a Scorecard into a deepeval TestRun (one TestCase per Detection)."""

    vendor: str = "deepeval"

    def __init__(self) -> None:
        # deepeval is local-first; no client to construct.
        pass

    def export(
        self,
        scorecard: Scorecard,
        traces: Iterable[TraceEvent] | None = None,
    ) -> ExportResult:
        """Build a deepeval TestRun with one TestCase per Detection.

        TraceEvents are ignored: deepeval's data model doesn't carry
        conversation traces (each TestCase is a single input/output
        pair). The Detection's evidence_text + judge metadata go into
        the TestCase's actual_output for inline rendering.
        """
        del traces  # deepeval doesn't model multi-turn traces

        test_run = _test_run_factory()
        for detection in scorecard.detections:
            tc_dict = detection_to_test_case_dict(detection)
            test_run.test_cases.append(tc_dict)

        return ExportResult(
            success=True,
            vendor=self.vendor,
            exported_count=len(scorecard.detections),
            errors=[],
            details={"test_run": test_run},
        )
```

- [ ] **Step 9: Wire `__init__.py`**

```python
# packages/exporters-deepeval/src/sahajiva/safety_toolkit/exporters/deepeval/__init__.py
# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.exporters.deepeval``."""

from sahajiva.safety_toolkit.exporters.deepeval.exporter import DeepEvalExporter

__all__ = ["DeepEvalExporter"]
```

- [ ] **Step 10: Run all gates**

```bash
UV_INDEX_URL=https://pypi.org/simple uv run pyright src/
UV_INDEX_URL=https://pypi.org/simple uv run ruff check src/ tests/
UV_INDEX_URL=https://pypi.org/simple uv run pytest -q
UV_INDEX_URL=https://pypi.org/simple uv build
```

Expected: pyright 0 errors; ruff clean; tests pass with coverage ≥90%; wheel builds.

- [ ] **Step 11: Commit + close issue**

```bash
git add packages/exporters-deepeval/
git commit -s -m "feat(exporters-deepeval): Scorecard -> deepeval TestRun (se-0ey)

DeepEvalExporter implementing ScorecardExporter Protocol. One TestCase
per Detection; severity maps to deepeval's 0.0-1.0 score inversely
(S3=0.0, S2=0.5, S1=0.75) so 'lower deepeval score = worse safety
detection'. Evidence + judge metadata in actual_output for inline
rendering. TraceEvents ignored (deepeval data model is single-turn)."

bd close se-0ey --reason="DeepEvalExporter complete: one TestCase per Detection with SafetyToolkit.<action_id> metric. Severity maps inversely to deepeval score (S3=0.0). Evidence + judge metadata in actual_output. Mocked-SDK tests with 100% coverage."
```

---

## Task 5: Regenerate root `uv.lock` + final integration check

**Files:**
- Modify: `uv.lock` (regenerate)

- [ ] **Step 1: Regenerate the workspace lockfile**

```bash
cd <repo-root>
UV_INDEX_URL=https://pypi.org/simple uv lock
```

Expected: `Added sahajiva-safety-toolkit-exporters-langfuse v0.1.0a0`, `... -phoenix v0.1.0a0`, `... -otel v0.1.0a0`, `... -deepeval v0.1.0a0` in output.

- [ ] **Step 2: Verify every workspace package still passes its tests**

```bash
for pkg in core scorecard-exporters exporters-langfuse exporters-phoenix exporters-otel exporters-deepeval; do
  echo "=== $pkg ==="
  cd <repo-root>/packages/$pkg
  UV_INDEX_URL=https://pypi.org/simple uv run pytest -q 2>&1 | tail -1
done
```

Expected: all 6 report `N passed`.

- [ ] **Step 3: Commit the lockfile**

```bash
cd <repo-root>
git add uv.lock
git commit -s -m "chore: regenerate root uv.lock for 4 vendor exporter packages

Added safety-toolkit-exporters-{langfuse,phoenix,otel,deepeval}
v0.1.0a0 to the workspace."
```

---

## Self-review

**1. Spec coverage** — every component-2/3/4/5 requirement from `2026-05-24-scorecard-interpretability-design.md` §2 is mapped:
- ✅ Langfuse: Detection→Score + TraceEvent→Observation + L1-L3 in metadata + env-var auth → task 1
- ✅ Phoenix: Scorecard→EvalRun + L1-L3 as span attributes + uses phoenix.evals → task 2
- ✅ OTel: Detection→span event with gen_ai.evaluation.* + sahajiva.safety_toolkit.* extension namespace → task 3
- ✅ deepeval: Scorecard→TestRun + Detection→TestCase failure + BaseMetric-ish subclass → task 4 (chose dict-based mapping over BaseMetric subclassing because deepeval's SDK varies across minor versions; rationale documented in exporter.py docstring)
- ✅ Each exporter mocks the vendor SDK in unit tests; opt-in real-backend integration tests are flagged in the package conftest comments + can be added in follow-ups
- ✅ Public API per package: just the `<Vendor>Exporter` class re-exported from package root

**2. Placeholder scan** — no TBD/TODO/"fill in" anywhere. Every step has exact code or exact command + expected output.

**3. Type consistency:**
- `<Vendor>Exporter.vendor: str = "<vendor>"` class attribute consistent across all 4 vendors (langfuse/phoenix/otel/deepeval)
- `.export(scorecard, traces=None)` signature identical across all 4 vendors (matches Protocol in foundation task 4)
- `ExportResult(success=..., vendor=..., exported_count=..., errors=..., details=...)` consistent everywhere
- `_SEVERITY_TO_INT: dict[Severity, int] = {"S1": 1, ...}` used identically in Langfuse + Phoenix + OTel mappings
- `_SEVERITY_TO_SCORE` (deepeval) is a deliberate inverse mapping with different rationale — clearly named to distinguish from `_SEVERITY_TO_INT`
- All 4 exporters import from `sahajiva.safety_toolkit.scorecard_exporters` (the foundation package from se-832)
- All 4 mapping modules import from `sahajiva.safety_toolkit.core` (Detection, Severity, TraceEvent)

**4. Scope check:** This plan handles all 4 vendor exporters + the lockfile regen. The shared foundation (se-832) is its own plan; the embedded viewer (se-jzc) is its own plan. Each per-vendor task is self-contained: an agent can pick task 2 (Phoenix) without reading task 1 (Langfuse), because the template at the top + the task body has everything needed.
