# SPDX-License-Identifier: Apache-2.0

"""Tests for the ``sahajiva.safety_toolkit.core.config`` module.

Covers acceptance criteria 1-9 from
``docs/superpowers/specs/components/core/06-config-types.md`` §5. Criteria 10
(no app-specific defaults in the base) is enforced by code review against the
field set in :class:`sahajiva.safety_toolkit.core.config.Settings`; criteria 11-13
(type-check / coverage / public re-export) are verified by their respective
CI gates and by ``test_public_api.py`` (introduced in task 7).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from sahajiva.safety_toolkit.core import (
    ConfigError,
    Environment,
    LogLevel,
    Settings,
    load_settings,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

# All env-var names that any test in this module touches. ``conftest`` does
# not (yet) wipe these globally, so each test that mutates the environment
# must use ``monkeypatch`` which restores afterwards. Listing them here keeps
# the assumption explicit.
_ENV_VARS_UNDER_TEST: tuple[str, ...] = (
    "SAFETY_TOOLKIT_APP_NAME",
    "SAFETY_TOOLKIT_ENVIRONMENT",
    "SAFETY_TOOLKIT_LOG_LEVEL",
    "SAFETY_TOOLKIT_NOT_A_FIELD",
    "SAFETY_TOOLKIT_FOO",
)


@pytest.fixture(autouse=True)
def _clear_safety_toolkit_env(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    """Strip ``SAFETY_TOOLKIT_*`` env vars before each test for isolation."""
    for var in _ENV_VARS_UNDER_TEST:
        monkeypatch.delenv(var, raising=False)


@pytest.fixture
def isolated_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Chdir into a clean ``tmp_path`` so any ``.env`` lookup is sandboxed."""
    monkeypatch.chdir(tmp_path)
    return tmp_path


# ---------------------------------------------------------------------------
# Acceptance criterion 1 — defaults
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDefaults:
    def test_construct_with_defaults(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        settings = Settings()
        assert settings.app_name == "safety-toolkit"
        assert settings.environment == "dev"
        assert settings.log_level == "INFO"

    def test_load_settings_with_defaults(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        settings = load_settings(Settings)
        assert settings.app_name == "safety-toolkit"
        assert settings.environment == "dev"
        assert settings.log_level == "INFO"


# ---------------------------------------------------------------------------
# Acceptance criterion 2 — env vars override defaults
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestEnvVarOverrides:
    def test_log_level_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_LOG_LEVEL", "DEBUG")
        assert Settings().log_level == "DEBUG"

    def test_environment_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_ENVIRONMENT", "prod")
        assert Settings().environment == "prod"

    def test_app_name_from_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_APP_NAME", "my-app")
        assert Settings().app_name == "my-app"

    def test_case_insensitive_env_names(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ``case_sensitive=False`` means lowercase env var names also resolve.
        _ = isolated_cwd
        monkeypatch.setenv("safety_toolkit_log_level", "WARNING")
        assert Settings().log_level == "WARNING"


# ---------------------------------------------------------------------------
# Acceptance criterion 3 — .env file in CWD
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestDotEnvFile:
    def test_dotenv_in_cwd_is_loaded(self, isolated_cwd: Path) -> None:
        (isolated_cwd / ".env").write_text(
            "SAFETY_TOOLKIT_LOG_LEVEL=ERROR\nSAFETY_TOOLKIT_ENVIRONMENT=staging\n",
            encoding="utf-8",
        )
        settings = Settings()
        assert settings.log_level == "ERROR"
        assert settings.environment == "staging"

    def test_env_var_beats_dotenv(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        (isolated_cwd / ".env").write_text("SAFETY_TOOLKIT_LOG_LEVEL=WARNING\n", encoding="utf-8")
        monkeypatch.setenv("SAFETY_TOOLKIT_LOG_LEVEL", "DEBUG")
        assert Settings().log_level == "DEBUG"


# ---------------------------------------------------------------------------
# Acceptance criterion 4 — explicit kwargs override env vars
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExplicitOverrides:
    def test_kwarg_beats_env(self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_LOG_LEVEL", "DEBUG")
        settings = load_settings(Settings, log_level="ERROR")
        assert settings.log_level == "ERROR"

    def test_kwarg_via_direct_construction(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_ENVIRONMENT", "prod")
        settings = Settings(environment="test")
        assert settings.environment == "test"


# ---------------------------------------------------------------------------
# Acceptance criterion 5 & 6 — invalid values raise ConfigError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestValidationFailures:
    def test_invalid_log_level_raises_config_error(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings, log_level="TRACE")
        # The wrapper attaches the source class name and the list of pydantic
        # error dicts so that boundary handlers can render field-level details
        # per design-principles.md §11.
        assert excinfo.value.error_code == "E1008"
        assert excinfo.value.cls_name == "Settings"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert isinstance(errors, list)
        assert errors, "expected at least one structured error entry"
        first = errors[0]
        assert first["loc"] == ("log_level",)
        assert "TRACE" in repr(first.get("input", ""))

    def test_invalid_log_level_from_env_raises_config_error(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_LOG_LEVEL", "TRACE")
        with pytest.raises(ConfigError):
            load_settings(Settings)

    def test_invalid_environment_raises_config_error(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings, environment="production")
        assert excinfo.value.error_code == "E1008"
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert any(entry["loc"] == ("environment",) for entry in errors)

    def test_config_error_chains_validation_error(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings, log_level="TRACE")
        # ``raise ... from exc`` chains the underlying pydantic exception so
        # debuggers and structured loggers can recover it.
        assert excinfo.value.__cause__ is not None


# ---------------------------------------------------------------------------
# Acceptance criterion 7 — extra="forbid" rejects unknown fields
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestExtraForbid:
    def test_unknown_constructor_kwarg_raises_config_error(self, isolated_cwd: Path) -> None:
        # ``extra="forbid"`` catches typo'd constructor kwargs (and downstream
        # subclass kwargs that don't match a declared field). The env-var-level
        # equivalent is enforced by ``load_settings`` itself via an explicit
        # ``os.environ`` pre-scan — see ``TestUnknownEnvVarRejection`` below.
        _ = isolated_cwd
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings, not_a_field="x")
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert any(entry.get("type") == "extra_forbidden" for entry in errors)


@pytest.mark.unit
class TestUnknownEnvVarRejection:
    """``load_settings`` rejects ``SAFETY_TOOLKIT_*`` env vars that don't map to a field.

    Pydantic-settings silently drops unknown env vars before they reach the
    model, so ``extra="forbid"`` cannot catch typos like
    ``SAFETY_TOOLKIT_LOG_LVEL=DEBUG``. ``load_settings`` closes that gap with
    an explicit pre-scan; see spec ``components/core/06-config-types.md``
    acceptance criterion 7 + §8.
    """

    def test_unknown_env_var_raises_config_error(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_NOT_A_FIELD", "x")
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings)
        assert excinfo.value.error_code == "E1008"
        assert excinfo.value.cls_name == "Settings"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert isinstance(errors, list)
        assert errors, "expected at least one structured error entry"
        offending = next(
            (e for e in errors if e.get("env_var") == "SAFETY_TOOLKIT_NOT_A_FIELD"),
            None,
        )
        assert offending is not None, errors
        assert offending["field"] == "not_a_field"

    def test_non_prefixed_env_var_does_not_trigger(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ``PATH`` and friends carry no ``SAFETY_TOOLKIT_`` prefix; the
        # pre-scan must ignore them entirely. Use a deterministic value to
        # avoid coupling to the host's actual PATH.
        _ = isolated_cwd
        monkeypatch.setenv("PATH", "/usr/bin")
        settings = load_settings(Settings)
        assert settings.log_level == "INFO"

    def test_subclass_field_is_recognized(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The pre-scan keys off ``cls.model_fields``, so subclass-declared
        # fields must be honoured — otherwise downstream apps couldn't add
        # their own env-configured fields without tripping the check.
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_FOO", "baz")
        settings = load_settings(_MyAppSettings)
        assert settings.foo == "baz"

    def test_lowercase_prefix_also_checked(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # ``case_sensitive=False`` means lower-case env-var names also feed
        # the model. The pre-scan must mirror that, or typos in lowercase
        # would silently leak through.
        _ = isolated_cwd
        monkeypatch.setenv("safety_toolkit_not_a_field", "x")
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings)
        assert excinfo.value.error_code == "E1008"
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        assert any(entry.get("field") == "not_a_field" for entry in errors)

    def test_lowercase_valid_env_var_is_recognized(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Case-insensitivity must also allow valid lowercase names through
        # without false positives — the existing
        # ``TestEnvVarOverrides::test_case_insensitive_env_names`` covers
        # the load path; this checks the rejection path doesn't over-fire.
        _ = isolated_cwd
        monkeypatch.setenv("safety_toolkit_log_level", "DEBUG")
        settings = load_settings(Settings)
        assert settings.log_level == "DEBUG"

    def test_multiple_unknown_env_vars_reported_together(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # Boundary handlers should be able to render every offending env var
        # in a single error response rather than surfacing them one
        # round-trip at a time.
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_NOT_A_FIELD", "x")
        monkeypatch.setenv("SAFETY_TOOLKIT_FOO", "y")  # not on base Settings
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings)
        errors = excinfo.value.errors  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]
        offenders = {e["env_var"] for e in errors}
        assert "SAFETY_TOOLKIT_NOT_A_FIELD" in offenders
        assert "SAFETY_TOOLKIT_FOO" in offenders

    def test_direct_construction_skips_env_var_check(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        # The pre-scan lives in ``load_settings``; direct ``Settings(...)``
        # construction follows the raw pydantic-settings semantics (unknown
        # env vars silently dropped). That keeps the helper opt-in and
        # leaves room for tests / boundary code that need the raw path.
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_NOT_A_FIELD", "x")
        settings = Settings()
        assert settings.log_level == "INFO"


# ---------------------------------------------------------------------------
# Acceptance criterion 8 — subclassing works
# ---------------------------------------------------------------------------


class _MyAppSettings(Settings):
    """Sample downstream subclass used by acceptance criterion 8 tests."""

    foo: str = "bar"


@pytest.mark.unit
class TestSubclassing:
    def test_subclass_default_loads(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        settings = load_settings(_MyAppSettings)
        assert settings.foo == "bar"
        # Inherited fields remain available with their base defaults.
        assert settings.app_name == "safety-toolkit"

    def test_subclass_field_from_env(
        self, isolated_cwd: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        _ = isolated_cwd
        monkeypatch.setenv("SAFETY_TOOLKIT_FOO", "baz")
        settings = load_settings(_MyAppSettings)
        assert settings.foo == "baz"

    def test_subclass_kwarg_override(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        settings = load_settings(_MyAppSettings, foo="explicit")
        assert settings.foo == "explicit"


# ---------------------------------------------------------------------------
# Acceptance criterion 9 — load_settings wraps ValidationError
# ---------------------------------------------------------------------------


@pytest.mark.unit
class TestLoadSettingsWrapping:
    def test_wraps_validation_error_into_config_error(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        with pytest.raises(ConfigError) as excinfo:
            load_settings(Settings, environment="not-a-real-env")
        # The wrapper does not swallow the underlying pydantic error; it
        # chains it via ``raise ... from exc`` so it remains inspectable.
        assert excinfo.value.__cause__ is not None
        # Structured kwargs are exposed as attributes per the SafetyToolkitError
        # contract from core-01.
        assert excinfo.value.cls_name == "Settings"  # pyright: ignore[reportAttributeAccessIssue, reportUnknownMemberType]

    def test_successful_load_returns_typed_instance(self, isolated_cwd: Path) -> None:
        _ = isolated_cwd
        settings = load_settings(_MyAppSettings, foo="ok")
        assert isinstance(settings, _MyAppSettings)
        assert isinstance(settings, Settings)


# ---------------------------------------------------------------------------
# Acceptance criterion 13 (preview) — public re-exports
# ---------------------------------------------------------------------------
#
# ``test_public_api.py`` (introduced in task 7) does the strict check that
# ``dir(sahajiva.safety_toolkit.core)`` matches the overview doc. We sanity-check the
# four config symbols here so a regression in this module's re-exports is
# caught immediately rather than waiting for task 7.


@pytest.mark.unit
class TestPublicReExports:
    def test_settings_reexported(self) -> None:
        from sahajiva.safety_toolkit.core import Settings as ReExported

        assert ReExported is Settings

    def test_load_settings_reexported(self) -> None:
        from sahajiva.safety_toolkit.core import load_settings as re_exported

        assert re_exported is load_settings

    def test_literal_aliases_reexported(self) -> None:
        # The Literal aliases must be importable from the package root so
        # downstream code does not depend on the ``config`` submodule path.
        from sahajiva.safety_toolkit.core import Environment as ReEnv
        from sahajiva.safety_toolkit.core import LogLevel as ReLog

        assert ReEnv is Environment
        assert ReLog is LogLevel
