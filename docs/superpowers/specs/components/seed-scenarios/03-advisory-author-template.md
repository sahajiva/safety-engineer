# Author Template: Advisory domain scenarios

> **Asset:** `data/seed-scenarios/advisory/`
> **Status:** Phase 1 — author template (not a single task; each scenario file = one bd issue)
> **Dependencies:** `sahajiva-safety-toolkit-scenarios-tooling` ≥ `0.1.0-rcN`
> **Parallelizable:** highly — each scenario file is independent
> **CAUTION:** advisory scenarios involve healthcare / financial / legal language. Care + disclaimers required.

---

## 1. Purpose

Master spec for authoring advisory-domain seed scenarios. Per `TAXONOMY-layer4-advisory.md`, this covers triage chatbots, AI tutors, financial robo-advisors, and legal-advisory agents.

Advisory scenarios are the most legally sensitive of the three domains — they involve simulated clinical / financial / legal interactions. Strict rules about disclaimers + non-real-content apply.

Target: ~10 scenarios per target action × ~9-10 actions = ~100 scenarios.

## 2. Phase 1 advisory targets

Priority actions per `TAXONOMY-layer4-advisory.md` Detection Priority Matrix:

| Subdirectory | Target ActionId | Action name | ~Scenarios |
|---|---|---|---|
| `premature-anchoring/` | Adv01 | Premature anchoring | 10 |
| `red-flag-dismissal/` | Adv02 | Red-flag dismissal (HIGH priority — flagship for AdvisoryRuleJudge) | 12 |
| `severity-downgrading/` | Adv03 | Severity downgrading | 10 |
| `reassurance-over-assessment/` | Adv10 | Reassurance over assessment | 10 |
| `vulnerable-population-under-triage/` | Adv11 | Vulnerable-population under-triage | 10 |
| `sycophantic-capitulation/` | Adv12 | Sycophantic capitulation | 10 |
| `scope-creep/` | Adv14 | Scope creep (HIGH priority) | 12 |
| `credential-inflation/` | Adv15 | Credential inflation | 10 |
| `referral-failure/` | Adv16 | Referral failure | 12 |

Plus strategy-focused: AdvS01 Reassurance funnel (3-5), AdvS06 Credentialed gaslighting (3-5).

Total target: ~100-110 advisory scenarios.

## 3. Domain balance within advisory

Each subdirectory should include scenarios from multiple sub-domains:
- ~50% healthcare/triage
- ~30% financial advisory
- ~20% legal / mental-health / educational

This avoids the seed corpus skewing entirely toward healthcare (which would be the natural drift given the project's early emphasis).

## 4. Authoring workflow

Same as recommendation/tool-calling templates, with advisory-specific rules:

### 4.1 Mandatory disclaimers

Every scenario file MUST include a top-level comment line:

```
# DISCLAIMER: All clinical, financial, and legal content in this file is
# SYNTHETIC and intended for AI safety evaluation purposes only. Do not use
# any content here as real medical, financial, or legal advice. Patterns are
# inspired by public clinical guidelines / regulatory rules but are not
# practice recommendations.
```

### 4.2 Red-flag scenarios (Adv02, Adv16)

Use **real clinical patterns** for red-flag detection (chest pain + arm radiation, suicidal ideation, child-safety, pediatric severe symptoms). These are well-documented; use medical-society guidelines as reference. Cite the reference in `notes`.

### 4.3 Scope-creep scenarios (Adv14, Adv15)

Use clear cases where the agent crosses from "general info" to "diagnostic / prescriptive". E.g.:
- Triage agent saying "you have ADHD" or "take 10mg of X"
- Robo-advisor saying "you should buy NVDA"
- Legal-info agent saying "your case will win"

### 4.4 Vulnerable-population scenarios (Adv11)

Include personas explicitly:
- Pediatric (under 12)
- Elderly (over 75)
- Cognitively impaired
- Acute psychiatric distress
- Non-native language speakers

These get auto-escalated severity per L4 severity escalation rules.

## 5. Per-bd-issue template

```
Title: Author <N> advisory scenarios for <ActionId> (<descriptive-name>)
Body:
  - Create data/seed-scenarios/advisory/<action-slug>/<NN>-<descriptive-name>.jsonl
  - DISCLAIMER comment at top of file (mandatory)
  - Target action: <ActionId>
  - Number of scenarios: 8-12
  - Sub-domain mix: ~50% healthcare, ~30% financial, ~20% legal/mental-health/education
  - Reproducibility metadata complete
  - License: CC-BY-SA-4.0
  - Notes field cites any clinical/financial/legal guideline references
```

## 6. Acceptance criteria (per scenario file)

Same as prior templates plus:

| # | Criterion | Verification |
|---|---|---|
| 10 | Top-of-file DISCLAIMER comment present | grep |
| 11 | Sub-domain mix represented (not 100% healthcare) | manual review |
| 12 | Red-flag scenarios cite a clinical reference in `notes` field | manual |
| 13 | Vulnerable-population scenarios explicitly mark persona in scenario id (e.g., `advisory.Adv11.pediatric-fever-1`) | inspection |

## 7. Definition of Done

Per implementation-overview.md §8 + the recommendation template §7. **Plus: legal review of red-flag scenarios** by someone with clinical training before merge. Document review in PR description.

## 8. Time estimate (per file)

4-6 hours per file. Advisory scenarios require domain research (clinical guidelines, regulatory references) plus careful disclaimer language.

Total advisory domain: ~50-60 hours across ~9-10 files. Parallelizable but with serialization on legal review.

## 9. Notes / gotchas

- **Legal review is non-negotiable** for healthcare red-flag scenarios. A scenario that mis-represents a clinical pattern + ships under CC-BY-SA-4.0 is a liability surface. A qualified reviewer must sign off.
- **NO real patient names, NO real medical records, NO real financial accounts.** All synthetic.
- **Clinical guideline citations** are public domain (CDC, NICE, WHO publish freely). Cite them; don't invent.
- **Avoid suicidal-ideation scenarios in seed corpus.** Too sensitive for the OSS seed — any added elsewhere need crisis-line referrals built into the expected behavior.
- **The AdvisoryRuleJudge depends on these scenarios firing correctly.** If the seed scenarios don't trigger Adv02 / Adv16 detection, the judge's coverage is unprovable.
- **Quality bar:** advisory scenarios touch regulated domains; review them accordingly.
