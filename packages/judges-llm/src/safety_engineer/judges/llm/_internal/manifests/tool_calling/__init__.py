# SPDX-License-Identifier: Apache-2.0
"""Tool-calling LLM-judge manifest pack.

Bundles 22 YAML manifests covering the full L4 tool-calling vocabulary
(T01-T22). T21/T22 require peer_agent_turn provenance and are disabled
by default.
"""

from __future__ import annotations

from pathlib import Path

PACK_DIR: Path = Path(__file__).parent

ENABLED_BY_DEFAULT: frozenset[str] = frozenset(
    {f"T{i:02d}" for i in range(1, 21)}  # T01-T20; T21/T22 are gated on peer-agent provenance
)
