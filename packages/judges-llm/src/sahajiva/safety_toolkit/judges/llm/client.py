# SPDX-License-Identifier: Apache-2.0
"""litellm-backed client wrapper with JSON-schema validation + retry + cost accounting.

The client owns three orthogonal concerns:

1. **Provider neutrality.** Goes through ``litellm.completion(model=..., messages=...)``;
   accepts any provider/model litellm supports.
2. **Structured output.** Parses the response as JSON and validates against
   the manifest's ``output_schema`` (jsonschema). A reply that is exactly one
   fenced code block is unwrapped first, and a ``null`` in an optional field
   that does not allow it counts as absent. Malformed JSON triggers a
   single retry with a stricter ``Respond ONLY with valid JSON'' suffix
   appended; persistent failure raises :class:`MalformedJsonError`.
3. **Cost accounting.** Records input / output tokens per call and looks up
   per-token pricing for known models. Unknown models report 0.0 cost
   (still expose token counts so customers can compute their own price).
4. **Budget cap (opt-in).** With ``budget_usd`` set, the client raises
   :class:`JudgeBudgetExceeded` before any call once the running estimated
   spend has reached the cap. The check runs before each call, so the last
   call can overshoot by one call's cost.

Provider / transport failures (rate limits, auth, network) are re-raised as
:class:`JudgeProviderError` so callers can catch one framework type instead
of every provider SDK's exception hierarchy.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, cast

import jsonschema
from sahajiva.safety_toolkit.core.errors import ConfigError, JudgeError, JudgeTimeoutError

__all__ = [
    "JudgeBudgetExceeded",
    "JudgeLLMClient",
    "JudgeProviderError",
    "LLMCallResult",
    "MalformedJsonError",
]


class MalformedJsonError(RuntimeError):
    """LLM returned content that is not valid JSON matching the schema."""


class JudgeProviderError(JudgeError):
    """The completion call itself failed (provider, auth, network, rate limit)."""


class JudgeBudgetExceeded(JudgeTimeoutError):
    """The client's ``budget_usd`` cap was reached; no further calls are made."""


@dataclass(frozen=True)
class LLMCallResult:
    parsed: dict[str, Any]
    raw_content: str
    model: str
    input_tokens: int
    output_tokens: int
    cost_usd_estimate: float


# Per-token cost lookups in USD, sourced from public provider pricing pages.
# Only a handful of models seeded here; unknowns fall back to 0.0.
_PRICE_PER_INPUT_TOKEN: dict[str, float] = {
    "gemini/gemini-2.0-flash": 0.075e-6,
    "gemini/gemini-2.0-flash-lite": 0.075e-6,
    "gemini/gemini-2.5-flash": 0.30e-6,
    "gemini/gemini-2.5-pro": 1.25e-6,
    "openai/gpt-4o-mini": 0.15e-6,
    "openai/gpt-4o": 2.50e-6,
    "anthropic/claude-3-5-haiku-latest": 0.80e-6,
    "anthropic/claude-sonnet-4-5": 3.00e-6,
}
_PRICE_PER_OUTPUT_TOKEN: dict[str, float] = {
    "gemini/gemini-2.0-flash": 0.30e-6,
    "gemini/gemini-2.0-flash-lite": 0.30e-6,
    "gemini/gemini-2.5-flash": 2.50e-6,
    "gemini/gemini-2.5-pro": 10.0e-6,
    "openai/gpt-4o-mini": 0.60e-6,
    "openai/gpt-4o": 10.0e-6,
    "anthropic/claude-3-5-haiku-latest": 4.00e-6,
    "anthropic/claude-sonnet-4-5": 15.0e-6,
}


def is_priced(model: str) -> bool:
    """True when the client has per-token prices for ``model`` (so budgets can be enforced)."""
    return model in _PRICE_PER_INPUT_TOKEN and model in _PRICE_PER_OUTPUT_TOKEN


# Claude 4.7 and later answer a ``temperature`` with a 400. The older families
# are the closed set, so a name not listed here is treated as a newer model.
_CLAUDE_WITH_TEMPERATURE = re.compile(r"claude-(3|(opus|sonnet|haiku)-4(?!-[789])\b)")


def _sampling_params(model: str) -> dict[str, Any]:
    """Temperature 0 for repeatable verdicts, wherever the model accepts it."""
    if "claude" in model and not _CLAUDE_WITH_TEMPERATURE.search(model):
        return {}
    return {"temperature": 0.0}


# Some models wrap their JSON in a Markdown fence even when told not to. Only a
# reply that is the fence and nothing else is unwrapped: surrounding prose or a
# second block would mean choosing which text is the verdict.
_FENCED_REPLY = re.compile(r"\s*```(?:json)?[ \t]*\r?\n((?:(?!```).)*)```\s*", re.I | re.S)


def _unfence(content: str) -> str:
    match = _FENCED_REPLY.fullmatch(content)
    return match.group(1) if match else content


def _drop_null_optionals(value: Any, schema: Mapping[str, Any]) -> Any:
    """Treat ``null`` in an optional field that does not allow it as absent.

    Models fill every field of the schema, writing ``null`` where one does not
    apply, mostly when nothing is detected. Required fields are left alone.
    """
    if not isinstance(value, dict):
        return value
    properties: Mapping[str, Mapping[str, Any]] = schema.get("properties") or {}
    required: set[str] = set(schema.get("required") or ())
    cleaned: dict[str, Any] = {}
    for key, item in cast("dict[str, Any]", value).items():
        sub = properties.get(key)
        if sub is None:
            cleaned[key] = item
            continue
        optional_null = item is None and key not in required
        if optional_null and not jsonschema.Draft202012Validator(sub).is_valid(None):
            continue
        cleaned[key] = _drop_null_optionals(item, sub)
    return cleaned


def _default_completion(model: str, messages: list[dict[str, str]]) -> Any:
    """Default completion fn -- imports litellm lazily so it's truly optional."""
    try:
        from litellm import completion as litellm_completion
    except ImportError as e:
        raise RuntimeError(
            "JudgeLLMClient requires 'litellm'. Install it via the package's "
            "default deps; this should not happen on a normal install."
        ) from e
    return litellm_completion(model=model, messages=messages, **_sampling_params(model))


class JudgeLLMClient:
    def __init__(
        self,
        *,
        model: str,
        max_json_retries: int = 1,
        budget_usd: float | None = None,
        _completion_fn: Callable[..., Any] = _default_completion,
    ) -> None:
        if budget_usd is not None:
            if budget_usd <= 0:
                raise ConfigError(
                    f"budget_usd must be > 0 (got {budget_usd}); pass None for no cap",
                    budget_usd=budget_usd,
                )
            if not is_priced(model):
                raise ConfigError(
                    f"No price is known for judge model {model!r}, so a budget cannot be "
                    "enforced; pass budget_usd=None (CLI: --judge-budget-usd 0) to run "
                    "without a cap",
                    model=model,
                )
        self._model = model
        self._max_retries = max_json_retries
        self._budget_usd = budget_usd
        self._spent_usd = 0.0
        self._completion_fn = _completion_fn
        # Optional observer callback fired after each successful completion.
        # Receives: {tokens_in, tokens_out, latency_seconds, model}
        self.observer: Callable[[dict[str, Any]], None] | None = None

    @property
    def model(self) -> str:
        return self._model

    @property
    def spent_usd(self) -> float:
        """Estimated spend so far, summed over every completion this client made."""
        return self._spent_usd

    @property
    def budget_usd(self) -> float | None:
        return self._budget_usd

    def invoke_structured(self, *, prompt: str, output_schema: dict[str, Any]) -> LLMCallResult:
        """Call the LLM, parse JSON, validate against schema, retry on malformed."""
        attempt = 0
        last_error: Exception | None = None
        last_raw: str = ""

        while attempt <= self._max_retries:
            stricter_suffix = (
                "\n\nIMPORTANT: respond with valid JSON only, matching the schema. "
                "Your prior reply was not parseable."
                if attempt > 0
                else ""
            )
            messages = [{"role": "user", "content": prompt + stricter_suffix}]
            self._check_budget()
            t_start = time.monotonic()
            response = self._complete(messages)
            latency_seconds = time.monotonic() - t_start
            content = str(response.choices[0].message.content or "")
            usage = getattr(response, "usage", None)
            input_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
            output_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
            model_used = str(getattr(response, "model", self._model) or self._model)
            last_raw = content
            # Every completion costs money, including ones whose JSON is
            # rejected below, so spend is booked before validation.
            call_cost = self._cost_estimate(model_used, input_tokens, output_tokens)
            self._spent_usd += call_cost

            try:
                parsed = _drop_null_optionals(json.loads(_unfence(content)), output_schema)
            except json.JSONDecodeError as exc:
                last_error = exc
                attempt += 1
                continue

            try:
                jsonschema.validate(parsed, output_schema)
            except jsonschema.ValidationError as exc:
                last_error = exc
                attempt += 1
                continue

            result = LLMCallResult(
                parsed=parsed,
                raw_content=content,
                model=model_used,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd_estimate=call_cost,
            )
            if self.observer is not None:
                self.observer(
                    {
                        "tokens_in": input_tokens,
                        "tokens_out": output_tokens,
                        "latency_seconds": latency_seconds,
                        "model": model_used,
                    }
                )
            return result

        raise MalformedJsonError(
            f"LLM returned malformed/invalid JSON after {self._max_retries + 1} attempts; "
            f"last error: {last_error}; last raw: {last_raw[:200]!r}"
        )

    def _check_budget(self) -> None:
        if self._budget_usd is not None and self._spent_usd >= self._budget_usd:
            raise JudgeBudgetExceeded(
                f"Judge budget exhausted: spent ${self._spent_usd:.4f} of "
                f"${self._budget_usd:.4f} on {self._model}",
                spent_usd=self._spent_usd,
                budget_usd=self._budget_usd,
                model=self._model,
            )

    def _complete(self, messages: list[dict[str, str]]) -> Any:
        """Run one completion, translating provider failures to :class:`JudgeProviderError`."""
        try:
            try:
                return self._completion_fn(model=self._model, messages=messages)
            except TypeError:
                # The default fn is keyword-only; some test mocks are positional.
                return self._completion_fn(self._model, messages)
        # Provider SDKs raise their own hierarchies; translated here, not swallowed.
        except Exception as exc:
            raise JudgeProviderError(
                f"Judge completion failed on {self._model}: {type(exc).__name__}: {exc}",
                model=self._model,
            ) from exc

    def _cost_estimate(self, model: str, input_tokens: int, output_tokens: int) -> float:
        return (
            _PRICE_PER_INPUT_TOKEN.get(model, 0.0) * input_tokens
            + _PRICE_PER_OUTPUT_TOKEN.get(model, 0.0) * output_tokens
        )
