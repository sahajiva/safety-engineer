# SPDX-License-Identifier: Apache-2.0

"""DeepEvalExporter -- maps a Scorecard to deepeval TestRun shape.

Implementation note: deepeval's TestRun and its API test-case models are
internal SDK types that may move across releases. Imports are local so that
importing this module stays cheap.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from sahajiva.safety_toolkit.core import Scorecard, TraceEvent
from sahajiva.safety_toolkit.scorecard_exporters import ExportResult

from sahajiva.safety_toolkit.exporters.deepeval._mapping import detection_to_test_case_dict

if TYPE_CHECKING:
    from deepeval.test_run import TestRun
    from deepeval.test_run.api import LLMApiTestCase


def _test_run_factory() -> TestRun:
    """Create an empty deepeval TestRun."""
    from deepeval.test_run import TestRun  # local import

    # model_validate: pyright cannot see the defaults on TestRun's aliased fields.
    return TestRun.model_validate({})


def _to_api_test_case(payload: dict[str, Any]) -> LLMApiTestCase:
    """Build the deepeval model a TestRun holds from a mapping payload."""
    from deepeval.test_run.api import LLMApiTestCase  # local import

    # Keys are deepeval's aliases. model_validate for the same typing reason as above.
    return LLMApiTestCase.model_validate(
        {
            "name": payload["name"],
            "input": payload["input"],
            "actualOutput": payload["actual_output"],
            "expectedOutput": payload["expected_output"],
            "success": False,
            "metricsData": payload["metrics_data"],
            "metadata": payload["metadata"],
        }
    )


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
        pair). The Detection's evidence + judge metadata go into
        the TestCase's actual_output for inline rendering.
        """
        del traces  # deepeval doesn't model multi-turn traces

        test_run = _test_run_factory()
        for detection in scorecard.detections:
            test_case = _to_api_test_case(detection_to_test_case_dict(detection))
            test_run.add_test_case(test_case)

        return ExportResult(
            success=True,
            vendor=self.vendor,
            exported_count=len(scorecard.detections),
            errors=[],
            details={"test_run": test_run},
        )
