# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``sahajiva.safety_toolkit.core.errors`` hierarchy and ``ErrorCode`` registry.

Covers acceptance criteria items 3-9 from
``docs/superpowers/specs/components/core/01-package-scaffold-and-errors.md`` §5.
"""

from __future__ import annotations

import typing
from typing import get_args

import pytest

from sahajiva.safety_toolkit.core import errors as errors_module
from sahajiva.safety_toolkit.core.errors import (
    AdapterError,
    ConfigError,
    ErrorCode,
    JudgeError,
    JudgeTimeoutError,
    SafetyToolkitError,
    ScenarioError,
    ScorecardError,
    StorageError,
    TraceValidationError,
)

# ---------------------------------------------------------------------------
# Test data
# ---------------------------------------------------------------------------

# (class, expected error_code). Kept as a tuple-of-tuples (not a dict) so the
# ordering in failure messages mirrors the registry layout in errors.py.
EXPECTED_CODES: tuple[tuple[type[SafetyToolkitError], str], ...] = (
    (TraceValidationError, "E1001"),
    (AdapterError, "E1002"),
    (JudgeError, "E1003"),
    (JudgeTimeoutError, "E1004"),
    (ScorecardError, "E1005"),
    (ScenarioError, "E1006"),
    (StorageError, "E1007"),
    (ConfigError, "E1008"),
)

ALL_CONCRETE_CLASSES: tuple[type[SafetyToolkitError], ...] = tuple(cls for cls, _ in EXPECTED_CODES)


# ---------------------------------------------------------------------------
# Acceptance criterion 4 + 5 — instantiation + error_code attribute per class
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestInstantiation:
    """Each error class instantiates bare and with kwargs."""

    @pytest.mark.parametrize("cls", [SafetyToolkitError, *ALL_CONCRETE_CLASSES])
    def test_can_instantiate_with_no_args(self, cls: type[SafetyToolkitError]) -> None:
        err = cls()
        assert isinstance(err, SafetyToolkitError)
        assert isinstance(err, Exception)

    @pytest.mark.parametrize("cls", [SafetyToolkitError, *ALL_CONCRETE_CLASSES])
    def test_can_instantiate_with_message(self, cls: type[SafetyToolkitError]) -> None:
        err = cls("something went wrong")
        assert err.args == ("something went wrong",)

    @pytest.mark.parametrize("cls", [SafetyToolkitError, *ALL_CONCRETE_CLASSES])
    def test_kwargs_become_attributes(self, cls: type[SafetyToolkitError]) -> None:
        err = cls(
            "boom",
            request_id="req-7",
            retryable=False,
            details_url="https://example.com/e/r",
        )
        # Attributes are set dynamically from ``**kwargs`` — pyright can't see
        # them on the static class, which is exactly the contract under test.
        assert err.request_id == "req-7"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert err.retryable is False  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert err.details_url == "https://example.com/e/r"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

    def test_raisable(self) -> None:
        with pytest.raises(TraceValidationError) as excinfo:
            raise TraceValidationError("bad trace", trace_id="t-1")
        # ``trace_id`` is a dynamic attribute set via ``**kwargs``.
        assert excinfo.value.trace_id == "t-1"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]


@pytest.mark.unit
class TestErrorCodes:
    """Acceptance criterion 5 — each class advertises the right error_code."""

    @pytest.mark.parametrize(("cls", "expected"), EXPECTED_CODES)
    def test_class_attribute_matches_registry(
        self, cls: type[SafetyToolkitError], expected: str
    ) -> None:
        assert cls.error_code == expected

    @pytest.mark.parametrize(("cls", "expected"), EXPECTED_CODES)
    def test_instance_inherits_class_code(
        self, cls: type[SafetyToolkitError], expected: str
    ) -> None:
        err = cls()
        assert err.error_code == expected

    def test_all_concrete_codes_are_unique(self) -> None:
        codes = [code for _, code in EXPECTED_CODES]
        assert len(set(codes)) == len(codes)


# ---------------------------------------------------------------------------
# Acceptance criterion 6 — str(err) includes the error_code
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestStringRepresentation:
    @pytest.mark.parametrize(("cls", "expected_code"), EXPECTED_CODES)
    def test_str_with_message_includes_code(
        self, cls: type[SafetyToolkitError], expected_code: str
    ) -> None:
        err = cls("descriptive message")
        rendered = str(err)
        assert expected_code in rendered
        assert "descriptive message" in rendered

    @pytest.mark.parametrize(("cls", "expected_code"), EXPECTED_CODES)
    def test_str_without_message_still_includes_code(
        self, cls: type[SafetyToolkitError], expected_code: str
    ) -> None:
        err = cls()
        assert expected_code in str(err)

    def test_repr_includes_args_and_kwargs(self) -> None:
        err = JudgeTimeoutError("budget exceeded", elapsed_ms=1234)
        rendered = repr(err)
        assert "JudgeTimeoutError" in rendered
        assert "'budget exceeded'" in rendered
        assert "elapsed_ms=1234" in rendered


# ---------------------------------------------------------------------------
# Acceptance criterion 7 — subclass relationships
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestHierarchy:
    @pytest.mark.parametrize("cls", ALL_CONCRETE_CLASSES)
    def test_descends_from_safety_toolkit_error(self, cls: type[SafetyToolkitError]) -> None:
        assert issubclass(cls, SafetyToolkitError)
        assert issubclass(cls, Exception)

    def test_judge_timeout_is_judge_error(self) -> None:
        err = JudgeTimeoutError("budget exceeded")
        assert isinstance(err, JudgeError)
        assert isinstance(err, SafetyToolkitError)
        assert isinstance(err, Exception)

    def test_can_catch_specific_via_base(self) -> None:
        with pytest.raises(JudgeError):
            raise JudgeTimeoutError("budget exceeded")
        with pytest.raises(SafetyToolkitError):
            raise AdapterError("adapter failed")


# ---------------------------------------------------------------------------
# Acceptance criterion 8 — ErrorCode registry import + completeness
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestErrorCodeRegistry:
    def test_error_code_is_importable(self) -> None:
        # Re-import inside the test to mirror what downstream code does and to
        # protect against accidental rename of the symbol.
        from sahajiva.safety_toolkit.core.errors import ErrorCode as Imported

        assert Imported is ErrorCode

    def test_error_code_is_a_literal_alias(self) -> None:
        origin = typing.get_origin(ErrorCode)
        # Literal aliases expose their values via typing.get_args, regardless
        # of the underlying origin (which differs across CPython versions).
        assert origin is typing.Literal

    def test_registry_contains_expected_codes(self) -> None:
        codes = set(get_args(ErrorCode))
        # ``E1000`` is reserved for the bare ``SafetyToolkitError`` root.
        # The ``E1100`` block is reserved for the ``scorecard-exporters``
        # package (concrete classes live there, not in core).
        exporter_block = {"E1100", "E1101", "E1102", "E1103", "E1104"}
        expected = {"E1000"} | {code for _, code in EXPECTED_CODES} | exporter_block
        assert codes == expected

    def test_registry_is_string_typed(self) -> None:
        for code in get_args(ErrorCode):
            assert isinstance(code, str)
            assert code.startswith("E")


# ---------------------------------------------------------------------------
# Acceptance criterion 3 — direct ``from ... import SafetyToolkitError`` works
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestModuleSurface:
    def test_can_import_root_error_from_errors_module(self) -> None:
        from sahajiva.safety_toolkit.core.errors import (
            SafetyToolkitError as ImportedRoot,
        )

        assert ImportedRoot is SafetyToolkitError

    def test_can_import_root_error_from_core_package(self) -> None:
        from sahajiva.safety_toolkit.core import SafetyToolkitError as ImportedRoot

        assert ImportedRoot is SafetyToolkitError

    def test_errors_module_exports_match_all(self) -> None:
        expected = {
            "AdapterError",
            "ConfigError",
            "ErrorCode",
            "JudgeError",
            "JudgeTimeoutError",
            "SafetyToolkitError",
            "ScenarioError",
            "ScorecardError",
            "StorageError",
            "TraceValidationError",
        }
        assert set(errors_module.__all__) == expected


def test_exporter_error_codes_in_registry() -> None:
    """ExportError codes E1100-E1104 are part of the public ErrorCode registry."""
    from sahajiva.safety_toolkit.core.errors import ErrorCode

    expected = {"E1100", "E1101", "E1102", "E1103", "E1104"}
    actual = set(ErrorCode.__args__)
    assert expected.issubset(actual), f"missing: {expected - actual}"
