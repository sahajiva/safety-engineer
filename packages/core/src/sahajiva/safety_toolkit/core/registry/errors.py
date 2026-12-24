# SPDX-License-Identifier: Apache-2.0
"""Registry error hierarchy.

All registry exceptions descend from :class:`TaxonomyError`, which itself
subclasses the package-wide :class:`SafetyToolkitError`. This keeps
registry failures catchable as a group while still allowing callers to
distinguish lookup misses from collisions.
"""

from __future__ import annotations

from uuid import UUID

from sahajiva.safety_toolkit.core.errors import SafetyToolkitError

__all__ = [
    "TaxonomyCollisionError",
    "TaxonomyError",
    "TaxonomyNamespaceError",
    "TaxonomyNotFoundError",
    "TaxonomyValidationError",
]


class TaxonomyError(SafetyToolkitError):
    """Base class for registry errors."""


class TaxonomyCollisionError(TaxonomyError):
    """A UUID or code already exists in the registry."""

    def __init__(
        self,
        message: str,
        *,
        offending_code: str | None = None,
        existing_uuid: UUID | None = None,
    ) -> None:
        super().__init__(message)
        self.offending_code = offending_code
        self.existing_uuid = existing_uuid


class TaxonomyNotFoundError(TaxonomyError):
    """No registry entry matches the given UUID or code."""

    def __init__(self, message: str, *, query: str | UUID) -> None:
        super().__init__(message)
        self.query = query


class TaxonomyValidationError(TaxonomyError):
    """A registry entry failed structural validation."""

    def __init__(
        self,
        message: str,
        *,
        file_path: str | None = None,
        line: int | None = None,
    ) -> None:
        super().__init__(message)
        self.file_path = file_path
        self.line = line


class TaxonomyNamespaceError(TaxonomyError):
    """Customer registration attempted to use the bundled namespace."""

    def __init__(self, message: str, *, attempted_code: str) -> None:
        super().__init__(message)
        self.attempted_code = attempted_code
