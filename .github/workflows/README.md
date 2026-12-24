# GitHub Actions workflows

This directory hosts the CI verification gates required by `CLAUDE.md` —
type-check, lint, tests, build, license-header, and DCO sign-off. Workflows
are split into one file per concern so failures are scoped clearly in the PR
checks UI. All gates run against the uv + pnpm workspace roots established
by issue `se-dn7` (`/pyproject.toml`, `/pnpm-workspace.yaml`).

## Workflows

### `python-ci.yml`

Runs the Python verification matrix on every pull request and on every push
to `main`. Matrix: Python 3.12 + 3.13 on `ubuntu-latest`. Steps install uv
via `astral-sh/setup-uv@v3` (with cache), `uv sync` from the workspace root,
then `ruff check`, `ruff format --check`, `pyright` (strict, against
`packages/core/`), and `pytest` with a 90 % branch-coverage floor on
`sahajiva.safety_toolkit.core`.

### `ts-ci.yml`

Runs the TypeScript verification suite on every pull request and on every
push to `main`. Uses `pnpm/action-setup@v4` plus `actions/setup-node@v4`
pinned to Node 22 (LTS, matches `tech-stack.md` §4.2) with the built-in
pnpm cache. Executes `pnpm install -r --frozen-lockfile`, then
`biome check src`, `tsc --noEmit`, `pnpm -r build`, and `pnpm -r test`
across every package in the pnpm workspace.

### `dco-check.yml`

Validates that every commit in a pull request carries a `Signed-off-by:`
trailer per the DCO contract in `CLAUDE.md`. Runs only on `pull_request`
events (a missing sign-off on `main` would mean a missed gate upstream).
Uses `actions/checkout@v4` with `fetch-depth: 0` so the
`origin/<base>..HEAD` range is computable, then iterates the commit list
with `git show -s --format='%(trailers:key=Signed-off-by,...)'` and fails
with a remediation message if any commit lacks a trailer.

### `license-header.yml`

Scans newly-added or modified `.py` / `.ts` / `.tsx` / `.astro` files in
the PR diff for an `SPDX-License-Identifier: Apache-2.0` header in the
first five lines. **Currently warn-only**: existing source files do not
yet carry SPDX headers, so making this gate fail would block every PR
until the backfill lands. A follow-up bd issue tracks (a) backfilling
SPDX headers on all current source files and (b) flipping this gate to
hard-fail in a separate PR.

### `release.yml`

Manual only. Builds every package in dependency order, checks metadata and
installs the built wheels in a new environment. It publishes to PyPI or
TestPyPI by trusted publishing only when a target is chosen, the confirmation
phrase is typed and a reviewer approves the protected environment. See
`docs/RELEASING.md`.

### `deploy-docs-mcp.yml`, `deploy-docs-site.yml` and `deploy-site.yml`

Manual only. A first job, `secrets-check`, looks for the deploy secrets. If a
required one is missing, the `deploy` job is skipped, the run does not fail,
and an annotation on the run names what is missing.

| Workflow | Required | Optional |
|---|---|---|
| `deploy-docs-mcp.yml` | `FLY_API_TOKEN` | none |
| `deploy-docs-site.yml` | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | `DOCS_MCP_WEBHOOK_SECRET` (reindex notification) |
| `deploy-site.yml` | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID` | none |

`deploy-docs-site.yml` deploys the documentation (`apps/docs-site`) to the
Cloudflare Pages project `safety-engineer-docs`. `deploy-site.yml` deploys the
landing site (`apps/site`) to the project `sahajiva-site`. Both use the same
two Cloudflare secrets.

The check only tests that a secret is non-empty, not that it works.

## Conventions

- Triggers: `pull_request` for every gate; `push: branches: [main]` for
  python-ci and ts-ci so the merge commit is also covered.
- Concurrency: each workflow defines a `concurrency.group` keyed on the
  ref so stacked pushes to the same PR cancel in-flight runs.
- Untrusted inputs from `github.event.pull_request.*` are always passed
  via `env:` blocks, never interpolated directly into `run:` scripts.
- The CI gates reference no secrets; they are pure lint/test/build/check
  gates.
