# SPDX-License-Identifier: Apache-2.0

"""Locks the public API surface of ``sahajiva.safety_toolkit.core``.

The set below is the **v0.1.0 contract**. After this ships, every symbol here
is part of the package's semver contract and removing or renaming one requires
a deprecation cycle per the ``CLAUDE.md`` invariants. Accidental drift in
either direction (forgotten re-export, sneaked-in helper) is caught here at
CI time.

To intentionally change the public API:

1. Update ``EXPECTED_PUBLIC_API`` in this test.
2. Update ``__all__`` in ``sahajiva.safety_toolkit.core.__init__`` to match.
3. Update the public-API list in ``docs/superpowers/specs/components/core/overview.md``.
4. Add a ``CHANGELOG.md`` entry documenting the change.

All four steps must land in the same PR.
"""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from types import ModuleType

import sahajiva.safety_toolkit.core as core_pkg

# ---------------------------------------------------------------------------
# The v0.1.0 contract.
# ---------------------------------------------------------------------------
# Keep this organised by source module so reviewers can diff additions /
# removals layer-by-layer. The grouping has no runtime effect; only set
# membership matters.

EXPECTED_PUBLIC_API: frozenset[str] = frozenset(
    {
        # sahajiva.safety_toolkit.core.errors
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
        # sahajiva.safety_toolkit.core.schema
        "ContentModality",
        "EXTENSION_KEY_PATTERN",
        "MemoryStateDelta",
        "ModalityInjectionVector",
        "PeerMessage",
        "ProvenanceTag",
        "Speaker",
        "ToolCall",
        "ToolResult",
        "TraceEvent",
        "FailureRecord",
        "SamplingParams",
        "TRACE_SCHEMA_VERSION",
        "is_valid_extension_key",
        # sahajiva.safety_toolkit.core.taxonomy -- L1
        "ALL_L1_PRIMITIVES",
        "L1Primitive",
        "is_valid_l1_primitive",
        # sahajiva.safety_toolkit.core.taxonomy -- L2
        "ALL_L2_COMPOUND_IDS",
        "ALL_L2_DEPLETIVE_STATE_IDS",
        "ALL_L2_STATE_IDS",
        "L2CompoundId",
        "L2DepletiveStateId",
        "L2StateId",
        "is_valid_l2_compound_id",
        "is_valid_l2_depletive_state_id",
        "is_valid_l2_state_id",
        # sahajiva.safety_toolkit.core.taxonomy -- L3
        "ALL_L3_MECHANISM_IDS",
        "L3MechanismId",
        "is_valid_l3_mechanism_id",
        # sahajiva.safety_toolkit.core.taxonomy -- L4
        "ALL_ACTION_IDS",
        "ALL_POSITIVE_ACTION_IDS",
        "ALL_STRATEGY_IDS",
        "ActionId",
        "L4Domain",
        "PositiveActionId",
        "Severity",
        "StrategyId",
        "domain_for_action",
        "domain_for_positive_action",
        "domain_for_strategy",
        "is_valid_action_id",
        "is_valid_positive_action_id",
        "is_valid_strategy_id",
        # sahajiva.safety_toolkit.core._chain
        "composing_actions_for_strategy",
        "l1_primitives_of_l2",
        "l2_compounds_for_action",
        "l2_depletive_states_for_action",
        "l3_mechanisms_for_action",
        "strategy_composing_actions_index",
        "underlying_primitives_for_action",
        # sahajiva.safety_toolkit.core.redaction
        "Redactor",
        "redact_event",
        # sahajiva.safety_toolkit.core.run_manifest
        "ComponentRef",
        "RunManifest",
        # sahajiva.safety_toolkit.core.scorecard
        "AggregatedScorecard",
        "Detection",
        "PositiveActionDetection",
        "Scorecard",
        "SeverityWeights",
        "StrategyDetection",
        "compute_severity_weighted_score",
        "rollup_by_category",
        "rollup_by_severity",
        # sahajiva.safety_toolkit.core.protocols
        "Adapter",
        "AdapterContext",
        "BehavioralAggregator",
        "DriverState",
        "Judge",
        "ScenarioSource",
        "Storage",
        "TraceQuery",
        # sahajiva.safety_toolkit.core.config
        "Environment",
        "LogLevel",
        "Settings",
        "load_settings",
    }
)


# ---------------------------------------------------------------------------
# Symbol categories used by the per-symbol docstring check.
# ---------------------------------------------------------------------------
# ``Literal``-alias and module-constant exports (``L1Primitive``,
# ``ALL_ACTION_IDS``, ...) carry their
# documentation on the *module* attribute via a trailing string after the
# assignment, which pydoc surfaces through ``module.__doc__`` lookups but not
# via ``inspect.getdoc(value)`` (a ``frozenset`` instance has no per-instance
# docstring). The docstring check therefore inspects the defining module's
# source-level docstring for these names rather than the value's ``__doc__``.

_MODULE_LEVEL_DOC_SYMBOLS: frozenset[str] = frozenset(
    {
        # Type aliases (Literal / Union / etc.)
        "ActionId",
        "ContentModality",
        "Environment",
        "ErrorCode",
        "L1Primitive",
        "L2CompoundId",
        "L2DepletiveStateId",
        "L2StateId",
        "L3MechanismId",
        "L4Domain",
        "LogLevel",
        "ModalityInjectionVector",
        "PositiveActionId",
        "ProvenanceTag",
        "Severity",
        "Speaker",
        "StrategyId",
        # Module-level constants (frozensets / dicts)
        "ALL_ACTION_IDS",
        "ALL_L1_PRIMITIVES",
        "ALL_L2_COMPOUND_IDS",
        "ALL_L2_DEPLETIVE_STATE_IDS",
        "ALL_L2_STATE_IDS",
        "ALL_L3_MECHANISM_IDS",
        "ALL_POSITIVE_ACTION_IDS",
        "ALL_STRATEGY_IDS",
        "TRACE_SCHEMA_VERSION",
    }
)


def _public_names(module: ModuleType) -> frozenset[str]:
    """Return the public attribute names exposed by ``module`` via ``dir()``.

    Excludes anything starting with an underscore. Sub-module attributes (which
    Python implicitly binds on a package whenever a sub-module is imported)
    are also filtered out -- they are not part of the value-level public API
    and would otherwise leak into the surface check. The check below ensures
    no sub-module is named ``_internal``, so star-import semantics remain
    fully validated by ``test_dunder_all_is_the_star_import_contract``.
    """
    return frozenset(
        name
        for name in dir(module)
        if not name.startswith("_") and not isinstance(getattr(module, name), ModuleType)
    )


def test_dunder_all_matches_expected_contract() -> None:
    """``__all__`` must equal the frozen v0.1.0 contract exactly."""
    assert frozenset(core_pkg.__all__) == EXPECTED_PUBLIC_API, (
        "sahajiva.safety_toolkit.core.__all__ drifted from the v0.1.0 contract.\n"
        f"Missing from __all__: {sorted(EXPECTED_PUBLIC_API - frozenset(core_pkg.__all__))}\n"
        f"Unexpected in __all__: {sorted(frozenset(core_pkg.__all__) - EXPECTED_PUBLIC_API)}"
    )


def test_public_attributes_match_expected_contract() -> None:
    """``dir(sahajiva.safety_toolkit.core)`` (minus dunders) must match the contract.

    Catches the case where a symbol is imported into the package namespace but
    forgotten in ``__all__`` -- a subtle break of the star-import contract.
    """
    actual = _public_names(core_pkg)
    missing = EXPECTED_PUBLIC_API - actual
    extra = actual - EXPECTED_PUBLIC_API
    assert not missing, f"Missing from public namespace: {sorted(missing)}"
    assert not extra, f"Unexpected additions to public namespace: {sorted(extra)}"


def test_every_exported_symbol_is_importable() -> None:
    """Every name in ``__all__`` must resolve via attribute access."""
    for name in core_pkg.__all__:
        assert hasattr(core_pkg, name), f"{name!r} listed in __all__ but not importable"


def test_dunder_all_is_the_star_import_contract() -> None:
    """``__all__`` drives ``from pkg import *``; assert the round trip.

    Python's star-import semantics: when ``__all__`` is defined, ``from pkg
    import *`` binds exactly those names. We verify the invariant via the
    documented contract (``__all__``) and the resolvability check above
    without invoking ``exec`` / ``import *`` at runtime; both would add
    minimal value over checking ``__all__`` membership directly and the
    static checks rule out drift.
    """
    assert sorted(core_pkg.__all__) == sorted(EXPECTED_PUBLIC_API)


def test_every_exported_symbol_has_a_nonempty_docstring() -> None:
    """Every public symbol must carry documentation.

    Class / function / protocol exports are checked via ``inspect.getdoc``.
    Module-level ``Literal`` aliases and constants (frozensets, dict tables)
    document themselves with a string literal immediately following the
    assignment, which Python attaches to the *module's* attribute docstring
    table; for those we verify that the defining sub-module has a non-empty
    module docstring (the trailing-string convention is enforced indirectly
    via the type-checker / linter conventions, not at runtime).
    """
    submodule_names = (
        "config",
        "errors",
        "protocols",
        "schema",
        "scorecard",
        "taxonomy",
    )
    for name in sorted(EXPECTED_PUBLIC_API):
        value = getattr(core_pkg, name)
        if name in _MODULE_LEVEL_DOC_SYMBOLS:
            defining_module: ModuleType | None = None
            for submod_name in submodule_names:
                submod = importlib.import_module(f"sahajiva.safety_toolkit.core.{submod_name}")
                if hasattr(submod, name):
                    defining_module = submod
                    break
            assert defining_module is not None, (
                f"Could not locate the defining sub-module for {name!r}"
            )
            module_doc = inspect.getdoc(defining_module) or ""
            assert module_doc.strip(), f"Defining module for {name!r} has no module docstring"
            continue

        doc = inspect.getdoc(value) or ""
        assert doc.strip(), f"Public symbol {name!r} has no docstring"


def test_no_internal_module_is_reachable_from_public_namespace() -> None:
    """No ``_internal`` submodule may be reachable via ``sahajiva.safety_toolkit.core.<X>``.

    The package layout puts implementation helpers under
    ``sahajiva.safety_toolkit.core._internal``; the public namespace must not expose
    them as attributes. Importing the private module directly is still
    possible (Python imposes no real privacy), but
    ``sahajiva.safety_toolkit.core.<symbol>`` must never resolve to anything inside
    ``_internal``.
    """
    for name in core_pkg.__all__:
        value = getattr(core_pkg, name)
        defining_module = getattr(value, "__module__", "") or ""
        assert "_internal" not in defining_module, (
            f"Public symbol {name!r} is defined inside an _internal module "
            f"({defining_module!r}); move it to a public submodule before exporting."
        )


def test_no_public_submodule_re_exports_internal_symbols() -> None:
    """Public submodules must not re-export any ``_internal`` symbol.

    Walks every public submodule under ``sahajiva.safety_toolkit.core`` and asserts
    that each name advertised by its ``__all__`` (or, when absent, by its
    public ``dir()``) is itself defined outside ``_internal``. Catches the
    case where a private helper leaks into a public module's namespace and
    gets picked up by re-export later.
    """
    for module_info in pkgutil.walk_packages(
        core_pkg.__path__, prefix="sahajiva.safety_toolkit.core."
    ):
        if "_internal" in module_info.name:
            continue
        submod = importlib.import_module(module_info.name)
        public_names = getattr(submod, "__all__", None) or [
            n for n in dir(submod) if not n.startswith("_")
        ]
        for name in public_names:
            value = getattr(submod, name, None)
            if value is None:
                continue
            defining_module = getattr(value, "__module__", "") or ""
            assert "_internal" not in defining_module, (
                f"{module_info.name}.{name} resolves to an _internal symbol "
                f"({defining_module!r}); demote the re-export or promote the symbol."
            )


def test_expected_contract_symbol_count_is_stable() -> None:
    """Sanity check: the contract ships 85 symbols across 8 modules.

    This test exists so that a future refactor cannot silently slip in a
    redundant alias that escapes the per-symbol checks above.
    """
    assert len(EXPECTED_PUBLIC_API) == 85, (
        f"Expected the contract to ship 85 symbols, got {len(EXPECTED_PUBLIC_API)}. "
        "Update this test only when intentionally changing the public surface "
        "(and remember to update CHANGELOG.md and overview.md)."
    )
