# SPDX-License-Identifier: Apache-2.0
"""Process-wide registry accessor.

App boundaries (CLI entry points, server startup, test fixtures) call
:func:`install_registry` once; consumer code calls :func:`current_registry`
to dependency-inject the wired Registry. Tests use :func:`reset_registry`
to start fresh.

The OSS framework uses a module-global. hosted deployments may instead
swap in a per-request registry via a contextvar; that wiring lives in
the hosted layer (out of scope here).
"""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry.protocols import Registry

__all__ = ["current_registry", "install_registry", "reset_registry"]

_installed: Registry | None = None


def install_registry(registry: Registry) -> None:
    """Install the process-wide registry. Last call wins."""
    global _installed
    _installed = registry


def current_registry() -> Registry:
    """Return the installed registry. Raises if none is wired."""
    if _installed is None:
        raise RuntimeError("no registry installed; call install_registry(...) at app startup")
    return _installed


def reset_registry() -> None:
    """Clear the installed registry. Test helper; production code does not call this."""
    global _installed
    _installed = None
