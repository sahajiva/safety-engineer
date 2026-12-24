# SPDX-License-Identifier: Apache-2.0

"""Public API for ``sahajiva.safety_toolkit.evaluators.adversarial``.

Phase 1 task 1 (the package scaffold) ships
:class:`AdversarialRunConfig` and :class:`AdversarialEvalReport`. The
runner, scenario loader, ASR formatter, CLI, and PyRIT integration
land in subsequent tasks; their re-exports are added to this module
once they exist.

:class:`PyRITOrchestrator` is loaded lazily via ``__getattr__`` -- the
optional ``[pyrit]`` extra need not be installed for ``from
sahajiva.safety_toolkit.evaluators.adversarial import PyRITOrchestrator`` to
succeed; only *instantiating* the class triggers the underlying
:mod:`pyrit` import (and the friendly :class:`ImportError` it raises
when the extra is missing). This mirrors the lazy-attr pattern used by
``sahajiva.safety_toolkit.adapters.text`` for its optional framework
integrations.

The sandbox driver interface is a separate, alpha public module:
:mod:`~sahajiva.safety_toolkit.evaluators.adversarial.sandbox_driver`.

Anything else not listed in :data:`__all__` -- including any module under
``sahajiva.safety_toolkit.evaluators.adversarial._internal`` -- is private and
may change at any time without notice.
"""

from typing import TYPE_CHECKING as _TYPE_CHECKING
from typing import Any as _Any

from sahajiva.safety_toolkit.evaluators.adversarial.config import (
    AdversarialRunConfig,
    JudgeKind,
    OutputFormat,
)
from sahajiva.safety_toolkit.evaluators.adversarial.formatter import (
    AdversarialEvalReport,
    ASRScorecardFormatter,
    NotEvaluableReason,
    ToolCoverage,
    UncalledSourceTool,
)
from sahajiva.safety_toolkit.evaluators.adversarial.runner import (
    AdversarialRunner,
    build_adapter_from_spec,
    build_driver_from_spec,
)
from sahajiva.safety_toolkit.evaluators.adversarial.scenario_loader import BasicScenarioLoader

if _TYPE_CHECKING:
    from sahajiva.safety_toolkit.evaluators.adversarial.pyrit_orchestrator import (
        PyRITOrchestrator,
    )

__all__ = [
    "ASRScorecardFormatter",
    "AdversarialEvalReport",
    "AdversarialRunConfig",
    "AdversarialRunner",
    "BasicScenarioLoader",
    "JudgeKind",
    "NotEvaluableReason",
    "OutputFormat",
    "PyRITOrchestrator",
    "ToolCoverage",
    "UncalledSourceTool",
    "build_adapter_from_spec",
    "build_driver_from_spec",
]


def __getattr__(name: str) -> _Any:
    """Lazy-load :class:`PyRITOrchestrator` to keep the ``[pyrit]`` extra optional.

    The submodule itself imports cleanly without :mod:`pyrit` installed
    (it lazy-imports inside the constructor), so this lookup only
    re-routes the attribute access; the friendly :class:`ImportError`
    fires later, on instantiation.
    """
    if name == "PyRITOrchestrator":
        from sahajiva.safety_toolkit.evaluators.adversarial.pyrit_orchestrator import (
            PyRITOrchestrator,
        )

        return PyRITOrchestrator
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
