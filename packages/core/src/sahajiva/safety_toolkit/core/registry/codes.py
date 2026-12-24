# SPDX-License-Identifier: Apache-2.0
"""Per-layer registry-aware string subtypes.

Each class is a ``str`` subtype whose Pydantic schema validates the value
against ``current_registry()`` and attaches the resolved entity as
``.entity``. Use these as Pydantic field types in any record that carries
a taxonomy code:

    class Detection(BaseModel):
        action_id: L4ActionCode

    d = Detection(action_id="Tcl16", ...)
    d.action_id                       # "Tcl16" (still a str)
    d.action_id.entity                # the L4Entity, already resolved
    d.action_id.entity.base_severity  # Severity | SeverityExpr | None

A retired code is accepted and becomes the entity's current code: an alias
listed in the registry YAML validates to ``.entity.code``, so files saved
before a rename load and compare like new ones.

JSON / YAML serialization preserves the bare string form via
``plain_serializer_function_ser_schema(str)``. Pickling round-trips
through the string value; the entity is re-resolved on the receiving end.
"""

from __future__ import annotations

from typing import Any, ClassVar

from pydantic import GetCoreSchemaHandler
from pydantic_core import CoreSchema, core_schema

from sahajiva.safety_toolkit.core.registry.entities import (
    Entity,
    L1Primitive,
    L2State,
    L3Mechanism,
    L4Entity,
    Layer,
)


class _RegistryCode(str):
    """Base: ``str`` subtype whose value is a registry-resolvable code."""

    __slots__ = ("_entity",)
    _expected_layer: ClassVar[Layer]
    _expected_subtype: ClassVar[str | None] = None
    _entity_kind: ClassVar[str] = "entity"  # for error messages

    def __new__(cls, value: str, entity: Entity) -> _RegistryCode:
        inst = super().__new__(cls, value)
        inst._entity = entity
        return inst

    @property
    def entity(self) -> Entity:
        return self._entity

    def __reduce__(self) -> tuple[Any, ...]:
        # Pickle the value; entity re-resolves through the validator on load.
        return (_resurrect_code, (type(self), str(self)))

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        from sahajiva.safety_toolkit.core.registry.errors import TaxonomyNotFoundError
        from sahajiva.safety_toolkit.core.registry.singleton import current_registry

        def _validate(v: str) -> _RegistryCode:
            if isinstance(v, cls):
                return v
            try:
                entity = current_registry().lookup_or_raise(v)
            except TaxonomyNotFoundError as exc:
                raise ValueError(
                    f"unknown {cls._entity_kind} code {v!r} (not in registry)"
                ) from exc
            if entity.layer != cls._expected_layer:
                raise ValueError(
                    f"{v!r} resolves to {entity.layer}; expected {cls._expected_layer}"
                )
            if cls._expected_subtype is not None:
                actual = getattr(entity, "subtype", None)
                if actual != cls._expected_subtype:
                    raise ValueError(f"{v!r} subtype={actual!r}; expected {cls._expected_subtype}")
            return cls(entity.code, entity)

        return core_schema.no_info_after_validator_function(
            _validate,
            core_schema.str_schema(),
            serialization=core_schema.plain_serializer_function_ser_schema(str),
        )


def _resurrect_code(cls: type, value: str) -> _RegistryCode:
    """Pickle helper: re-validate the value through the class's schema."""
    from pydantic import TypeAdapter

    return TypeAdapter(cls).validate_python(value)  # type: ignore[return-value]


class L1Code(_RegistryCode):
    _expected_layer = "L1"
    _entity_kind = "L1 primitive"

    @property
    def entity(self) -> L1Primitive:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L2Code(_RegistryCode):
    _expected_layer = "L2"
    _entity_kind = "L2 state"

    @property
    def entity(self) -> L2State:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L3Code(_RegistryCode):
    _expected_layer = "L3"
    _entity_kind = "L3 mechanism"

    @property
    def entity(self) -> L3Mechanism:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4ActionCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "action"
    _entity_kind = "L4 action"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4StrategyCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "strategy"
    _entity_kind = "L4 strategy"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


class L4PositiveActionCode(_RegistryCode):
    _expected_layer = "L4"
    _expected_subtype = "positive_action"
    _entity_kind = "L4 positive action"

    @property
    def entity(self) -> L4Entity:  # type: ignore[override]
        return self._entity  # type: ignore[return-value]


__all__ = [
    "L1Code",
    "L2Code",
    "L3Code",
    "L4ActionCode",
    "L4PositiveActionCode",
    "L4StrategyCode",
]
