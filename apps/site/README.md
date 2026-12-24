# @sahajiva/safety-toolkit-site

The landing site for `https://sahajiva.org`: plain HTML and CSS, system fonts,
no JavaScript, no cookies, no external requests. The documentation lives in
[`apps/docs-site`](../docs-site/).

## Layout

| Path | Purpose |
|---|---|
| `content/` | The pages and assets, copied as they are into `dist/` |
| `content/_headers` | Cloudflare Pages headers: `noindex` on the `pages.dev` addresses |
| `src/assets/` | SVG sources of `og.png` and `apple-touch-icon.png` |
| `src/site.config.mjs` | `SITE_URL`, `DOCS_URL` and `REPO_URL`, the only places those are set |
| `src/build.mjs` | Fills `{{SITE_URL}}`, `{{DOCS_URL}}` and `{{REPO_URL}}` and writes `dist/` |
| `tests/` | Checks for unfinished wording, unresolved placeholders, broken links and external requests |

## Develop

```bash
pnpm install
pnpm --filter @sahajiva/safety-toolkit-site build   # writes apps/site/dist
pnpm --filter @sahajiva/safety-toolkit-site test
```

Open `dist/index.html` in a browser, or serve `dist/` with any static server.

## The repository link

Links to the repository sit between `<!-- repo:start -->` and
`<!-- repo:end -->`. If `REPO_URL` in `src/site.config.mjs` is emptied, the
build removes those blocks, so no link to the repository appears.

## Images

`og.png` (1200x630) and `apple-touch-icon.png` (180x180) are rendered from
the SVGs in `src/assets/` with `sharp`, which the docs site already installs:

```bash
node -e "const s=require(require.resolve('sharp',{paths:[require.resolve('astro',{paths:['../docs-site']})]}));
s('src/assets/og-source.svg').png().toFile('content/og.png');
s('src/assets/apple-touch-icon-source.svg').resize(180,180).png().toFile('content/apple-touch-icon.png')"
```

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
