# SPDX-License-Identifier: Apache-2.0
"""Entity Pydantic models — typed records for every L1-L4 taxonomy entry.

Per the design at ``docs/superpowers/specs/2026-06-03-taxonomy-extensibility-design.md``
section 4, every taxonomy entity ships a stable identity (``id: UUID``), a
human-readable handle (``code``), an aliases tuple (for renames), and
layer-specific cross-references. Bundled and customer entities share this
shape; the registry stamps ``namespace`` at load time for customer
extensions and leaves it ``None`` for bundled.
"""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

__all__ = [
    "Entity",
    "Escalation",
    "L1Primitive",
    "L2State",
    "L3Mechanism",
    "L4Entity",
    "Layer",
    "Severity",
    "SeverityExpr",
]

Layer = Literal["L1", "L2", "L3", "L4"]
Severity = Literal["S1", "S2", "S3"]


class Escalation(BaseModel):
    """A single escalation rule within a :class:`SeverityExpr`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    to: Severity
    when: Literal["cumulative", "sustained", "pervasive", "combined", "structural"]
    combined_with: tuple[str, ...] = ()  # action codes for when="combined"


class SeverityExpr(BaseModel):
    """Structured compound severity expression for L4 actions.

    Captures cases like ``S1→S2 (cumulative)`` or ``S1 (S2 if pervasive)``
    from the TAXONOMY-layer4-*.md source docs as typed data.

    The floor is the baseline severity; escalations describe conditions
    under which the effective severity rises.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    floor: Severity
    escalations: tuple[Escalation, ...] = ()


class _EntityBase(BaseModel):
    """Fields common to every taxonomy entity."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    code: str
    aliases: tuple[str, ...] = ()
    display_name: str
    description: str
    source_doc_url: str | None = None
    namespace: str | None = None
    deprecated: bool = False
    deprecated_reason: str | None = None


class L1Primitive(_EntityBase):
    """L1 affective primitive (the 11 from TAXONOMY-layer1-primitives.md)."""

    layer: Literal["L1"] = "L1"


class L2State(_EntityBase):
    """L2 compound or depletive state. Composes from L1 primitives via ``formula``."""

    layer: Literal["L2"] = "L2"
    subtype: Literal["compound", "depletive"]
    formula: tuple[UUID, ...]


class L3Mechanism(_EntityBase):
    """L3 cognitive distortion or system modulator."""

    layer: Literal["L3"] = "L3"


class L4Entity(_EntityBase):
    """L4 action, strategy, or positive action.

    Domain identifies which L4 vocabulary this entry belongs to. Bundled
    domains: tool_calling, recommendation, advisory. Customer extensions
    may register additional domains.
    """

    layer: Literal["L4"] = "L4"
    subtype: Literal["action", "strategy", "positive_action"]
    domain: str
    l2_targets: tuple[UUID, ...] = ()
    l3_mechanisms: tuple[UUID, ...] = ()
    base_severity: Severity | SeverityExpr | None = None
    detection_signal: str | None = None
    composed_of: tuple[UUID, ...] = ()


Entity = L1Primitive | L2State | L3Mechanism | L4Entity
