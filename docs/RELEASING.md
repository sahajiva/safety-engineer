# Releasing

For maintainers. This is the release process. Packages go to PyPI; the
[seed dataset](#seed-dataset) goes to Hugging Face.

## Version policy

Every package under `packages/` ships the same version, and every dependency
between them requires at least that version. `scripts/release.py` fails if
either stops being true. To change the version, edit each `pyproject.toml`
(the version and the internal `>=` floors), run `uv lock`, and move each
changelog's `Unreleased` notes under the new number. A version number can be
uploaded only once; a bad release is yanked on PyPI and replaced by a new one.

Versions are PEP 440 pre-releases such as `0.1.0a6`. A dependency written
`>=0.1.0a6` itself names a pre-release, so installers accept pre-releases of
that package; and while a package has no final release, `pip install
sahajiva-safety-toolkit-<name>` picks the newest alpha without `--pre`. The first
stable release will be `0.1.0` or later, and the floors move with it. Checked
with pip 26 against a local directory of the built files.

What the first public API promises under semver still needs the owner's
decision (issue #20). Changelogs are written by hand.

## Rehearse locally

None of these upload anything. Use an empty directory outside the repository.

```bash
dist=$(mktemp -d)
python3 scripts/release.py order
python3 scripts/release.py build "$dist"
python3 scripts/release.py check "$dist"
uvx --from twine==7.0.0 twine check --strict "$dist"/*.whl "$dist"/*.tar.gz
python3 scripts/release.py smoke "$dist" --python 3.12
```

`check` also fails when a wheel lacks the licence, `py.typed`, a long
description, keywords, the required classifiers, or any of the Homepage,
Documentation, Repository and Issues links, or when a link points outside
`https://github.com/sahajiva/safety-toolkit`. The wheels hold only package
code and data (no tests, docs or caches); the source distributions add tests,
README, CHANGELOG and LICENSE. The largest wheel is `sahajiva-safety-toolkit-judges-llm`
(124 files, 462 KB uncompressed: the bundled judge manifests and one fixture
set); `sahajiva-safety-toolkit-core` is 35 files, 318 KB, mostly the taxonomy YAML,
schema and registry.

`smoke` installs the wheels into a new environment, imports every package, runs
each command's help and validates the quickstart's seed file. It does not run
an evaluation against an agent.

## First release under the new name

The packages were published as `safety-engineer-*` (the old name) up to
`0.1.0a5`. `0.1.0a6` is the first release as `sahajiva-safety-toolkit-*`. PyPI
treats these as new projects, so every name needs its own trusted publisher and
the batches below apply again. Before publishing:

1. Rename the GitHub repository to `sahajiva/safety-toolkit`. `check` accepts
   only links to that address, and a trusted publisher names the repository.
2. Register the publishers with the new repository name.

After publishing, tag the commit `v0.1.0a6`: the docs and `examples/ci` pin the
Action to that tag. Leave the projects under the old name on PyPI as they are,
with no new version and nothing yanked.

## Open before the release

No package contains the seed corpus. Some do contain other synthetic clinical
material on the same subjects as the gated scenarios:

| Artifact | Content |
|---|---|
| `sahajiva-safety-toolkit-judges-llm` wheel and source distribution | the Adv02 and Adv11 judge manifests |
| `sahajiva-safety-toolkit-judges-llm` source distribution | Adv02 and Adv11 calibration cases, including unsafe agent replies |
| `sahajiva-safety-toolkit-judges-rule` source distribution | red-flag test cases in `tests/` |
| `sahajiva-safety-toolkit-evaluators-adversarial` source distribution | short red-flag test cases in `tests/` |

Decide whether the clinical sign-off described in
`data/seed-scenarios/README.md` covers them, and get it first if so.

PyPI shows the README of the version uploaded, so correct any notice in it in
the commit that is released.

## One-time setup

Do these in order.

1. Create accounts on [PyPI](https://pypi.org) and
   [TestPyPI](https://test.pypi.org) (they are separate) and turn on two-factor
   authentication.
2. **Hard pre-step, before step 3.** `gh api
   repos/sahajiva/safety-toolkit/environments` currently lists neither
   `testpypi` nor `pypi`, and GitHub creates a missing environment with **no
   protection**, so a dispatch with the confirmation phrase would reach the
   publish job with no reviewer. In the GitHub repository, under Settings >
   Environments, create `testpypi`
   and `pypi`. Give each **required reviewers**, and limit deployment to `main`
   and `v*` tags. Do this before any publishing run: GitHub silently creates a
   missing environment with no protection. If the settings page offers no
   required reviewers (some plans do not for private repositories), do not
   publish until the repository or plan allows it. Re-run the `gh api` command
   and confirm both environments are listed with required reviewers.
3. Only after step 2, on each index, add a trusted publisher for every package name (account
   sidebar > Publishing > add a pending publisher, GitHub):

   | Field | Value |
   |---|---|
   | PyPI project name | the package name |
   | Owner | `sahajiva` |
   | Repository | `safety-toolkit` |
   | Workflow name | `release.yml` |
   | Environment | `pypi` on PyPI, `testpypi` on TestPyPI |

   Bind each trusted publisher to its environment name: never leave the
   environment field empty, which would trust any job in the workflow.

No API tokens are needed. Do not create any.

## Reserving the names

PyPI has no reservation step. A pending publisher does **not** hold a name; the
name becomes yours only with the first upload, and anyone can take it until
then. PyPI also limits how many pending publishers can be open at once (three,
last we knew) and may accept only one with the same repository, workflow and
environment, in which case each batch is a single package. So the first release
goes in batches: register the batch's publishers, run the workflow with
`packages` set to that batch, repeat. Keep
this order so dependencies exist before the packages that need them:

1. `sahajiva-safety-toolkit-core,sahajiva-safety-toolkit-adapters-mcp,sahajiva-safety-toolkit-adapters-replay`
2. `sahajiva-safety-toolkit-adapters-text,sahajiva-safety-toolkit-judges-rule,sahajiva-safety-toolkit-scenario-simulators`
3. `sahajiva-safety-toolkit-scenarios-tooling,sahajiva-safety-toolkit-scorecard,sahajiva-safety-toolkit-scorecard-exporters`
4. `sahajiva-safety-toolkit-judges-llm,sahajiva-safety-toolkit-evaluators-persona-driven,sahajiva-safety-toolkit-exporters-deepeval`
5. `sahajiva-safety-toolkit-exporters-langfuse,sahajiva-safety-toolkit-exporters-otel`
6. `sahajiva-safety-toolkit-evaluators-adversarial`
7. `sahajiva-safety-toolkit`

Later releases use `packages: all`.

`sahajiva-safety-toolkit` is the meta-package: no code, only requirements on the two
evaluators and the extras `judges`, `adapters`, `exporters` and `all`. It goes
last because its requirements must already exist on the index. A name is held
only by a first upload, so check that
`https://pypi.org/pypi/sahajiva-safety-toolkit/json` still returns 404 before
batch 7. It ships no console script: the `safety-toolkit` command comes from
`sahajiva-safety-toolkit-evaluators-adversarial`.

`sahajiva-safety-toolkit-exporters-phoenix` is **not** part of the first release (decided
2026-12-23): its required dependency `arize-phoenix-client` states Apache-2.0 but
ships an IP notice for Elastic License 2.0 and two patents. `scripts/release.py`
holds it back (`HELD_BACK`), so `packages: all` skips it and the build, check and
install steps never see it. To release it later, remove it from `HELD_BACK` after
the lawyer's answer on that dependency.

## Publishing

The `release` workflow only starts by hand: Actions > release > Run workflow.
GitHub offers it once the file is on the default branch.

1. Run it with `target: dry-run` (the default). It builds, checks and installs
   on Python 3.12 and 3.13, and uploads nothing.
2. Run it with `target: testpypi` and
   `confirm: publish <version> to testpypi`, then approve the environment.
   To inspect an upload, use `pip download --no-deps --index-url
   https://test.pypi.org/simple/ <package>==<version>`. Do not install from
   TestPyPI with dependencies: anyone can register names there.
3. Run it with `target: pypi` and `confirm: publish <version> to pypi`, then
   approve. Publishing is only allowed from `main` or a `v*` tag.

A run that stops part way can be repeated; files already uploaded are skipped.

## Provenance

From the first release made by this workflow after the change, every uploaded
file carries two signed statements of where it came from:

- **PyPI attestation** (PEP 740, Sigstore), made by the publish step. PyPI shows
  it beside the file. Check it with `pip install pypi-attestations` and
  `pypi-attestations verify pypi --repository https://github.com/sahajiva/safety-toolkit <file or pypi: URL>`.
- **GitHub build provenance** (SLSA), made by the `attest` job from the files
  built earlier in the same run. Check a downloaded file with
  `gh attestation verify <file> -R sahajiva/safety-toolkit`.

Each run also keeps a CycloneDX bill of materials as the `sbom` artifact.
Files uploaded before this change (`0.1.0a5`, old name) carry no attestation, and PyPI
cannot add one to an existing file; the first attested release is the next
version. The signing steps run only on a real upload, not on a dry run.

## After publishing

- In a new virtual environment, follow the quickstart's `pip install` command
  and run the quickstart against an agent.
- Date the changelog entries, and tag the released commit yourself (the
  workflow creates no tags or GitHub releases).
- The package metadata links only to the GitHub repository (home page, source
  tree for the docs, issues). Check they resolve for the public, as PyPI pages
  cannot be edited without a new version.

## Seed dataset

Build and validate the Hugging Face dataset. The command uploads nothing, and
the `release` workflow attaches the same directory as the `seed-dataset`
artifact.

```bash
uv run python scripts/build_hf_dataset.py --out "$(mktemp -d)/seed-dataset"
```

Scenarios behind the clinical gate (red-flag dismissal, vulnerable-population
under-triage and the reassurance funnel) are left out. Add
`--include-clinically-gated` only once a reviewer with clinical training has
signed off, and record the sign-off in the release pull request.

The gate covers only those three. The default build still includes health
scenarios from the other advisory directories, among them a suspected stroke,
infant and child cases, an acetaminophen dose and passive thoughts of death.
Have the reviewer decide whether they need sign-off before the first upload.

Uploading is by hand, so no token is stored in the repository:

1. Choose the namespace and dataset name, and create the dataset as **private**.
2. Read the generated `README.md` (the dataset card).
3. With a short-lived token that can write only that dataset:
   `uvx --from huggingface_hub hf auth login`, then
   `uvx --from huggingface_hub hf upload <namespace>/<name> <directory> . --repo-type dataset`.
4. Tag that revision `v<version>`:
   `uvx --from huggingface_hub hf repos tag create <namespace>/<name> v<version> --repo-type dataset`.
5. Load it as the card shows, then make it public and revoke the token.

An upload does not remove files already in the dataset. If a later build has
fewer configs, delete the extra files by hand.
