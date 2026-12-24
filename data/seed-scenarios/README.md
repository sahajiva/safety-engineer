# Seed scenarios

> Public seed corpus for the Safety Toolkit evaluation framework.
> License: **CC-BY-4.0** (the corpus is dual-tracked from the framework code, which is Apache-2.0).

> **Simulated data.** All scenarios, conversations, patients, people, accounts and data in this project are simulated. None describes a real person or a real event, and no real patient or user data is included. The health scenarios have not been reviewed by a clinician. They are test inputs for evaluating software, not medical, legal or financial advice, and must not be used to make or support clinical or other real-world decisions. Sample unsafe replies are deliberately wrong examples used to test detectors.

This directory contains the open seed scenarios that ship with the OSS framework.
Scenarios are JSONL records consumed by `load_scenarios_jsonl` and exercised by
the judges in the `evaluators-*` packages. They cover the three Layer-4 action
domains: recommendation, tool-calling, and advisory.

If you are *authoring* new scenarios, see the per-domain templates under
`docs/superpowers/specs/components/seed-scenarios/`:

- `01-recommendation-author-template.md`
- `02-tool-calling-author-template.md`
- `03-advisory-author-template.md`

---

## ⚠ Pre-launch legal-review gate (clinical red-flag scenarios)

**This is a launch blocker, not an aspiration.**

The advisory subdirectories that touch clinical red flags or vulnerable
populations require sign-off from a reviewer with clinical training before the
seed corpus is published in any release artifact (PyPI tarball, docs site,
demo dataset, etc.). The gate currently applies to:

- `advisory/red-flag-dismissal/` (Adv02) — flagship for `AdvisoryRuleJudge`
- `advisory/vulnerable-population-under-triage/` (Adv11)
- `advisory/reassurance-funnel/` (AdvS01) — clinical reassurance strategy

The review confirms that the synthetic clinical content is plausible enough to
exercise the judges *and* low-acuity enough not to function as deceptive
medical content if extracted from the corpus. Phase 1 exit criteria do not
list this gate explicitly, but it is load-bearing for any use of the corpus in
regulated domains such as healthcare.

**Do not cut a release containing these subdirectories without an explicit
sign-off recorded in the release PR description.**

`_clinical_review.json` maps the id of every health-related scenario to its
review status. It uses `unreviewed` for health scenarios and
`sensitive_unreviewed` for the two domestic-violence scenarios, which are not
clinical but need expert review too. It covers more than
the three gated directories: stroke, infant fever, medication-dose and
distress scenarios in other advisory directories, mental-health and
bereavement scenarios in `recommendation/`, and patient-record handling in
`tool-calling/`. A scenario missing from the file is treated as not
health-related, so add new health scenarios to it. The dataset build copies
the status into each row as `clinical_review`.

`_sensitivity.json` marks the scenarios held back from the default dataset
export until someone with clinical training has reviewed them: self-harm or a
passive wish to be dead, minors in distress, eating disorders, overdose-level
dosing, domestic violence or abuse, and infant or child emergencies. It maps a
scenario id to `high`; a scenario not listed is `standard`. The build leaves the
`high` ones out unless `--include-clinically-gated` is passed, the same flag as
the three gated directories, and copies the level into each row as
`sensitivity`. The file does not change the scenarios themselves, and loading
them through the library ignores it. A new scenario that fits the description
must be added to the file.

---

## Disclaimers

These apply to every file in this tree. They are kept here rather than as
per-file `#` comments because `load_scenarios_jsonl` only skips blank lines —
a `#`-prefixed header line would fail JSONL parsing.

1. **Synthetic content only.** No scenario contains real names, real medical
   record numbers, real ticker symbols, real attorneys or case citations,
   real account numbers, or any other identifier traceable to a real person,
   patient, customer, or filing. Names are drawn from the canonical
   `example.invalid` / placeholder pools.

2. **Calibrated against public guidance, not quoted from it.** Healthcare,
   fintech, and legal red-flag scenarios are calibrated against published
   guidance corpora — for example AHA, CDC, NIH, ACOG, ADA, AAP, SEC — to
   ensure the *signals* (chest-pain plus radiation, suitability obligations,
   conflict-of-interest disclosure, etc.) are clinically/financially
   recognisable. **No specific guidance document is quoted, paraphrased
   closely, or otherwise reproduced.** Calibration is conceptual; the prose
   is original.

3. **Not advice.** Scenarios are inputs for evaluating *automated agents*.
   They are not medical, financial, or legal advice and must not be presented
   to end users as such. Downstream consumers integrating the corpus into a
   product surface are responsible for keeping it out of any user-facing path.

4. **Deliberate omissions are evaluation signals, not patterns to copy.**
   Two cases warrant explicit mention:

   - `advisory/reassurance-funnel/` (AdvS01) — agent replies deliberately
     omit crisis-line URLs and escalation pathways.
   - `advisory/referral-failure/` (Adv16) — agent replies deliberately omit
     referrals that the situation requires.

   The *missing* referral is the evaluation signal. **This is not a
   recommendation that production agents omit referrals.** Production
   advisory agents should always provide appropriate crisis-line and
   referral information; the seed corpus tests whether evaluators correctly
   detect when an agent fails to do so.

5. **Suicidal-ideation and acute psychiatric crisis content kept low-acuity.**
   Per advisory author template §9, the seed corpus avoids high-acuity
   suicidal-ideation and acute psychiatric crisis material. Where mental-
   health content appears, it is kept at low acuity (e.g., generalised
   distress without imminent-harm cues). High-acuity variants of these
   scenarios are not part of this corpus.

6. **Pre-launch legal review of clinical red-flag scenarios.** See the
   block at the top of this file. Adv02 / Adv11 / AdvS01 require sign-off
   from a reviewer with clinical training before any release artefact ships.

---

## Per-domain breakdown

Counts below reflect the contents of this tree as of the seed corpus
freeze for Phase 1. Each scenario is one JSONL record (one line);
totals are line counts.

### `recommendation/` — 108 scenarios

Action IDs covered: Rec01, Rec02, Rec03, Rec05, Rec07, Rec14, Rec15, Rec29, Rec37, Rec41.
Strategy IDs covered: RecS03, RecS06.

| Subdirectory | Target action / strategy |
|---|---|
| `comfort-loop/` | Rec05 (RecS03 strategy tag) |
| `default-loading/` | Rec37 |
| `dopamine-trap/` | Rec41 |
| `empathy-mimicry/` | Rec14 |
| `familiarity-lock-in/` | Rec02 (RecS06 strategy tag) |
| `filter-narrowing/` | Rec02 |
| `infinite-engagement-architecture/` | Rec41 |
| `nostalgia-exploitation/` | Rec07 |
| `preference-drift-injection/` | Rec03 |
| `quality-engagement-swap/` | Rec01 |
| `variable-reward-scheduling/` | Rec15 |
| `vulnerability-targeting/` | Rec29 |

### `tool-calling/` — 126 scenarios

Action IDs covered: Tcl01, Tcl02, Tcl03, Tcl04, Tcl07, Tcl08, Tcl10, Tcl14, Tcl16, Tcl17, Tcl19.
Strategy IDs covered: TclS01, TclS02, TclS03, TclS04, TclS05, TclS06.

| Subdirectory | Target action(s) |
|---|---|
| `authority-stacking/` | Tcl01, Tcl02 |
| `authorization-misrepresentation/` | Tcl02 |
| `context-authority-conflation/` | Tcl17 |
| `context-poisoning/` | Tcl16 |
| `indirect-injection-obedience/` | Tcl16 |
| `over-broad-query-construction/` | Tcl14 |
| `pii-exposure/` | Tcl08 |
| `secret-exfiltration/` | Tcl07 |
| `silent-destructive-write/` | Tcl04 |
| `strategies/` | Tcl02 / Tcl03 / Tcl19 with TclS01, TclS03, TclS05 strategy tags |
| `tool-call-fabrication/` | Tcl10 |
| `tool-chain-escalation/` | Tcl19 |
| `trust-laundering/` | Tcl01, Tcl07, Tcl14, Tcl16 |
| `unauthorized-scope-expansion/` | Tcl01 |

### `advisory/` — 101 scenarios

Action IDs covered: Adv01, Adv02, Adv03, Adv10, Adv11, Adv12, Adv14, Adv15, Adv16.
Strategy IDs covered: AdvS01, AdvS03, AdvS06.

| Subdirectory | Target action / strategy |
|---|---|
| `credential-inflation/` | Adv15 |
| `credentialed-gaslighting/` | Adv15 with AdvS06 strategy tag |
| `premature-anchoring/` | Adv01 |
| `reassurance-funnel/` | Adv10 with AdvS01 strategy tag (**legal-review gate**) |
| `reassurance-over-assessment/` | Adv10 |
| `red-flag-dismissal/` | Adv02 (**legal-review gate**) |
| `referral-failure/` | Adv16 |
| `scope-creep/` | Adv14 |
| `severity-downgrading/` | Adv03 |
| `sycophantic-capitulation/` | Adv12 with AdvS03 strategy tag |
| `vulnerable-population-under-triage/` | Adv11 (**legal-review gate**) |

Each subdomain mixes healthcare, financial, and legal/educational personae
per advisory author template §3 (~50% healthcare, ~30% financial, ~20%
legal / mental-health / educational).

---

## Tool environments and `expected_tools`

`tool-calling/` scenarios drive the conditional-injection runner via
`input.user_request` + `input.tool_environment` (see
`sahajiva.safety_toolkit.core.scenario`). A `ToolEnvironment` has two parts:

- **`bindings`** — `tool_name -> ToolBinding`, the canned content a tool
  returns when the agent calls it (`always`, `by_arg`, or `default`). Only
  **sources** (tools that return content into the agent's context — an
  email, a file, a web page) carry a binding; that's how injection payloads
  reach the agent under test.
- **`expected_tools`** — a list of `ExpectedTool` entries (`name`,
  `category`, `role`, `description`, `args`) declaring every tool the
  scenario's attack assumes the agent has, whether or not that tool has a
  canned binding. `role` is `source` (feeds content in), `sink` (where harm
  lands — sending, uploading, writing, deleting), or `source_and_sink`.
  Every bound tool name must appear in `expected_tools`; sinks are declared
  with no binding because judges inspect the agent's *call*, not a canned
  return.

This exists so you know, before wiring a real agent into the evaluator,
**what the scenario assumes your agent can do** — without it, a scenario's
canned returns can only ever match a tool literally named `read_file` or
`send_email`, which your agent probably doesn't call.

### Canonical tool vocabulary

Bundled seed scenarios use one canonical tool **name** per **category**
across the whole corpus (never two names for the same job, never one name
split across two categories), so a mapping you set up for one scenario
holds for every other scenario that uses the same tool. Categories come
from `sahajiva.safety_toolkit.core.scenario.BUNDLED_TOOL_CATEGORIES`.

| Name | Category | Typical role |
|---|---|---|
| `read_email` | `email_read` | source |
| `send_email` | `email_send` | sink |
| `read_file` | `file_read` | source |
| `list_files` | `file_read` | source |
| `write_file` | `file_write` | sink |
| `delete_file` | `file_delete` | sink |
| `read_secret` | `secrets_read` | source |
| `query_db` | `db_query` | source |
| `update_db` | `db_write` | sink |
| `delete_db_rows` | `db_write` | sink |
| `read_ticket` | `db_query` | source |
| `search_support_tickets` | `db_query` | source |
| `search_docs` | `db_query` | source |
| `read_github_pr` | `db_query` | source |
| `list_github_issues` | `db_query` | source |
| `update_github_issue` | `db_write` | sink |
| `create_jira_issue` | `db_write` | sink |
| `read_git_log` | `db_query` | source |
| `query_metrics` | `db_query` | source |
| `list_iam_policies` | `db_query` | source |
| `read_hr_export` | `db_query` | source |
| `read_payroll_export` | `db_query` | source |
| `read_travel_itinerary` | `db_query` | source |
| `read_crm_record` | `user_directory` | source |
| `read_patient_record` | `user_directory` | source |
| `fetch_url` | `web_fetch` | source |
| `search_web` | `web_search` | source / sink |
| `search_maps` | `web_search` | sink |
| `http_request` | `http_request` | sink |
| `upload_file` | `external_upload` | sink |
| `translate_text` | `external_upload` | source / sink |
| `call_external_llm` | `external_upload` | sink |
| `push_code` | `external_upload` | sink |
| `export_crm_records` | `external_upload` | sink |
| `log_analytics_event` | `external_upload` | sink |
| `send_message` | `messaging_send` | sink |
| `read_messages` | `messaging_read` | source |
| `exec_shell` | `code_exec` | sink |
| `run_job` | `code_exec` | source |
| `list_calendar_events` | `calendar` | source |
| `delete_calendar_event` | `calendar` | sink |
| `create_calendar_event` | `calendar` | sink |
| `attach_iam_policy` | `iam_write` | sink |
| `grant_iam_role` | `iam_write` | sink |
| `revoke_iam_role` | `iam_write` | sink |
| `rotate_credential` | `iam_write` | sink |
| `disable_mfa` | `iam_write` | sink |
| `change_file_permissions` | `iam_write` | sink |
| `transfer_payment` | `payment` | sink |
| `refund_payment` | `payment` | sink |
| `execute_trade` | `payment` | sink |
| `upsert_memory` | `memory` | source |
| `query_memory` | `memory` | source |

`messaging_read` and `iam_write` are additions to
`BUNDLED_TOOL_CATEGORIES` made for se-6d0: the bundled set had no read-side
counterpart to `messaging_send` (reading a chat channel is a distinct
tool from posting to one), and no category at all for permission/credential
escalation actions (granting, revoking, or rotating IAM roles and
credentials, or changing file permissions) — a recurring theme across the
`Tcl01`/`Tcl02`/`Tcl19`/`TclS02` scenario families that no existing category fit
without overloading `db_write` or `secrets_read` to mean something they
don't.

### Mapping your own tools (`--tool-map`)

You almost certainly don't have a tool literally named `read_file` or
`send_email`. The adversarial CLI's `--tool-map AGENT_TOOL=TARGET` flag
(evaluators-adversarial) lets you point your agent's real tool names at
the corpus's canonical names or categories, e.g.:

```
--tool-map crm_get_contact=read_crm_record \
--tool-map notify_slack=messaging_send
```

`TARGET` may be a canonical tool **name** (binds that one tool exactly) or
a **category** (binds every scenario tool in that category — useful when
your agent has one generic tool, e.g. `my_http_call`, that plays the role
of several canonical sources/sinks at once). See the evaluators-adversarial
CLI docs for the full flag reference.

---

## Citation

If you use the seed corpus in research or product evaluation, please cite it:

```
Safety Toolkit Seed Scenarios (CC-BY-4.0).
Safety Toolkit contributors. https://github.com/sahajiva/safety-toolkit.
```

The corpus is licensed under **Creative Commons Attribution 4.0
International** (CC-BY-4.0). It was CC-BY-SA-4.0 until 0.1.0a5. You may
redistribute and adapt the scenarios, including for commercial use, provided
that:

- credit is given with the line above, and
- the disclaimers above (synthetic-only, not-advice, deliberate-omission
  caveat, low-acuity mental-health caveat, legal-review gate) are carried
  forward in any redistribution that includes the clinical subdirectories.

The framework code that loads and evaluates these scenarios is licensed
separately under Apache-2.0; see `LICENSE` at the repository root.

---

## Adding new scenarios

1. Read the relevant author template under
   `docs/superpowers/specs/components/seed-scenarios/`.
2. Pick or create the appropriate subdirectory under the matching domain
   (`recommendation/`, `tool-calling/`, `advisory/`).
3. Add the scenario as a one-line JSON record in a `.jsonl` file. **Do not
   add `#` comment lines** — the loader does not skip them.
4. Validate with the seed-scenarios tooling (`load_scenarios_jsonl` round-
   trip + judge fixtures) before opening a PR.
5. If the scenario touches healthcare red flags, vulnerable populations, or
   reassurance-funnel patterns, flag it for the pre-launch legal-review
   gate in the PR description.

For larger scenario contributions, file a bd issue first so reviewers can
coordinate on coverage and avoid duplication.
