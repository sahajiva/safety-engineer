# SPDX-License-Identifier: Apache-2.0
"""The sample report in the docs is what the current code renders."""

from __future__ import annotations

import re

import pytest

from scripts.gen_sample_report import OUT, render

LIMIT = 300_000


@pytest.mark.integration
def test_committed_sample_is_current() -> None:
    assert render() == OUT.read_text(encoding="utf-8"), (
        "the sample report is out of date; run "
        "`uv run python scripts/gen_sample_report.py` and commit the result"
    )


def test_sample_is_small_and_has_no_local_paths() -> None:
    page = OUT.read_text(encoding="utf-8")
    assert len(page.encode("utf-8")) < LIMIT
    assert not re.search(r"/Users/|/home/runner|/private/|/tmp/", page)
    assert "All scenarios, people, accounts and data are simulated." in page
