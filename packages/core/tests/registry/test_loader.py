# SPDX-License-Identifier: Apache-2.0
"""Entry-point discovery for customer taxonomy packs."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from unittest.mock import patch

from sahajiva.safety_toolkit.core.registry.loader import (
    EntryPointLoadError,
    discover_taxonomy_entry_points,
)


class _FakeEP:
    """Mimics importlib.metadata.EntryPoint."""

    def __init__(self, name: str, dist_name: str, loader_result: object) -> None:
        self.name = name
        self._loader_result = loader_result
        self.dist = type("D", (), {"name": dist_name})

    def load(self) -> object:
        if isinstance(self._loader_result, BaseException):
            raise self._loader_result
        return self._loader_result


def _entry_points(group: str, fakes: list[_FakeEP]) -> object:
    del group

    class _Group:
        def select(self, *, group: str) -> Iterable[_FakeEP]:
            del group
            return fakes

    return _Group()


def test_no_entry_points_returns_empty(tmp_path: Path) -> None:
    del tmp_path
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", []),
    ):
        result = discover_taxonomy_entry_points()
    assert result == []


def test_entry_point_returning_path_is_collected(tmp_path: Path) -> None:
    fake = _FakeEP("data", "acme-test-pack", lambda: tmp_path)
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", [fake]),
    ):
        result = discover_taxonomy_entry_points()
    assert result == [("acme-test-pack", tmp_path)]


def test_entry_point_returning_string_is_coerced(tmp_path: Path) -> None:
    fake = _FakeEP("data", "acme-test-pack", lambda: str(tmp_path))
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", [fake]),
    ):
        result = discover_taxonomy_entry_points()
    assert result == [("acme-test-pack", tmp_path)]


def test_entry_point_returning_path_directly_is_accepted(tmp_path: Path) -> None:
    """If an EP resolves to a Path object (not a callable returning one), accept it."""
    fake = _FakeEP("data", "acme-test-pack", tmp_path)
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", [fake]),
    ):
        result = discover_taxonomy_entry_points()
    assert result == [("acme-test-pack", tmp_path)]


def test_entry_point_returning_nonexistent_directory_raises() -> None:
    fake = _FakeEP("data", "broken-pack", lambda: Path("/does/not/exist/at/all"))
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", [fake]),
    ):
        try:
            discover_taxonomy_entry_points()
        except EntryPointLoadError as exc:
            assert "broken-pack" in str(exc)
        else:
            raise AssertionError("expected EntryPointLoadError")


def test_entry_point_load_failure_raises() -> None:
    fake = _FakeEP("data", "broken-pack", ImportError("boom"))
    with patch(
        "sahajiva.safety_toolkit.core.registry.loader.entry_points",
        return_value=_entry_points("sahajiva.safety_toolkit.taxonomy.entities", [fake]),
    ):
        try:
            discover_taxonomy_entry_points()
        except EntryPointLoadError as exc:
            assert "broken-pack" in str(exc)
        else:
            raise AssertionError("expected EntryPointLoadError")
