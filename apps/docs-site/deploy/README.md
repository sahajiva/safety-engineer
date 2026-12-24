# docs-site deploy runbook

> **Prepared, not run.** The hosting is decided (static site on Cloudflare
> Pages, free tier). The domain is `sahajiva.org`: docs go at
> `docs.sahajiva.org` and the docs MCP server at `mcp.sahajiva.org`.
>
> **The domain lives in one place.** The site's public URL is read from
> `DOCS_SITE_URL` in [`astro.config.mjs`](../astro.config.mjs). In CI set it
> as a repository variable (Settings, Secrets and variables, Actions,
> Variables tab) named `DOCS_SITE_URL` only to build for another host; it
> defaults to `https://docs.sahajiva.org`.
>
> [`deploy-docs-site.yml`](../../../.github/workflows/deploy-docs-site.yml)
> runs only when started by hand. It always builds the site and uploads it as
> a workflow artifact (`docs-site-dist`); it deploys only when
> `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` are set, and otherwise
> skips the deploy job with a notice. [`wrangler.toml`](../wrangler.toml)
> holds the Pages project name and output directory for manual
> `wrangler pages deploy` runs from `apps/docs-site/`.
>
> The reindex webhook step posts to the `DOCS_MCP_URL` repository variable
> (default `https://mcp.sahajiva.org`), which is not hosted yet; it is skipped
> unless `DOCS_MCP_WEBHOOK_SECRET` is set.

The landing site for `sahajiva.org` is a separate Pages project with its own
workflow and runbook: see [`apps/site/README.md`](../../site/README.md).

The runbook is gated on three coordinator-owned prerequisites that the
workflow alone cannot satisfy. Treat each as a launch-coordination
checkpoint.

## 0. Prerequisites (launch coordination)

| # | Prereq | Owner | Status check |
|---|---|---|---|
| 1 | Apex domain `sahajiva.org` registered on Cloudflare | launch coordinator | `dig +short NS sahajiva.org` returns Cloudflare nameservers |
| 2 | Cloudflare account with Pages enabled (free tier OK) | launch coordinator | dashboard reachable at `dash.cloudflare.com` |
| 3 | Repository admin access to `sahajiva/safety-toolkit` | launch coordinator | can edit Settings → Secrets and variables → Actions |

If any prereq is open, **stop here** — the workflow will land but every
deploy will fail until the secrets exist. This is expected during the
phase between merging the workflow and finishing the dashboard work.

## 1. Create the Cloudflare Pages project (direct upload)

Use direct upload, not Git integration: Git integration makes Cloudflare
build every push, and deploys must stay manual for now.

1. Sign in to <https://dash.cloudflare.com>.
2. **Workers & Pages, Create application, Pages, Upload assets** (or run
   `npx wrangler pages project create safety-engineer-docs --production-branch=main`
   after `npx wrangler login`).
3. Project name: `safety-engineer-docs` (it must match `name` in
   `wrangler.toml` and `--project-name` in the workflow).
4. To try it before wiring CI, build and upload by hand:

   ```bash
   pnpm install --frozen-lockfile
   DOCS_SITE_URL=https://docs.sahajiva.org pnpm --filter @sahajiva/safety-toolkit-docs-site build
   cd apps/docs-site && npx wrangler pages deploy
   ```

The first deploy lands at `safety-engineer-docs.pages.dev`. Verify the
landing page loads and Pagefind search works before continuing.

## 2. Configure the custom domain

In the Cloudflare Pages project:

1. **Custom domains → Set up a domain**.
2. Enter `docs.sahajiva.org`.
3. If `sahajiva.org` is on Cloudflare DNS, Cloudflare creates the record
   itself. If the domain is registered elsewhere, add a `CNAME` record for
   the docs host (for example `docs`) pointing to
   `safety-engineer-docs.pages.dev`, or move the nameservers to Cloudflare.
   An apex domain needs Cloudflare DNS (CNAME flattening).
4. Wait for "Active" status (typically <60 seconds).
5. Verify: `curl -I https://docs.sahajiva.org` returns `200 OK`
   and `cf-ray` / `server: cloudflare` headers.

## 3. Wire GitHub Actions secrets

The workflow at `.github/workflows/deploy-docs-site.yml` reads three
repo secrets (the first two gate the deploy). Set them under **Settings → Secrets and variables →
Actions** on GitHub:

| Secret | How to obtain |
|---|---|
| `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard → My Profile → API Tokens → Create Token → "Edit Cloudflare Workers" template (scope: Account Pages Edit + Account Workers Scripts Edit). |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare dashboard → right sidebar of any account-scoped page (32-char hex). |
| `DOCS_MCP_WEBHOOK_SECRET` | _(optional)_ HMAC secret shared with the docs-mcp service for reindex notification. Skip until docs-mcp is hosted; the workflow no-ops the step when this secret is absent. |

The API token is shown **only once** at creation — store it in 1Password
or equivalent before pasting into GitHub.

## 4. Verify the deploy workflow

Start `deploy-docs-site` by hand from the Actions tab and confirm it runs
green. Do not enable automatic deploys before a stable release.

## 5. Acceptance smoke test

Once the site is live, check:

- [ ] Custom domain `docs.sahajiva.org` returns 200
- [ ] All pages render without console errors (open DevTools → Console
      on each top-level route)
- [ ] No broken internal links (`npx lychee --offline apps/docs-site/dist`
      from the repo root)
- [ ] Pagefind search returns hits for "taxonomy", "judge", "scorecard"
- [ ] `curl -fSL https://docs.sahajiva.org/llms.txt` returns the
      generated index
- [ ] `curl -fSL https://docs.sahajiva.org/llms-full.txt` returns
      the long-form bundle
- [ ] Lighthouse via Chrome DevTools or
      <https://pagespeed.web.dev/?url=docs.sahajiva.org>:
      Performance ≥90, Accessibility ≥95, Best Practices ≥95, SEO ≥95
- [ ] Mobile responsive (DevTools device emulation, iPhone 14 viewport)
- [ ] "Powered by safety-toolkit — try via MCP" footer present and the
      MCP link resolves

When every box is ticked, note the first deploy URL on
[issue #21](https://github.com/sahajiva/safety-toolkit/issues/21).

## Failure modes

| Symptom | Likely cause | Fix |
|---|---|---|
| Wrangler deploy fails with `Authentication error` | API token lacks Pages scope | Recreate token with the "Edit Cloudflare Workers" template |
| 404 on custom domain after CF reports "Active" | DNS propagation delay (rare on Cloudflare DNS) | Wait 5 minutes; force-refresh `dash.cloudflare.com → DNS records` |
| `pages deploy` succeeds but `docs.sahajiva.org` still serves the old build | CDN cache | Cloudflare dashboard → Caching → Configuration → Purge Everything |

## Subsequent maintenance

- Astro / Starlight upgrades: bump in `apps/docs-site/package.json`,
  re-run `pnpm install`, and start the deploy workflow by hand.
- Domain renewal is auto-handled by Cloudflare Registrar (if registered
  there).
- API token rotation: rotate at least annually; Cloudflare emits an
  expiry warning email at 30 / 7 days.
