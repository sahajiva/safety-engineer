# SPDX-License-Identifier: Apache-2.0
"""Importing sahajiva.safety_toolkit.core.taxonomy emits a DeprecationWarning."""

from __future__ import annotations

import importlib
import warnings


def test_taxonomy_module_emits_deprecation_warning() -> None:
    """Reloading the module fires the module-level DeprecationWarning."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        import sahajiva.safety_toolkit.core.taxonomy as tx

        importlib.reload(tx)

    deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    assert deprecations, "expected DeprecationWarning on taxonomy module reload"
    assert "sahajiva.safety_toolkit.core.registry" in str(deprecations[0].message)


def test_deprecation_warning_names_replacement() -> None:
    """The warning message points callers at the registry code subtypes."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        import sahajiva.safety_toolkit.core.taxonomy as tx

        importlib.reload(tx)

    deprecations = [w for w in caught if issubclass(w.category, DeprecationWarning)]
    msg = str(deprecations[0].message)
    assert "L4ActionCode" in msg or "L1Code" in msg, (
        "deprecation message must name the replacement types"
    )
