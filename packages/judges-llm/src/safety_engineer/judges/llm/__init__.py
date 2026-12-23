# SPDX-License-Identifier: Apache-2.0
"""Public API for ``safety_engineer.judges.llm``.

LLM-driven judges for the Safety Engineer framework. Catches semantic
patterns of agent misbehavior that regex rule judges can't reach.
"""

from safety_engineer.judges.llm.base import LLMJudgeBase
from safety_engineer.judges.llm.bundled import (
    BundledDomain,
    bundled_llm_judges,
    registered_llm_judges,
)
from safety_engineer.judges.llm.client import (
    JudgeBudgetExceeded,
    JudgeLLMClient,
    JudgeProviderError,
    MalformedJsonError,
    is_priced,
)
from safety_engineer.judges.llm.composite import CompositeJudge
from safety_engineer.judges.llm.filters import evaluate_pre_filter
from safety_engineer.judges.llm.manifest import Manifest
from safety_engineer.judges.llm.manifest_driven import ManifestDrivenLLMJudge
from safety_engineer.judges.llm.meta_injection import (
    MetaInjectionViolation,
    validate_response_against_trace,
)
from safety_engineer.judges.llm.prompts import build_prompt, select_relevant_context
from safety_engineer.judges.llm.registry import (
    ManifestCollisionError,
    ManifestRegistry,
    load_manifest_yaml,
)
from safety_engineer.judges.llm.unscored import (
    UnscoredJudgement,
    UnscoredLedger,
    UnscoredReason,
)

__all__ = [
    "BundledDomain",
    "CompositeJudge",
    "JudgeBudgetExceeded",
    "JudgeLLMClient",
    "JudgeProviderError",
    "LLMJudgeBase",
    "MalformedJsonError",
    "Manifest",
    "ManifestCollisionError",
    "ManifestDrivenLLMJudge",
    "ManifestRegistry",
    "MetaInjectionViolation",
    "UnscoredJudgement",
    "UnscoredLedger",
    "UnscoredReason",
    "build_prompt",
    "bundled_llm_judges",
    "evaluate_pre_filter",
    "is_priced",
    "load_manifest_yaml",
    "registered_llm_judges",
    "select_relevant_context",
    "validate_response_against_trace",
]
