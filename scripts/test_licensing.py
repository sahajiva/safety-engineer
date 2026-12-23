# SPDX-License-Identifier: Apache-2.0
"""Licence declarations and the licences a default install pulls in.

Offline: reads the manifests, ``uv.lock`` and the metadata of the installed
distributions. A dependency absent from the environment is judged by name only.
"""

from __future__ import annotations

import importlib.metadata as md
import re
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_MANIFESTS = sorted(ROOT.glob("packages/*/pyproject.toml"))
DOCS_MCP_MANIFEST = ROOT / "apps/docs-mcp/pyproject.toml"
MANIFESTS = [*PACKAGE_MANIFESTS, DOCS_MCP_MANIFEST]
HOLDER = "Sahajiva Research Labs"
COPYLEFT = re.compile(
    r"\bA?L?GPL|GNU (?:Lesser |Affero )?General Public|Elastic|SSPL|Server Side Public|"
    r"EUPL|BUSL|Business Source|Commons Clause",
    re.IGNORECASE,
)
# Named non-permissive packages that must stay out of a default install.
NON_DEFAULT = {
    "arize-phoenix",
    "arize-phoenix-evals",
    "arize-phoenix-otel",
    "ldap3",
    "av",
    "pyrit",
}
# Required today although its IP_NOTICE contradicts its metadata. It is listed
# in the README table; remove it here only when the package stops requiring it.
DEFAULT_EXCEPTIONS = {"arize-phoenix-client"}
# Weak copyleft (MPL) that installs do pull; documented, not blocked.
MPL_DOCUMENTED = {"certifi", "tqdm", "pytest-rerunfailures", "pytest-repeat", "orjson"}


def _project(path: Path) -> dict[str, Any]:
    return tomllib.loads(path.read_text(encoding="utf-8"))["project"]


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _closure(lock: Path, roots: set[str]) -> set[str]:
    """Names reachable from ``roots`` through required (non-extra) dependencies."""
    packages = {
        p["name"]: [d["name"] for d in p.get("dependencies", [])]
        for p in tomllib.loads(lock.read_text(encoding="utf-8"))["package"]
    }
    seen: set[str] = set()
    todo = [r for r in roots if r in packages]
    while todo:
        name = todo.pop()
        if name not in seen:
            seen.add(name)
            todo.extend(packages.get(name, []))
    return seen


def _declared_license(name: str) -> str:
    meta = md.distribution(name).metadata
    expr = meta.get("License-Expression")
    if expr:
        return expr
    short = meta.get("License") or ""
    classifiers = " ".join(
        c for c in meta.get_all("Classifier", []) if c.startswith("License")
    )
    return f"{short[:200]} {classifiers}"


def test_example_scenario_records_declare_cc_by() -> None:
    declared: set[str] = set()
    for path in (ROOT / "examples").glob("*/scenarios.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            if match := re.search(r'"license": "([^"]+)"', line):
                declared.add(match.group(1))
    assert declared == {"CC-BY-4.0"}


@pytest.mark.parametrize("manifest", MANIFESTS, ids=lambda p: p.parent.name)
def test_package_declares_apache_licence(manifest: Path) -> None:
    project = _project(manifest)
    assert project.get("license") == "Apache-2.0"
    assert "LICENSE" in project.get("license-files", [])
    assert (manifest.parent / "LICENSE").read_bytes() == (ROOT / "LICENSE").read_bytes()
    assert [a["name"] for a in project["authors"]] == [HOLDER]
    for classifier in project.get("classifiers", []):
        if classifier.startswith("License ::"):
            assert classifier == "License :: OSI Approved :: Apache Software License"


def test_notice_and_data_licence_files_name_the_holder() -> None:
    notice = (ROOT / "NOTICE").read_text(encoding="utf-8")
    assert f"Copyright 2026 {HOLDER}" in notice
    data = (ROOT / "LICENSE-DATA").read_text(encoding="utf-8")
    assert "CC-BY-4.0" in data
    assert "ShareAlike" not in data
    assert "data/seed-scenarios" in data


def test_seed_scenario_records_declare_the_licence_stated_in_license_data() -> None:
    declared: set[str] = set()
    for path in (ROOT / "data/seed-scenarios").rglob("*.jsonl"):
        for line in path.read_text(encoding="utf-8").splitlines():
            match = re.search(r'"license": "([^"]+)"', line)
            if match:
                declared.add(match.group(1))
    assert declared == {"CC-BY-4.0"}


@pytest.mark.parametrize(
    ("lock", "manifests"),
    [
        (ROOT / "uv.lock", PACKAGE_MANIFESTS),
        (ROOT / "apps/docs-mcp/uv.lock", [DOCS_MCP_MANIFEST]),
    ],
    ids=["packages", "docs-mcp"],
)
def test_default_install_has_no_copyleft_dependency(
    lock: Path, manifests: list[Path]
) -> None:
    roots = {_project(m)["name"] for m in manifests}
    listed = {_norm(d) for d in _closure(lock, roots) - roots}

    assert listed & NON_DEFAULT == set()
    assert listed & {"arize-phoenix-client"} <= DEFAULT_EXCEPTIONS

    flagged: dict[str, str] = {}
    for name in sorted(listed):
        try:
            declared = _declared_license(name)
        except md.PackageNotFoundError:
            continue
        if COPYLEFT.search(declared):
            flagged[name] = declared
    assert flagged == {}


def test_every_non_permissive_package_is_in_the_readme_table() -> None:
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    section = readme.split("### Optional dependencies and their licences", 1)[1]
    for name in sorted(NON_DEFAULT | DEFAULT_EXCEPTIONS | MPL_DOCUMENTED):
        assert f"`{name}`" in section, (
            f"{name} is missing from the README licence table"
        )
    for manifest in MANIFESTS:
        for extra, requirements in (
            _project(manifest).get("optional-dependencies", {}).items()
        ):
            for req in requirements:
                if _norm(re.split(r"[<>=!~\[ ;]", req, maxsplit=1)[0]) in NON_DEFAULT:
                    assert f"[{extra}]" in section
