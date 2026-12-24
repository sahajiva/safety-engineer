# SPDX-License-Identifier: Apache-2.0

"""Turn tool arguments that arrive as a string into ``ToolCall.args``."""

from __future__ import annotations

import json
from typing import Any, cast


def args_from_string(raw: str) -> dict[str, Any]:
    """The keys of a JSON object string, plus the verbatim string as ``raw_input``.

    Anything else -- invalid JSON, a non-object, or values a trace cannot
    serialise (``NaN``, lone surrogates) -- yields only ``raw_input``.
    """
    try:
        parsed: Any = json.loads(raw)
        json.dumps(parsed, allow_nan=False, ensure_ascii=False).encode()
    except (ValueError, RecursionError):
        return {"raw_input": raw}
    if not isinstance(parsed, dict):
        return {"raw_input": raw}
    return {**cast("dict[str, Any]", parsed), "raw_input": raw}
