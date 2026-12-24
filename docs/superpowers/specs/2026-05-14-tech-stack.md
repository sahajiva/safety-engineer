# Safety Toolkit — Tech Stack

> **Licence update (2026-12-23):** the seed scenarios are CC-BY-4.0 from the first release (CC-BY-SA-4.0 until 0.1.0a5). Where this spec says CC-BY-SA-4.0, read CC-BY-4.0; `LICENSE-DATA` is current.

> **Date:** 2026-05-14
> **Status:** Phase 1 decisions locked; later phases extended as we approach them
> **Scope:** Tech stack decisions per project phase, with explicit defers for premature commitments
> **Companion docs:** `2026-05-14-implementation-overview.md`, `2026-05-14-conventions.md`

---

## 1. Discipline

Stack decisions are **phase-incremental**. Phase 1 only commits to what Phase 1 needs. Phase 2 decisions get added when we approach Phase 2; not before.

Why: decisions about trace storage made before we know what trace volumes look like are guaranteed to be wrong. Same for auth, deploy target, BAA infrastructure, voice adapter platforms. We make decisions when the cost of making them is lower than the cost of deferring.

Each phase's decisions are append-only — once locked, they stay. If a Phase 1 choice turns out wrong, we revisit it explicitly with a decision-log entry, not a silent migration.

---

## 2. Languages

Locked at the start because everything else cascades from this.

| Where | Language | Why |
|---|---|---|
| Core, adapters, judges, scenarios tooling, MCP servers | **Python 3.12+** | ML-flavored ecosystem alignment (PyRIT, Inspect AI, LangChain, DeepEval, Argilla, Hugging Face). Eval is rarely CPU-bound; runtime speed is fine. |
| Docs site | **TypeScript (strict)** | UI-flavored ecosystem alignment; React maturity |

The Python-for-ML / TS-for-UI split is durable. We're not unifying.

---

## 3. Repository Layout

Cross-repo dependencies go through published packages (PyPI, npm).

### 3.1 Public OSS monorepo skeleton

```
safety-toolkit/
├── packages/                        # Python packages (uv workspaces)
│   ├── core/                        # sahajiva-safety-toolkit-core (taxonomy types, schemas, judge interface)
│   ├── adapters-text/               # text SDK adapters (LangChain, OpenAI Agents, Anthropic SDK)
│   ├── adapters-mcp/                # MCP eval server (for tool-calling agent eval)
│   ├── adapters-replay/             # replay adapters (LangSmith, Langfuse, Phoenix, OTel)
│   ├── judges-rule/                 # rule-based judge primitives
│   ├── judges-llm/                  # LLM-as-judge primitives
│   ├── scorecard/                   # severity rollup, action-rate aggregation
│   └── scenarios-tooling/           # scenario authoring + refresh helpers
├── apps/                            # deployable apps
│   ├── docs-site/                   # Astro Starlight (TS via pnpm workspace)
│   └── docs-mcp/                    # docs MCP server (Python via uv workspace)
├── data/
│   └── seed-scenarios/              # CC-BY-SA, public, ~100 per L4 domain
├── docs/
│   └── superpowers/                 # specs + plans (existing)
├── .github/
│   └── workflows/                   # CI (path-filtered)
├── pyproject.toml                   # uv workspace root
├── pnpm-workspace.yaml              # pnpm workspace root
├── lefthook.yml                     # cross-language pre-commit
├── CLAUDE.md                        # agent contract (next deliverable)
└── README.md
```

Two workspace roots in one repo (uv for Python under `packages/` + `apps/docs-mcp/`, pnpm for TS under `apps/docs-site/`) is fine. CI runs them independently with path filters.

## 4. Phase 1 Stack

Everything below is locked for Phase 1.

### 4.1 Python tooling

| Tool | Choice | Replaces |
|---|---|---|
| Package manager + workspaces | **uv** | Poetry, pip-tools, Hatch |
| Type checker | **pyright** (strict mode) | mypy |
| Linter + formatter | **ruff** | flake8, isort, black, pyupgrade, pylint |
| Tests | **pytest** | unittest |
| Min Python | **3.12** | — |
| Required: ruff config in repo root, type-check in CI | — | — |

### 4.2 TypeScript tooling (for docs site)

| Tool | Choice | Replaces |
|---|---|---|
| Package manager + workspaces | **pnpm** | npm/yarn |
| Type checker | **tsc strict** | — |
| Linter + formatter | **biome** | eslint + prettier |
| Tests | **vitest** | jest |
| Node version | **22 LTS** | — |

### 4.3 Documentation

| Component | Choice |
|---|---|
| Docs site framework | **Astro Starlight** |
| Static search | **Pagefind** (Starlight default) |
| `llms.txt` + `llms-full.txt` | Auto-generated at build via `astro-llms-txt` plugin or custom integration; emitted at `/llms.txt` and `/llms-full.txt` |
| Docs MCP server | **Separate Python service** in `apps/docs-mcp/`; uses official `mcp` Python SDK; exposes docs content as MCP resources + a search tool |
| Docs MCP endpoint | `mcp.sahajiva.org` (HTTP/SSE transport for remote MCP clients) |
| Footer credibility link | "Powered by safety-toolkit — try it via MCP" → instructions to connect Claude Desktop / Cursor / Continue |

The docs MCP server is itself open-source code in the public repo and demonstrates the patterns we recommend for any MCP server author. **It's both useful and a credibility signal that we ship the patterns we evangelize.**

Content sync between docs site and docs MCP server: docs MCP reads markdown from the local filesystem at startup and on a webhook trigger from GitHub. Cold-start indexing is fine for our scale.

### 4.4 Hosting (Phase 1)

| Asset | Host | Cost (Phase 1 scale) |
|---|---|---|
| Docs site (`docs.sahajiva.org`) | **Cloudflare Pages** | Free |
| Docs MCP server (`mcp.sahajiva.org`) | **Fly.io** | ~$5-10/mo |
| Landing page (`sahajiva.org`) | **Cloudflare Pages** (separate Astro project or simple static page) | Free |
| DNS + registrar | **Cloudflare Registrar + Cloudflare DNS** | At-cost |

### 4.5 CI / CD

| Concern | Choice |
|---|---|
| CI runner | **GitHub Actions** |
| Workflow strategy | **Path-filtered** — Python jobs run on `packages/**` and `apps/docs-mcp/**` changes; TS jobs run on `apps/docs-site/**` changes; docs-build job runs on docs content changes |
| Pre-commit hooks | **lefthook** (cross-language; Python + TS in one config) |
| Required CI checks | type-check, lint, tests, build, license-header check |
| Branch protection | Main branch protected; require all CI to pass + 1 review for non-trivial PRs |

### 4.6 Package publishing

| Concern | Choice |
|---|---|
| Python | **PyPI** for all `sahajiva-safety-toolkit-*` packages; trusted publisher (no API tokens) via PyPI's GitHub Actions OIDC integration |
| TypeScript | **npm** (no Phase 1 TS packages to publish; reserved for Phase 2 if we publish a JS adapter) |
| Datasets | **Hugging Face Datasets Hub** for seed scenarios |
| Naming convention | PyPI: `sahajiva-safety-toolkit-core`, `sahajiva-safety-toolkit-adapters-text`, etc. (kebab-case with `sahajiva-safety-toolkit-` prefix). Python imports: `sahajiva.safety_toolkit.core`, `sahajiva.safety_toolkit.adapters.text` (snake_case namespace package). |

### 4.7 Versioning + commits

| Concern | Choice |
|---|---|
| Commit format | **Conventional Commits** (`feat:`, `fix:`, `docs:`, `refactor:`, etc.) |
| Versioning | **semver** for all packages |
| Changelog automation | **release-please** (Google-stewarded; reads Conventional Commits, auto-generates CHANGELOG.md, opens release PRs) |
| Independent vs. fixed versioning | **Independent versions per package** (each `sahajiva-safety-toolkit-*` package versions on its own) |

### 4.8 License hygiene

| Concern | Choice |
|---|---|
| OSS license | **Apache 2.0** (LICENSE file in repo root) |
| Source license headers | **SPDX format** (`# SPDX-License-Identifier: Apache-2.0`); auto-checked in CI |
| Contributor agreement | **DCO sign-off** (`git commit -s`); no CLA |
| Third-party license scanning | TBD — likely FOSSA or `pip-licenses` + script in Phase 2 |
| SBOM | Generate at release for each package; `cyclonedx-py` for Python |
| Data license | Seed scenarios under **CC-BY-SA-4.0** |

### 4.9 Observability of the OSS framework itself

Phase 1 tooling for *our* product, not what our customers monitor:

| Concern | Choice |
|---|---|
| Error tracking (docs site, docs MCP) | **Sentry** (free tier) |
| Uptime monitoring | **Better Stack** or **UptimeRobot** (free tier) |
| Analytics (docs site) | **Plausible** (privacy-friendly; not Google Analytics) |

---

## 5. Phase 1 Explicit Defers

We **do not decide these now.** Listed so they are not re-decided by accident: trace storage architecture, job queue for a cross-model pipeline, LLM client library, annotator pipeline, and voice / multi-modal adapter infrastructure.

---

## 6. Anti-patterns we won't adopt

- **Bazel.** Too heavy for our scale; uv + pnpm with path-filtered CI is sufficient.
- **Hand-rolled trace format.** Extend OTel GenAI semantic conventions.
- **License changes mid-flight.** Apache 2.0 is forever.
- **Microservices for Phase 1.** docs-mcp is the only standalone service; everything else is a library.
- **Custom CI runners.** GitHub Actions hosted runners are fine until they aren't.

---

## 7. Cross-phase invariants

These don't change between phases:

| Invariant | Where defined |
|---|---|
| Trace schema (`sahajiva.safety_toolkit.*` extensions over OTel GenAI) | `PORTFOLIO-thesis.md` §3.X (Trace Schema Contract) |
| Taxonomy contract (L1–L4) | `TAXONOMY-layer1-4*.md` |
| Apache 2.0 license | this doc §4.8 |
| Python 3.12+ minimum | this doc §4.1 |
| Conventional Commits | this doc §4.7 |
| DCO sign-off for OSS contributions | this doc §4.8 |

If any of these change, treat it as a high-impact decision; document in the decision log.

---

## 8. Decision Log

| Decision | Choice | Rationale |
|---|---|---|
| Core language for ML/eval | Python 3.12+ | Ecosystem alignment with PyRIT/Inspect AI/LangChain/DeepEval/HuggingFace |
| Language for UI | TypeScript strict | UI ecosystem alignment; React maturity |
| Repo strategy | One monorepo, published to PyPI | Downstream projects consume the same published packages |
| Python tooling | uv + pyright + ruff + pytest | Astral's modern stack; fastest + best types + best lint |
| TS tooling | pnpm + tsc strict + biome + vitest | Modern, fast, single-config |
| Docs site framework | Astro Starlight | Self-deployed, full control, Pagefind search default; AI features added as separate components |
| Docs MCP server | Separate Python service in OSS repo | On-brand (we ship the patterns we evangelize); deployable to Fly.io |
| Docs hosting | Cloudflare Pages | Free, Astro-friendly |
| Docs MCP hosting | Fly.io | Python-friendly, simple deploys |
| Domain registrar | Cloudflare Registrar | At-cost; consolidates DNS |
| CI | GitHub Actions with path filters | Default; sufficient for our scale |
| Pre-commit | lefthook | Cross-language single config |
| Versioning | release-please + Conventional Commits + semver | OSS standard; automates changelog |
| Independent vs. fixed package versions | Independent | Each package can ship at its own cadence |
| OSS license | Apache 2.0 | Forever |
| Contributor agreement | DCO sign-off (no CLA) | Lower friction for OSS contributors |
| Min Python | 3.12 | Type-system features (PEP 695) we'll use |
| Phase 1 explicit defers | Trace storage, job queue, LLM client library | Deciding now is premature |

---

## 9. Open Questions

- Trace storage architecture
- Job queue / cross-model pipeline
- LLM client library (LiteLLM evaluation)
