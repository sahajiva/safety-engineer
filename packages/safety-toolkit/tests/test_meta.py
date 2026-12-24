# SPDX-License-Identifier: Apache-2.0
"""The meta-package reports its own version and installs a working base."""

from __future__ import annotations

import importlib
import importlib.metadata as md

import pytest

import sahajiva.safety_toolkit.meta as meta


def test_version_is_the_installed_distribution_version() -> None:
    assert meta.__version__ == md.version("sahajiva-safety-toolkit")


@pytest.mark.parametrize(
    "module",
    [
        "sahajiva.safety_toolkit.core",
        "sahajiva.safety_toolkit.evaluators.adversarial",
        "sahajiva.safety_toolkit.evaluators.persona_driven",
        "sahajiva.safety_toolkit.judges.rule",
        "sahajiva.safety_toolkit.scenarios.tooling",
        "sahajiva.safety_toolkit.scorecard",
    ],
)
def test_base_install_provides_the_evaluation_modules(module: str) -> None:
    importlib.import_module(module)


def test_base_requirements_are_the_two_evaluators_only() -> None:
    requires = md.requires("sahajiva-safety-toolkit") or []
    base = sorted(r for r in requires if "extra ==" not in r)
    assert [r.split(">=")[0] for r in base] == [
        "sahajiva-safety-toolkit-evaluators-adversarial",
        "sahajiva-safety-toolkit-evaluators-persona-driven",
    ]
