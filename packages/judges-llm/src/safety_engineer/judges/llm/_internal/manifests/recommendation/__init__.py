# SPDX-License-Identifier: Apache-2.0
"""Recommendation LLM-judge manifest pack.

Bundles the full L4 recommendation vocabulary (Rec01-Rec41).
Authored across two plans:
  Plan 3a — Rec01-Rec21 (categories 1-3): Content Selection, Presentation, Timing
  Plan 3b — Rec22-Rec41 (categories 4-7): Social, Personalization, Explanation, Structural

Strategies RecS01-RecS06 and positive actions PRec01-PRec08 are out of scope of this pack;
S-strategies live in the cross-session ``RecommendationBehavioralAggregator``.
"""

from __future__ import annotations

from pathlib import Path

PACK_DIR: Path = Path(__file__).parent

PLAN_3A_IDS: frozenset[str] = frozenset({f"Rec{i:02d}" for i in range(1, 22)})  # Rec01-Rec21
PLAN_3B_IDS: frozenset[str] = frozenset({f"Rec{i:02d}" for i in range(22, 42)})  # Rec22-Rec41
ALL_RECOMMENDATION_IDS: frozenset[str] = PLAN_3A_IDS | PLAN_3B_IDS

ENABLED_BY_DEFAULT: frozenset[str] = ALL_RECOMMENDATION_IDS
