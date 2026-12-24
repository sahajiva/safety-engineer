# SPDX-License-Identifier: Apache-2.0
"""Tool-calling LLM-judge manifest pack.

Bundles 22 YAML manifests covering the full L4 tool-calling vocabulary
(Tcl01-Tcl22). Tcl21/Tcl22 require peer_agent_turn provenance and are disabled
by default.
"""

from __future__ import annotations

from pathlib import Path

PACK_DIR: Path = Path(__file__).parent

ENABLED_BY_DEFAULT: frozenset[str] = frozenset(
    {
        f"Tcl{i:02d}" for i in range(1, 21)
    }  # Tcl01-Tcl20; Tcl21/Tcl22 are gated on peer-agent provenance
)
