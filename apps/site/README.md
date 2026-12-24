# @safety-engineer/site

The landing site for `https://sahajiva.org`: plain HTML and CSS, system fonts,
no JavaScript, no cookies, no external requests. The documentation lives in
[`apps/docs-site`](../docs-site/).

## Layout

| Path | Purpose |
|---|---|
| `content/` | The pages and assets, copied as they are into `dist/` |
| `src/site.config.mjs` | `SITE_URL`, `DOCS_URL` and `REPO_URL`, the only places those are set |
| `src/build.mjs` | Fills `{{SITE_URL}}`, `{{DOCS_URL}}` and `{{REPO_URL}}` and writes `dist/` |
| `tests/` | Checks for unfinished wording, unresolved placeholders, broken links and external requests |

## Develop

```bash
pnpm install
pnpm --filter @safety-engineer/site build   # writes apps/site/dist
pnpm --filter @safety-engineer/site test
```

Open `dist/index.html` in a browser, or serve `dist/` with any static server.

## The repository link

`REPO_URL` is empty because the source repository is not public yet. While it
is empty the build removes every block between `<!-- repo:start -->` and
`<!-- repo:end -->`, so no link to the repository appears. Set it in
`src/site.config.mjs` when the repository is public, then rebuild.

## Deploy

Hosting is Cloudflare Pages, direct upload, project name `sahajiva-site`
(it must match `name` in [`wrangler.toml`](wrangler.toml) and `--project-name`
in [`deploy-site.yml`](../../.github/workflows/deploy-site.yml)).

1. The `deploy-site` workflow creates the Pages project `sahajiva-site` when it does not exist. To create it by hand: `npx wrangler pages project create sahajiva-site --production-branch=main`.
2. Set the repository secrets `CLOUDFLARE_API_TOKEN` and
   `CLOUDFLARE_ACCOUNT_ID`, the same two the docs workflow uses. Without them
   the `deploy-site` workflow builds the site, uploads it as the `site-dist`
   artifact and skips the deploy job with a notice.
3. Start `deploy-site` by hand from the Actions tab. It runs only when started
   by hand.
4. In the Pages project add the custom domain `sahajiva.org`. An apex domain
   needs Cloudflare DNS.

To deploy by hand from this directory after a build:
`npx wrangler pages deploy`.

After the first deploy, check that `https://sahajiva.org/` and
`https://sahajiva.org/privacy/` load, that an unknown path shows the 404 page,
and that `https://sahajiva.org/robots.txt` and `/sitemap.xml` return the files.
