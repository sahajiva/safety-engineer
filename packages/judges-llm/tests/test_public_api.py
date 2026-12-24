# SPDX-License-Identifier: Apache-2.0
"""Locks the public API surface of sahajiva.safety_toolkit.judges.llm."""

from __future__ import annotations

import sahajiva.safety_toolkit.judges.llm as pkg

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        "BundledDomain",
        "CompositeJudge",
        "JudgeBudgetExceeded",
        "JudgeLLMClient",
        "JudgeProviderError",
        "LLMJudgeBase",
        "Manifest",
        "ManifestCollisionError",
        "ManifestDrivenLLMJudge",
        "ManifestRegistry",
        "MalformedJsonError",
        "MetaInjectionViolation",
        "UnscoredJudgement",
        "UnscoredLedger",
        "UnscoredReason",
        "build_prompt",
        "bundled_llm_judges",
        "evaluate_pre_filter",
        "is_priced",
        "load_manifest_yaml",
        "registered_llm_judges",
        "select_relevant_context",
        "validate_response_against_trace",
    }
)


def test_dunder_all_matches_expected_contract() -> None:
    assert frozenset(pkg.__all__) == EXPECTED_PUBLIC_API


def test_every_symbol_is_importable_from_package() -> None:
    for name in EXPECTED_PUBLIC_API:
        assert hasattr(pkg, name), f"missing: {name}"


def test_safety_toolkit_namespace_has_no_dunder_init() -> None:
    """PEP 420 namespace package invariant."""
    from pathlib import Path

    assert pkg.__file__ is not None
    # sahajiva/safety_toolkit/judges/llm -> sahajiva/safety_toolkit
    pkg_dir = Path(pkg.__file__).parent.parent.parent
    assert not (pkg_dir / "__init__.py").exists(), f"PEP 420 violated: __init__.py at {pkg_dir}"
    judges_dir = pkg_dir / "judges"
    assert not (judges_dir / "__init__.py").exists(), (
        f"PEP 420 violated: __init__.py at {judges_dir}"
    )
