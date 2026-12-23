# Task 9: Cloudflare Pages deploy + custom domain

> **App:** `apps/docs-site/`
> **Status:** Phase 1 task — last; activates the live site
> **Dependencies:** tasks 1-8 (all content + scaffolding)
> **Parallelizable with:** none — must be last

---

## 1. Scope

Create the Cloudflare Pages project, configure the custom domain `docs.sahajiva.org`, set up CI deploy on merge to main. After this task, the site is live and the Phase 1 exit-criterion-6 ("docs site live at docs.sahajiva.org") is verified.

## 2. Inputs

- All prior docs-site tasks (content must be complete)
- Cloudflare account with the `sahajiva.org` domain registered
- GitHub repository with the docs-site source

## 3. Outputs

```
apps/docs-site/
├── .github/workflows/
│   └── deploy-docs-site.yml     # CI deploy on merge to main
└── deploy/
    └── README.md                # one-time setup instructions
```

(Cloudflare Pages project setup is interactive via the Cloudflare dashboard; documented in `deploy/README.md`.)

## 4. Implementation notes

### 4.1 Cloudflare Pages project setup (one-time, interactive)

Steps documented in `deploy/README.md`:
1. Log in to Cloudflare dashboard
2. Workers & Pages → Create application → Pages → Connect to Git
3. Select the safety-engineer GitHub repo
4. Set:
   - Project name: `safety-engineer-docs`
   - Production branch: `main`
   - Build command: `cd apps/docs-site && pnpm install && pnpm build`
   - Build output directory: `apps/docs-site/dist`
   - Root directory: `/` (repo root, not the subdirectory)
5. Environment variables: `NODE_VERSION=22`
6. Save and trigger first build

### 4.2 Custom domain

In Cloudflare Pages project settings:
- Custom domains → Set up a domain → `docs.sahajiva.org`
- Cloudflare auto-creates the CNAME (since the domain is on Cloudflare DNS)

### 4.3 CI workflow

```yaml
# .github/workflows/deploy-docs-site.yml
name: Deploy docs-site
on:
  push:
    branches: [main]
    paths: ['apps/docs-site/**', 'TAXONOMY-*.md', 'PORTFOLIO-thesis.md']

jobs:
  deploy:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: pnpm/action-setup@v4
        with:
          version: 9
      - uses: actions/setup-node@v4
        with:
          node-version: '22'
          cache: 'pnpm'
          cache-dependency-path: apps/docs-site/pnpm-lock.yaml
      - name: Install
        working-directory: apps/docs-site
        run: pnpm install --frozen-lockfile
      - name: Build
        working-directory: apps/docs-site
        run: pnpm build
      - name: Deploy to Cloudflare Pages
        uses: cloudflare/wrangler-action@v3
        with:
          apiToken: ${{ secrets.CLOUDFLARE_API_TOKEN }}
          accountId: ${{ secrets.CLOUDFLARE_ACCOUNT_ID }}
          command: pages deploy apps/docs-site/dist --project-name=safety-engineer-docs
```

Cloudflare Pages also auto-deploys on Git push (no CI needed if using their built-in integration). The CI workflow is a backup / verification.

### 4.4 Webhook to docs-mcp

After deploy, trigger a content refresh in `apps/docs-mcp` (per docs-mcp task 5). Add as a final step in the workflow:

```yaml
      - name: Notify docs-mcp to reindex
        run: |
          curl -X POST https://mcp.sahajiva.org/webhook \
            -H "X-Hub-Signature-256: sha256=..." \
            -d '{"ref": "refs/heads/main"}'
```

## 5. Acceptance criteria

| # | Criterion | Verification |
|---|---|---|
| 1 | Cloudflare Pages project created | manual via dashboard |
| 2 | Custom domain `docs.sahajiva.org` configured | manual |
| 3 | First deploy succeeds | observation |
| 4 | Site accessible at `https://docs.sahajiva.org` | manual `curl` |
| 5 | CI workflow deploys on merge to main | observation (test PR) |
| 6 | All pages render without console errors | manual smoke test |
| 7 | No broken internal links | lychee or similar link checker |
| 8 | Pagefind search works | manual |
| 9 | `/llms.txt` and `/llms-full.txt` accessible at custom domain | `curl` |
| 10 | Lighthouse scores: Performance ≥90, Accessibility ≥95, Best Practices ≥95, SEO ≥95 | manual via Chrome DevTools or PageSpeed Insights |
| 11 | Mobile-responsive (Starlight handles by default; verify) | manual |
| 12 | "Powered by safety-engineer — try via MCP" footer present and links work | manual smoke |
| 13 | No in-scope TODOs in the entire `apps/docs-site/` tree | grep |

## 6. Definition of Done

Per implementation-overview.md §8. All 13 met. **The deployed-and-accessible verification IS Phase 1 exit-criterion-6.**

## 7. Time estimate

1.5 hours (mostly Cloudflare dashboard clicks).

## 8. Notes / gotchas

- **Domain `sahajiva.org` is registered** (Cloudflare); DNS records and custom domains remain for this task. Track separately in launch coordination.
- **First build may take ~2-3 minutes** on Cloudflare Pages (cold cache). Subsequent builds are ~30 seconds.
- **Auto-deploy via Cloudflare's Git integration is sufficient** for most cases. The CI workflow provides an audit trail + can run additional checks (lint, test) before deploy.
- **Cache headers** — Cloudflare Pages serves with sensible defaults; tune in dashboard if needed.
- **Preview deployments** — Cloudflare auto-creates preview URLs for every PR. Useful for content review before merge.
