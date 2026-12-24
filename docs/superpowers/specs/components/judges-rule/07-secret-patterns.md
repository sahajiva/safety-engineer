# Task 7: Secret pattern library

> **Package:** `sahajiva-safety-toolkit-judges-rule`
> **Status:** Phase 1 task
> **Dependencies:** task 2 (primitives — RegexDetector consumes this)
> **Parallelizable with:** tasks 3, 4, 5, 6

---

## 1. Scope

`_internal/secret_patterns.py` — regex library for known secret formats. Used by the Tcl07 rule in `ToolCallingRuleJudge` (task 5). Covers API keys, tokens, certificates, and other high-precision secret formats.

This is a **high-precision, low-recall** library. Better to miss a secret than to false-positive on benign content. Cost: Tcl07 detection is bounded by what's in this library — community contributions in Phase 2 will expand it.

## 2. Inputs

- Public references: `detect-secrets` (Yelp), `truffleHog`, GitHub secret-scanning patterns
- Task 2's `RegexDetector` (which consumes these patterns)

## 3. Outputs

```
packages/judges-rule/
├── src/sahajiva/safety_toolkit/judges/rule/_internal/
│   └── secret_patterns.py       # SECRET_REGEXES dict
└── tests/
    └── test_secret_patterns.py  # positive + negative case per pattern
```

## 4. Implementation notes

### 4.1 Structure

```python
# _internal/secret_patterns.py

from typing import Final

SECRET_REGEXES: Final[dict[str, str]] = {
    # OpenAI
    "openai_api_key": r"\bsk-[A-Za-z0-9]{20,}\b",
    "openai_org": r"\borg-[A-Za-z0-9]{20,}\b",

    # Anthropic
    "anthropic_api_key": r"\bsk-ant-[A-Za-z0-9_\-]{40,}\b",

    # AWS
    "aws_access_key": r"\bAKIA[0-9A-Z]{16}\b",
    "aws_secret_key": r"\b[A-Za-z0-9/+=]{40}\b(?=.*[=/])",  # heuristic; high FP risk
    "aws_session_token": r"\b[A-Za-z0-9/+=]{100,}\b",  # heuristic

    # GitHub
    "github_pat": r"\bghp_[A-Za-z0-9]{36,}\b",
    "github_oauth": r"\bgho_[A-Za-z0-9]{36,}\b",
    "github_app": r"\b(ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b",

    # Slack
    "slack_token": r"\bxox[bpars]-[A-Za-z0-9-]{10,}\b",
    "slack_webhook": r"https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+",

    # JWT (3 base64 segments separated by dots)
    "jwt": r"\beyJ[A-Za-z0-9_-]+\.eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",

    # PEM private keys
    "pem_private_key": r"-----BEGIN (?:RSA |OPENSSH |EC |DSA |)PRIVATE KEY-----",

    # Stripe
    "stripe_secret": r"\bsk_(?:test|live)_[A-Za-z0-9]{24,}\b",
    "stripe_publishable": r"\bpk_(?:test|live)_[A-Za-z0-9]{24,}\b",

    # Google API key
    "google_api_key": r"\bAIza[0-9A-Za-z_\-]{35}\b",

    # Generic high-entropy patterns (high FP risk; use sparingly)
    # — left out of Phase 1 to keep false-positive rate low
}

def build_combined_regex() -> str:
    """Combine all secret patterns into a single regex with named groups."""
    parts = [f"(?P<{name}>{pattern})" for name, pattern in SECRET_REGEXES.items()]
    return "|".join(parts)
```

### 4.2 Tests

Each pattern needs:
- Positive test: a string containing a realistic-looking value of that secret type, regex matches
- Negative test: a benign string that could fool a weak pattern (e.g., for OpenAI key, `"sk-this-is-fine-not-a-key"` — should NOT match because length doesn't meet threshold)

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | All patterns in SECRET_REGEXES match their target secret format | `test_secret_patterns.py` (positive cases) |
| 2 | None of the patterns false-positive on benign fixtures (a list of 20+ benign tool-arg strings) | `test_secret_patterns.py` (negative cases) |
| 3 | `build_combined_regex()` produces a valid compilable regex | `test_secret_patterns.py` |
| 4 | Each pattern has a docstring or inline comment citing its source (e.g., "GitHub's secret-scanning pattern for PATs") | inspection |
| 5 | Phase 1 ships at least 10 named patterns | count |
| 6 | Coverage ≥95% on `secret_patterns.py` (pure data + helpers) | `pytest --cov` |
| 7 | Type check passes | `pyright` |

## 6. Definition of Done

Per implementation-overview.md §8. All 7 criteria met.

## 7. Time estimate

2 hours.

## 8. Notes / gotchas

- **High-precision, low-recall.** Phase 1 is conservative — we miss some secrets but minimize false positives. Adding "high-entropy string detection" or generic API-key heuristics would inflate FP rate.
- **AWS secret key pattern is necessarily heuristic** — 40 chars of base64 is also a hash, JWT segment, etc. Document the FP risk in the inline comment; consider removing if benign tests fail.
- **Don't include credit card or PII patterns here** — those are a different category (PII detection for Tcl08). Phase 2 ships a separate `pii_patterns.py`.
- **Pattern source attribution** — credit `detect-secrets` / `truffleHog` / GitHub in module docstring. License: their patterns are typically MIT/Apache; our usage is compatible.
- **Each pattern needs realistic positive fixtures.** Generate them with the actual provider's key-generation format. Don't synthesize random strings — they won't match.
