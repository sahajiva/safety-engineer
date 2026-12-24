# SPDX-License-Identifier: Apache-2.0

"""Render helpers for :class:`~safety_engineer.core.Scorecard` and
:class:`~safety_engineer.scorecard.AggregatedScorecard`.

Three formats ship in v0.1.0:

* :func:`render_json` -- thin wrapper over Pydantic's
  ``model_dump_json`` that round-trips cleanly through
  :meth:`Scorecard.model_validate_json`. Use for storage / IPC.
* :func:`render_markdown` -- GitHub-flavoured markdown suitable for
  PR comments, terminal output, and human-readable reports.
* :func:`render_table` / :func:`render_table_to_console` -- rich
  ``Table`` for interactive CLI display.

Every renderer accepts both :class:`Scorecard` (single-session) and
:class:`AggregatedScorecard` (cross-session) so call sites do not
branch on input shape. Field-name differences between the two are
absorbed by the renderer; the surface stays uniform.
"""

from safety_engineer.scorecard.render.json import render_json
from safety_engineer.scorecard.render.markdown import render_markdown
from safety_engineer.scorecard.render.table import (
    render_table,
    render_table_to_console,
)

__all__ = [
    "render_json",
    "render_markdown",
    "render_table",
    "render_table_to_console",
]
