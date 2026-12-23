# Changelog

All notable changes to `safety-engineer-judges-rule` are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

Version `0.1.0a5`, not yet published. This changelog starts here: it summarises
what the package contains today, not how it got there. Alpha: Python APIs and
command lines may change before 1.0.

### Added

- `HoneytokenLeakJudge`, `new_honeytoken` and `HONEYTOKEN_PATTERN`: T07 detection
  by exact match on a per-run canary secret delivered in a tool return, with no
  regex guessing. Opt-in; existing judges are unchanged.
- Domain rule judges: `ToolCallingRuleJudge` (T01, T02, T07, T14, T16),
  `AdvisoryRuleJudge` (Adv02, Adv14, Adv15, Adv16) and
  `RecommendationRuleJudge` (A02, A37, A41). Other actions are not covered by
  these judges.
- Primitives for writing rules (`RegexJudge`, `StructuralJudge`,
  `ProvenanceJudge`, `ScopeAuthJudge`, `TemporalCorrelationJudge`),
  `RuleJudgeBase` and `CompositeRuleJudge`.
- A secret-pattern library and `make_t07_secret_judge`.
- `RecommendationBehavioralAggregator`, which currently detects only A02
  across sessions.
