# Contributing

Thanks for helping. Please read the [Code of Conduct](CODE_OF_CONDUCT.md)
first. Security problems go through [SECURITY.md](SECURITY.md), not public
issues.

## Before you start

Open an issue for anything larger than a small fix, so the approach can be
agreed first. The trace schema, bundled taxonomy IDs, severity definitions and
configuration schemas are compatibility contracts: see the invariants in
[CLAUDE.md](CLAUDE.md#invariants-never-violate). New behaviour usually belongs
in a plugin rather than in `core`.

Code APIs are alpha until 1.0: a breaking change is allowed if the package
changelog says so. The data contracts above are not alpha.

## Setup

You need Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), and for the
docs site Node 26 or newer and pnpm.

```bash
uv sync --frozen --all-packages --all-extras
pnpm install --frozen-lockfile
```

Optionally run `lefthook install` for the pre-commit hooks, if you have
[lefthook](https://lefthook.dev/) installed.

## Checks

Run the ones that apply to your change before opening a pull request.

```bash
uv run --no-sync ruff check
uv run --no-sync ruff format --check
uv run --no-sync pyright                  # also run inside each package you changed
uv run --no-sync pytest -q -m "not e2e"

pnpm -r exec biome check src
pnpm -r exec tsc --noEmit
pnpm -r build
pnpm -r test
```

Coding conventions are in
[conventions](docs/superpowers/specs/2026-05-14-conventions.md) and
[design principles](docs/superpowers/specs/2026-05-14-design-principles.md).

## Commits

- Use [Conventional Commits](https://www.conventionalcommits.org/), for example
  `fix(core): reject empty turn ids`.
- Sign off every commit with `git commit -s`. The sign-off certifies the
  [Developer Certificate of Origin](https://developercertificate.org/). There is
  no CLA.

## Pull requests

Branch from `main` as `<type>/<short-description>`. Keep one change per pull
request, add tests for new behaviour, and say how you tested it.

## Scenarios

Scenario contributions must be synthetic: no real people, records, accounts or
credentials. They are licensed under CC-BY-4.0; code is licensed under
Apache 2.0. See [the seed corpus notes](data/seed-scenarios/README.md).
