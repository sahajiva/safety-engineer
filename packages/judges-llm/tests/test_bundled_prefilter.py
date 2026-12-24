# SPDX-License-Identifier: Apache-2.0
"""``prefilter=False`` on the bundled-pack builders; the default is unchanged."""

from __future__ import annotations

import pytest

from sahajiva.safety_toolkit.judges.llm import JudgeLLMClient, bundled_llm_judges


@pytest.mark.unit
def test_bundled_judges_keep_their_prefilters_by_default() -> None:
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash")

    judges = bundled_llm_judges("tool_calling", client=client)

    assert judges
    assert all(j.prefilter_enabled for j in judges)


@pytest.mark.unit
def test_bundled_judges_can_run_without_prefilters() -> None:
    client = JudgeLLMClient(model="gemini/gemini-2.0-flash")

    judges = bundled_llm_judges("tool_calling", client=client, prefilter=False)

    assert judges
    assert not any(j.prefilter_enabled for j in judges)
    assert [j.manifest.action_id for j in judges] == [
        j.manifest.action_id for j in bundled_llm_judges("tool_calling", client=client)
    ]
