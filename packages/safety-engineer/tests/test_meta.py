# SPDX-License-Identifier: Apache-2.0
"""The meta-package reports its own version and installs a working base."""

from __future__ import annotations

import importlib
import importlib.metadata as md

import pytest

import safety_engineer.meta as meta


def test_version_is_the_installed_distribution_version() -> None:
    assert meta.__version__ == md.version("safety-engineer")


@pytest.mark.parametrize(
    "module",
    [
        "safety_engineer.core",
        "safety_engineer.evaluators.adversarial",
        "safety_engineer.evaluators.persona_driven",
        "safety_engineer.judges.rule",
        "safety_engineer.scenarios.tooling",
        "safety_engineer.scorecard",
    ],
)
def test_base_install_provides_the_evaluation_modules(module: str) -> None:
    importlib.import_module(module)


def test_base_requirements_are_the_two_evaluators_only() -> None:
    requires = md.requires("safety-engineer") or []
    base = sorted(r for r in requires if "extra ==" not in r)
    assert [r.split(">=")[0] for r in base] == [
        "safety-engineer-evaluators-adversarial",
        "safety-engineer-evaluators-persona-driven",
    ]
