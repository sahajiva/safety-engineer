# Docs MCP -- Fly.io deployment runbook

> **Spec:** `docs/superpowers/specs/components/docs-mcp/06-fly-deploy.md`
> **bd issue:** `se-xuu` (Phase 1 exit criterion 7)
>
> **Draft, not run.** Nothing here has been deployed. The domain is
> `sahajiva.org`: the MCP server is `mcp.sahajiva.org`, the docs site
> `docs.sahajiva.org`.

This runbook covers the one-time setup that has to happen on a human's
laptop / browser before the GitHub Actions workflow at
`.github/workflows/deploy-docs-mcp.yml` can take over. Steps marked
**HUMAN ACTION:** require dashboard or interactive CLI access and
cannot be performed by an automated agent.

The workflow runs only when started by hand (`workflow_dispatch`).

---

## Prerequisites

- A Fly.io account with billing enabled (small Phase-1 footprint:
  shared 1x CPU + 512 MB RAM, ~$5/mo).
- The `flyctl` CLI installed locally (`brew install flyctl` or
  `curl -L https://fly.io/install.sh | sh`).
- The domain `sahajiva.org` configured on Cloudflare DNS (per
  `se-2fb` -- the docs-site setup runbook).
- Repo write access to set GitHub Actions secrets.

---

## One-time setup

### 1. Authenticate to Fly.io

**HUMAN ACTION:** Run on your laptop:

```bash
flyctl auth login
```

This opens a browser, authenticates against Fly, and stores a token in
`~/.fly/config.yml`. Required before any other `flyctl` command works.

### 2. Create the Fly app

**HUMAN ACTION:** Run from the repo root:

```bash
flyctl apps create safety-engineer-docs-mcp --org personal
```

The app name is locked -- it has to match `app = "safety-engineer-docs-mcp"`
in `apps/docs-mcp/fly.toml`. Choose the org that owns the billing
account.

### 3. Generate + set the GitHub webhook secret

**HUMAN ACTION:** Generate a 32-byte secret:

```bash
WEBHOOK_SECRET=$(openssl rand -hex 32)
echo "Save this value -- you will paste it twice (Fly + GitHub):"
echo "$WEBHOOK_SECRET"
```

Set it on the Fly app:

```bash
flyctl secrets set \
  SAFETY_ENGINEER_DOCS_MCP_REFRESH_WEBHOOK_SECRET="$WEBHOOK_SECRET" \
  --config apps/docs-mcp/fly.toml
```

You will paste the same value into the GitHub repo secrets in step 6
and into the GitHub webhook config in step 7.

### 4. Create the TLS certificate + DNS record

**HUMAN ACTION:** Tell Fly to provision a cert:

```bash
flyctl certs create mcp.sahajiva.org --config apps/docs-mcp/fly.toml
```

Fly will print DNS records to add. Open the Cloudflare dashboard for
`sahajiva.org` and add a `CNAME` record:

- **Name:** `mcp`
- **Target:** `safety-engineer-docs-mcp.fly.dev`
- **Proxy status:** DNS only (grey cloud) -- Cloudflare's proxy
  interferes with Fly's TLS handshake; let Fly serve the cert
  directly.
- **TTL:** Auto

Cross-reference: this is the same Cloudflare DNS account configured
for `docs.sahajiva.org` per `se-2fb`.

After the CNAME propagates (usually <2 minutes), re-run:

```bash
flyctl certs show mcp.sahajiva.org --config apps/docs-mcp/fly.toml
```

`Status: Ready` means TLS is live.

### 5. Set the FLY_API_TOKEN GitHub secret

**HUMAN ACTION:** Generate a deploy token scoped to this app:

```bash
flyctl tokens create deploy --config apps/docs-mcp/fly.toml
```

Copy the token. Then in the GitHub repo:

- Settings -> Secrets and variables -> Actions -> New repository secret
- Name: `FLY_API_TOKEN`
- Value: paste the token from above

The deploy workflow at `.github/workflows/deploy-docs-mcp.yml` reads
this secret and authenticates `flyctl deploy --remote-only`.

### 6. (Optional) Set the DOCS_MCP_WEBHOOK_SECRET in GitHub

**HUMAN ACTION:** The docs-site deploy workflow notifies the docs-mcp
server after a successful Cloudflare Pages deploy (see
`.github/workflows/deploy-docs-site.yml`). For that
notification to verify, set the same webhook secret on GitHub:

- Settings -> Secrets and variables -> Actions -> New repository secret
- Name: `DOCS_MCP_WEBHOOK_SECRET`
- Value: the same value generated in step 3

If this is skipped the docs-site deploy still succeeds; only the
"notify docs-mcp to reindex" step is a no-op.

### 7. Configure the GitHub webhook on the repo

**HUMAN ACTION:** GitHub repo -> Settings -> Webhooks -> Add webhook:

- **Payload URL:** `https://mcp.sahajiva.org/webhook`
- **Content type:** `application/json`
- **Secret:** the same value generated in step 3
- **SSL verification:** Enable
- **Which events:** "Just the `push` event"
- **Active:** checked

GitHub immediately fires a `ping` event; the docs-mcp `WebhookHandler`
returns `200 ignored` for pings, so a successful ping in the GitHub
"Recent Deliveries" panel confirms the wiring.

### 8. First deploy

**HUMAN ACTION:** Either run the workflow by hand or deploy from the repo root:

```bash
flyctl deploy --remote-only --config apps/docs-mcp/fly.toml
```

`--remote-only` is required when running from CI (no Docker daemon on
GitHub runners). It also works fine locally and saves you from
building the image yourself.

---

## Verification

After the first deploy:

```bash
# Liveness
curl https://mcp.sahajiva.org/health
# Expected: {"status":"ok"}

# Webhook (from a logged-in shell that knows the secret)
curl -X POST https://mcp.sahajiva.org/webhook \
  -H "Content-Type: application/json" \
  -d '{}'
# Expected: a rejection (no signature header).

# MCP endpoint -- Claude Desktop / Cursor / Continue connect to:
#   https://mcp.sahajiva.org/mcp
# Manual smoke test via the `mcp` Python SDK lives in se-lv2.
```

---

## Operational notes

- **Cold start:** `min_machines_running = 1` in `fly.toml` keeps one
  machine warm. Without it, a cold MCP client connection eats the
  full ~5s boot time.
- **Logs:** `flyctl logs --config apps/docs-mcp/fly.toml` -- the
  uvicorn access log + the indexer's startup banner ride together.
- **Rollback:** `flyctl releases --config apps/docs-mcp/fly.toml`
  followed by `flyctl deploy --image registry.fly.io/safety-engineer-docs-mcp:<digest>`.
- **Secret rotation:** rerun step 3 with a fresh `openssl rand -hex 32`,
  paste the new value into both the GitHub webhook config (step 7) and
  the GitHub repo secret (step 6) within the same minute -- there is a
  brief window where webhooks signed with the old secret will 401.

---

## What automation owns vs what humans own

| Concern | Owner |
|---|---|
| One-time `flyctl auth login` | **HUMAN** (interactive browser flow) |
| App creation (`flyctl apps create`) | **HUMAN** (one-time, billing-coupled) |
| Webhook secret generation + Fly secret set | **HUMAN** (random source + secret handling) |
| TLS cert + Cloudflare CNAME | **HUMAN** (DNS dashboard) |
| `FLY_API_TOKEN` GitHub secret | **HUMAN** (repo settings) |
| GitHub webhook (Settings -> Webhooks) | **HUMAN** (repo settings) |
| Deploys | **HUMAN** starts `.github/workflows/deploy-docs-mcp.yml` |
| Content refresh on docs commit | **CI -> webhook -> server in-process** |
