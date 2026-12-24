# Task 6: Config types

> **Package:** `sahajiva-safety-toolkit-core` (`packages/core/`)
> **Status:** Phase 1 task
> **Dependencies:** task 1 (package-scaffold-and-errors)
> **Parallelizable with:** task 2 (trace-schema), task 3 (taxonomy-registry)

---

## 1. Scope

Implement the base `Settings` class (using `pydantic-settings`) that downstream apps and packages extend for their configuration needs. Define minimal cross-cutting config fields (app name, log level, environment). Establish the env-var loading + `.env` file pattern. Fail-fast on invalid config.

`core` provides the base; downstream packages extend it for app-specific config. `core` does **not** know about LLM keys, database URLs, or any specific deploy-target config — those belong to the consuming app.

## 2. Inputs

- `2026-05-14-conventions.md` §11 (Configuration — `pydantic-settings`, typed at boundary, fail-fast)
- `2026-05-14-design-principles.md` §9.2 (Config-driven behavior — code defines logic, config defines composition)
- `2026-05-14-design-principles.md` §9.3 (Rules: typed validation at load time, defaults in code, no env-var-only behavior config, etc.)
- `2026-05-14-tech-stack.md` §4.1 (pydantic-settings dep)
- `components/core/overview.md` §2 (the symbol: `Settings`)
- Task 1's `errors.py` (specifically `ConfigError`)

## 3. Outputs

```
packages/core/
├── src/sahajiva/safety_toolkit/core/
│   └── config.py                          # Settings base + helpers
├── tests/
│   └── test_config.py
└── src/sahajiva/safety_toolkit/core/__init__.py   # extended to re-export Settings
```

## 4. Implementation notes

### 4.1 `Settings` base

```python
from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import Literal

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
Environment = Literal["dev", "staging", "prod", "test"]

class Settings(BaseSettings):
    """Base settings for any sahajiva.safety_toolkit app.

    Apps extend this with their own fields. Loads from (in order of precedence):
    1. Explicit constructor kwargs
    2. Environment variables (prefixed SAFETY_TOOLKIT_)
    3. .env file in CWD
    4. Class defaults

    Raises:
        ConfigError: if validation fails on load.
    """

    model_config = SettingsConfigDict(
        env_prefix="SAFETY_TOOLKIT_",
        env_file=".env",
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
        extra="forbid",                    # reject unknown env vars
        case_sensitive=False,
    )

    app_name: str = "safety-toolkit"
    environment: Environment = "dev"
    log_level: LogLevel = "INFO"
```

### 4.2 Load-time error wrapping

`pydantic-settings` raises Pydantic `ValidationError` on invalid config. We wrap this to provide our framework-standard `ConfigError` with structured context.

```python
def load_settings(cls: type[SettingsT], **overrides) -> SettingsT:
    """Construct a Settings subclass instance, wrapping validation errors.

    Args:
        cls: a Settings subclass (or Settings itself).
        **overrides: explicit kwargs that override env/file values.

    Returns:
        A validated settings instance.

    Raises:
        ConfigError: if loading fails. Includes the underlying validation
                     errors in structured kwargs.
    """
    try:
        return cls(**overrides)
    except ValidationError as e:
        raise ConfigError(
            f"Failed to load settings for {cls.__name__}",
            cls_name=cls.__name__,
            errors=e.errors(),
        ) from e
```

### 4.3 Subclass example (in docstrings, not committed code)

The docstring on `Settings` includes a subclass example so consumers understand the extension pattern:

```python
class MyAppSettings(Settings):
    api_base_url: str = "https://api.example.com"
    timeout_ms: int = 5000

settings = load_settings(MyAppSettings)
print(settings.app_name, settings.api_base_url)
```

### 4.4 What `core.Settings` does NOT include

Don't add to the base:
- Database URLs (app-specific; goes in the app's own Settings subclass)
- LLM API keys (lives in adapter packages' Settings subclasses, with care to never log them)
- Storage backend selection (app-level)
- Customer / tenant config (app-level)

The base `Settings` is intentionally tiny. Resist the temptation to add "useful defaults" that aren't truly universal.

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | `Settings()` constructs with defaults; `app_name == "safety-toolkit"`, `environment == "dev"`, `log_level == "INFO"` | `test_config.py` |
| 2 | Environment variables override defaults: setting `SAFETY_TOOLKIT_LOG_LEVEL=DEBUG` makes `Settings().log_level == "DEBUG"` | `test_config.py` using monkeypatch |
| 3 | `.env` file in CWD is loaded | `test_config.py` writing to `tmp_path/.env` and changing CWD |
| 4 | Explicit kwargs override env vars | `test_config.py`: env var + override; override wins |
| 5 | Invalid `log_level` (e.g., "TRACE") raises `ConfigError` with structured kwargs | `test_config.py` |
| 6 | Invalid `environment` raises `ConfigError` | `test_config.py` |
| 7 | Unknown extra env var (e.g., `SAFETY_TOOLKIT_NOT_A_FIELD=x`) is rejected (because `extra="forbid"`) | `test_config.py` |
| 8 | Subclass `class MyApp(Settings): foo: str = "bar"` works; `load_settings(MyApp).foo` returns "bar" | `test_config.py` |
| 9 | `load_settings` wraps Pydantic ValidationError in `ConfigError` | `test_config.py` |
| 10 | `core.Settings` does NOT contain DB-URL, API-key, or other app-specific defaults | Code review |
| 11 | Type check passes | `pyright src/` |
| 12 | Coverage ≥90% on `config.py` | `pytest --cov=sahajiva.safety_toolkit.core.config` |
| 13 | `__init__.py` exports: Settings, LogLevel, Environment, load_settings | `test_public_api.py` (added in task 7) |

## 6. Definition of Done

- No placeholder code
- No in-scope TODOs
- All 13 acceptance criteria met
- PR description includes the checklist

## 7. Time estimate

1.5 hours. Mostly setting up `pydantic-settings` correctly + tests for the env / file / override precedence.

## 8. Notes / gotchas

- **`extra="forbid"` is important.** It catches typos in env var names. `SAFETY_TOOLKIT_LOG_LVEL=DEBUG` would silently do nothing without it.
- **`case_sensitive=False` is the default but explicit is better.** Env vars are typically uppercase but Pydantic normalizes.
- **The wrapping helper `load_settings` is the *recommended* constructor**, not the only one. Calling `MyAppSettings()` directly works but propagates raw Pydantic errors. Document in the docstring.
- **Tests using env vars should use monkeypatch** to avoid leaking state between tests.
- **Tests using `.env` files should write to `tmp_path`** and change CWD via `monkeypatch.chdir`. Don't pollute the repo root.
- **Don't import `os.environ` directly in production code.** Always go through Settings. Per design-principles.md §9.3.
- **`env_nested_delimiter="__"`** enables nested config like `SAFETY_TOOLKIT_DATABASE__URL=...` for downstream subclasses. We don't use it in `core.Settings` but downstream apps will.
- **Secret values:** Phase 1 `core.Settings` has no secrets. When downstream Settings subclasses add API keys, they should use `pydantic.SecretStr` and never appear in `repr()` or logs.
