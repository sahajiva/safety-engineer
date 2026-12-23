---
title: Licences
description: What licence covers the code, the data and the optional dependencies, including the extras that pull non-permissive packages.
sidebar:
  order: 90
---

The code is licensed under [Apache 2.0](https://github.com/sahajiva/safety-engineer/blob/main/LICENSE) (see [NOTICE](https://github.com/sahajiva/safety-engineer/blob/main/NOTICE)).
The seed scenario corpus is licensed under CC-BY-4.0.
[LICENSE-DATA](https://github.com/sahajiva/safety-engineer/blob/main/LICENSE-DATA) says which licence covers each kind of
non-code content and lists what is still undecided.

## Optional dependencies and their licences

A default install (`safety-engineer` or `safety-engineer-<package>`, with no extras)
pulls no GPL, LGPL or AGPL dependency. One required dependency has a
licence notice you should read: `safety-engineer-exporters-phoenix` requires
`arize-phoenix-client` (first row). The rest of the table is reached only through an extra or a
transitive dependency of one. We do not redistribute any of these packages;
pip downloads them from PyPI under their own terms. Check them against your own
policy before you install.

| Dependency | Licence as published | Pulled in by | Default install? |
|---|---|---|---|
| `arize-phoenix-client` | Metadata and `LICENSE` say Apache-2.0, but its `IP_NOTICE` says "licensed under the terms of the Elastic License 2.0" and names US patents 11,315,043 and 11,615,345 | `safety-engineer-exporters-phoenix` (required) | Yes, for that one package only |
| `arize-phoenix`, `arize-phoenix-evals` | Elastic License 2.0 (source-available, not open source) with the same patent notice | `safety-engineer-adapters-replay[phoenix]` | No |
| `arize-phoenix-otel` | Apache-2.0 metadata, carries the same `IP_NOTICE` | `safety-engineer-adapters-replay[phoenix]` | No |
| `ldap3` | LGPL-3.0 | `safety-engineer-adapters-replay[phoenix]`, through `arize-phoenix` | No |
| `pyrit` | MIT | `safety-engineer-evaluators-adversarial[pyrit]` | No |
| `av` (PyAV) | Declares BSD, but its binary wheels bundle FFmpeg, which can include GPL-licensed codecs (`libx264`, `libx265`) | `safety-engineer-evaluators-adversarial[pyrit]`, through `pyrit` | No |
| `certifi`, `tqdm` | MPL-2.0 (`tqdm` is MPL-2.0 AND MIT) | Several packages, through `httpx`, `deepeval` and others | Yes (weak copyleft; fine unmodified) |
| `pytest-rerunfailures`, `pytest-repeat` | MPL-2.0 | `safety-engineer-exporters-deepeval`, through `deepeval` | Yes (same) |
| `orjson` | MPL-2.0 AND (Apache-2.0 OR MIT) | Extras of `adapters-replay`, `adapters-text` and `evaluators-adversarial` | No |

The documentation site build also uses LGPL-3.0 native image libraries
(`@img/sharp-libvips-*`) and `caniuse-lite` (CC-BY-4.0). They are build-time
tools and are not part of any Python package.

The lock files record one resolution. The manifests set only lower bounds, so a
later install can receive other versions with other licences. This table
reflects `uv.lock` as of the release-clearance review and is not legal advice.
A test (`scripts/test_licensing.py` in the repository) fails if a package lacks its licence
declaration or a default install gains a copyleft dependency that is not listed
here.
