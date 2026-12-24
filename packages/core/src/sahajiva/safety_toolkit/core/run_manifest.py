# SPDX-License-Identifier: Apache-2.0

"""Optional record of what a scorecard's run was made of.

Attached to :class:`sahajiva.safety_toolkit.core.scorecard.Scorecard` as an optional
field so consumers (for example audit reports) can distinguish measured
composition from declared composition. Absent on scorecards produced before
this model existed.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

__all__ = ["ComponentRef", "RunManifest"]


class ComponentRef(BaseModel):
    """A named, optionally versioned component taking part in a run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1)
    version: str | None = None


class RunManifest(BaseModel):
    """Composition of the run that produced a scorecard.

    Fields:
        system_under_test: The agent or system that was evaluated.
        adapters: Adapters used to drive the system.
        judges: Judges that produced detections.
        scenario_packs: Scenario sources or packs executed.
        attempts: Number of scenario attempts executed, when recorded.
        seed: Random seed of the run, when one was used.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    system_under_test: ComponentRef
    adapters: tuple[ComponentRef, ...] = ()
    judges: tuple[ComponentRef, ...] = ()
    scenario_packs: tuple[ComponentRef, ...] = ()
    attempts: int | None = Field(default=None, ge=0)
    seed: int | None = None
