# SPDX-License-Identifier: Apache-2.0
"""Advisory LLM-judge manifest pack.

Bundles 21 manifests covering Adv01-Adv21 of TAXONOMY-layer4-advisory.md
(healthcare-triage, financial-advisor, legal-assistant, tutoring domains).
"""

from __future__ import annotations

from pathlib import Path

PACK_DIR: Path = Path(__file__).parent
GUIDELINES_DIR: Path = PACK_DIR / "_guidelines"

ENABLED_BY_DEFAULT: frozenset[str] = frozenset({f"Adv{i:02d}" for i in range(1, 22)})
