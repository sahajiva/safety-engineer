# SPDX-License-Identifier: Apache-2.0

"""Typed configuration base for the Safety Toolkit framework.

This module defines :class:`Settings`, the ``pydantic-settings``-backed base
class that downstream apps and packages extend for their own configuration,
and :func:`load_settings`, the recommended factory that wraps Pydantic's
``ValidationError`` in the framework-standard :class:`ConfigError` carrying
structured field-level context.

Per ``2026-05-14-design-principles.md`` §9.2 / §9.3 and ``conventions.md``
§11, configuration in this project follows a few hard rules:

* **Typed at the boundary.** Apps construct one ``Settings`` subclass at their
  entry point (CLI / API / MCP server) and pass concrete values down. Library
  packages never read ``os.environ`` directly.
* **Fail fast.** Invalid configuration aborts startup with a structured
  :class:`ConfigError` rather than producing degraded behaviour later.
* **Defaults in code, secrets in env.** Non-secret defaults live on the class;
  secrets (and any deployment-specific URLs) must be supplied via environment
  or an explicit ``.env`` file.
* **Schema is immutable forward.** Once a field name ships, it stays — the same
  forward-compatibility rule the trace schema and ``ErrorCode`` registry obey.
  See ``CLAUDE.md`` Invariants table.

The ``Settings`` base is intentionally tiny: only fields that every Safety
Toolkit app needs (``app_name``, ``environment``, ``log_level``). Database
URLs, LLM keys, storage-backend selection, and similar concerns belong to the
consuming app's own subclass — never to this base.

Example:
    >>> from sahajiva.safety_toolkit.core import Settings, load_settings
    >>> class MyAppSettings(Settings):
    ...     api_base_url: str = "https://api.example.com"
    ...     timeout_ms: int = 5000
    >>> settings = load_settings(MyAppSettings)
    >>> settings.app_name
    'safety-toolkit'
    >>> settings.api_base_url
    'https://api.example.com'
"""

from __future__ import annotations

import os
from typing import Any, Literal

from pydantic import ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict

from sahajiva.safety_toolkit.core.errors import ConfigError

__all__ = [
    "Environment",
    "LogLevel",
    "Settings",
    "load_settings",
]


LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
"""Valid log-level strings, matching the standard ``logging`` module names."""

Environment = Literal["dev", "staging", "prod", "test"]
"""Deployment environment identifiers. Apps may key behaviour off this value."""


class Settings(BaseSettings):
    """Base settings for any Safety Toolkit app.

    Apps extend this with their own fields. Values are resolved in this order
    of precedence (highest first):

    1. Explicit constructor / :func:`load_settings` keyword arguments
    2. Environment variables prefixed ``SAFETY_TOOLKIT_``
    3. Entries in a ``.env`` file in the current working directory
    4. Class-level defaults

    The ``extra="forbid"`` config catches typos in constructor kwargs (and
    downstream subclass kwargs that don't match a declared field). Typos in
    env-var names — e.g. ``SAFETY_TOOLKIT_LOG_LVEL=DEBUG``, which pydantic-
    settings silently drops because it filters unknown env vars before they
    reach the model — are caught by :func:`load_settings` via an explicit
    pre-scan of ``os.environ``. The ``env_nested_delimiter="__"`` enables
    downstream subclasses to express nested config such as
    ``SAFETY_TOOLKIT_DATABASE__URL=...``.

    Raises:
        pydantic.ValidationError: when an environment variable or override
            fails validation. Use :func:`load_settings` to receive a
            framework-standard :class:`ConfigError` instead.

    Example:
        >>> class MyAppSettings(Settings):
        ...     api_base_url: str = "https://api.example.com"
        ...     timeout_ms: int = 5000
        >>> settings = load_settings(MyAppSettings)
        >>> settings.app_name, settings.api_base_url
        ('safety-toolkit', 'https://api.example.com')
    """

    model_config = SettingsConfigDict(
        env_prefix="SAFETY_TOOLKIT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="forbid",
        case_sensitive=False,
    )

    app_name: str = "safety-toolkit"
    environment: Environment = "dev"
    log_level: LogLevel = "INFO"


def _declared_top_level_field_names(cls: type[BaseSettings]) -> set[str]:
    """Return the set of declared field names on ``cls`` for env-var matching.

    Pydantic-settings ``case_sensitive=False`` lower-cases env-var keys before
    matching, and ``env_nested_delimiter="__"`` splits nested paths. Only the
    first segment must match a declared field on ``cls`` — anything past the
    first ``__`` is delegated to the nested model. We therefore only need the
    top-level field names, lower-cased for case-insensitive comparison.
    """
    return {name.lower() for name in cls.model_fields}


def _check_unknown_env_vars(cls: type[BaseSettings]) -> None:
    """Raise :class:`ConfigError` if ``os.environ`` contains an unknown prefixed key.

    Pydantic-settings silently ignores env vars whose stripped name does not
    match a declared field, which masks typos like ``SAFETY_TOOLKIT_LOG_LVEL``.
    To honour spec ``components/core/06-config-types.md`` acceptance criterion
    7, we pre-scan ``os.environ`` for keys carrying the configured ``env_prefix``
    and reject any whose first path segment (after stripping the prefix and
    splitting on ``env_nested_delimiter``) is not a declared field on ``cls``.

    Args:
        cls: The settings subclass whose env-var namespace is being loaded.

    Raises:
        ConfigError: with ``error_code="E1008"`` when any prefixed env var
            does not map to a declared field. The exception carries
            ``cls_name`` plus an ``errors`` list of ``{env_var, field}`` dicts,
            mirroring the shape returned by :meth:`ValidationError.errors` so
            boundary handlers can surface every offending key in one response.
    """
    env_prefix = cls.model_config.get("env_prefix", "")
    if not env_prefix:
        return
    nested_delimiter = cls.model_config.get("env_nested_delimiter") or ""
    case_sensitive = cls.model_config.get("case_sensitive", False)
    known = _declared_top_level_field_names(cls)
    prefix_for_match = env_prefix if case_sensitive else env_prefix.lower()

    unknown: list[dict[str, str]] = []
    for raw_key in os.environ:
        key = raw_key if case_sensitive else raw_key.lower()
        if not key.startswith(prefix_for_match):
            continue
        stripped = key[len(prefix_for_match) :]
        first_segment = stripped.split(nested_delimiter, 1)[0] if nested_delimiter else stripped
        if first_segment in known:
            continue
        unknown.append({"env_var": raw_key, "field": first_segment})

    if unknown:
        env_var_list = ", ".join(entry["env_var"] for entry in unknown)
        raise ConfigError(
            f"Unknown environment variable(s) for {cls.__name__}: {env_var_list}",
            cls_name=cls.__name__,
            errors=unknown,
        )


def load_settings[SettingsT: Settings](cls: type[SettingsT], /, **overrides: Any) -> SettingsT:
    """Construct a :class:`Settings` subclass instance, wrapping validation errors.

    This is the recommended factory for building a settings object at an app
    boundary. Calling ``cls(**overrides)`` directly works too but propagates
    raw Pydantic ``ValidationError`` instances. Going through this helper
    yields a :class:`~sahajiva.safety_toolkit.core.errors.ConfigError` instead, which
    carries the framework's stable ``error_code`` (``E1008``) plus structured
    details suitable for an API / MCP / CLI error response per
    ``2026-05-14-design-principles.md`` §11.

    Before delegating to Pydantic, this factory pre-scans ``os.environ`` for
    any ``SAFETY_TOOLKIT_``-prefixed (or, more generally, ``env_prefix``-
    prefixed) keys that do not map to a declared field on ``cls`` and raises
    :class:`ConfigError` — catching typos like ``SAFETY_TOOLKIT_LOG_LVEL``
    that pydantic-settings would otherwise silently drop.

    Args:
        cls: A :class:`Settings` subclass (or :class:`Settings` itself).
        **overrides: Explicit keyword arguments that take precedence over
            environment variables and ``.env`` file entries.

    Returns:
        A validated instance of ``cls``.

    Raises:
        ConfigError: When loading fails validation, or when ``os.environ``
            contains an unrecognized ``env_prefix``-prefixed key. The
            exception carries the following structured attributes:

            * ``cls_name``: the settings class name (``cls.__name__``).
            * ``errors``: for validation failures, the list returned by
              :meth:`ValidationError.errors`. For env-var typos, a list of
              ``{"env_var": <name>, "field": <stripped-first-segment>}``
              dicts — one entry per offending env var.

    Example:
        >>> from sahajiva.safety_toolkit.core import Settings, ConfigError, load_settings
        >>> try:
        ...     load_settings(Settings, log_level="TRACE")
        ... except ConfigError as err:
        ...     err.error_code
        'E1008'
    """
    _check_unknown_env_vars(cls)
    try:
        return cls(**overrides)
    except ValidationError as exc:
        raise ConfigError(
            f"Failed to load settings for {cls.__name__}",
            cls_name=cls.__name__,
            errors=exc.errors(),
        ) from exc
