# SPDX-License-Identifier: Apache-2.0
"""Tests for the release script's ordering, publishing gate and artifact checks."""

from __future__ import annotations

import shutil
import subprocess
import zipfile
from email.parser import Parser
from pathlib import Path
from typing import Any

import pytest
import yaml

from scripts.release import (
    _metadata_problems,  # pyright: ignore[reportPrivateUsage]
    HELD_BACK,
    Package,
    REPO_ROOT,
    ReleaseError,
    check_dist,
    check_gate,
    layout_problems,
    load_packages,
    main,
    release_version,
    select,
)


def test_every_package_is_ordered_after_its_dependencies() -> None:
    packages = load_packages()
    everything = load_packages(include_held_back=True)
    directories = {p.parent.name for p in REPO_ROOT.glob("packages/*/pyproject.toml")}
    assert {p.directory.name for p in everything} == directories
    assert {p.name for p in everything} - {p.name for p in packages} == set(HELD_BACK)
    seen: set[str] = set()
    for package in packages:
        assert package.internal_dependencies <= seen, package.name
        seen.add(package.name)


def test_packages_share_one_version_and_have_changelogs() -> None:
    packages = load_packages()
    assert release_version(packages)
    assert [
        p.name for p in packages if not (p.directory / "CHANGELOG.md").is_file()
    ] == []


def test_gate_allows_dry_run_without_confirmation() -> None:
    check_gate("dry-run", "", "1.0")


@pytest.mark.parametrize(
    ("target", "confirm"),
    [("pypi", ""), ("pypi", "publish 1.0 to testpypi"), ("npm", "publish 1.0 to npm")],
)
def test_gate_refuses_unconfirmed_publishing(target: str, confirm: str) -> None:
    with pytest.raises(ReleaseError):
        check_gate(target, confirm, "1.0")


def test_gate_accepts_the_exact_phrase() -> None:
    check_gate("pypi", "publish 1.0 to pypi", "1.0")


def test_selection_keeps_dependency_order() -> None:
    packages = load_packages()
    chosen = select(
        packages, "sahajiva-safety-toolkit-judges-rule, sahajiva-safety-toolkit-core"
    )
    assert [p.name for p in chosen] == [
        "sahajiva-safety-toolkit-core",
        "sahajiva-safety-toolkit-judges-rule",
    ]
    with pytest.raises(ReleaseError):
        select(packages, "safety-toolkit-nope")


def test_check_reports_missing_and_stray_artifacts(tmp_path: Path) -> None:
    (tmp_path / "stray-1.0.tar.gz").write_bytes(b"")
    problems = check_dist(load_packages(), tmp_path)
    assert "unexpected artifact stray-1.0.tar.gz" in problems
    assert any(
        p.startswith("missing artifact sahajiva_safety_toolkit_core-") for p in problems
    )


def test_main_gate_writes_publish_order(tmp_path: Path) -> None:
    order = tmp_path / "order.txt"
    code = main(["gate", "--target", "dry-run", "--order-file", str(order)])
    assert code == 0
    assert order.read_text().splitlines()[0].startswith("sahajiva_safety_toolkit_core-")


def test_release_workflow_is_manual_and_gated() -> None:
    path = REPO_ROOT / ".github/workflows/release.yml"
    workflow: dict[Any, Any] = yaml.safe_load(path.read_text(encoding="utf-8"))
    # PyYAML reads the bare ``on`` key as the boolean True.
    triggers = workflow[True]
    assert list(triggers) == ["workflow_dispatch"]
    assert triggers["workflow_dispatch"]["inputs"]["target"]["default"] == "dry-run"
    publish = workflow["jobs"]["publish"]
    assert "inputs.target != 'dry-run'" in publish["if"]
    assert publish["environment"] == "${{ inputs.target }}"
    assert publish["permissions"] == {"id-token": "write"}
    assert "secrets." not in path.read_text(encoding="utf-8")


def _workflow() -> dict[Any, Any]:
    path = REPO_ROOT / ".github/workflows/release.yml"
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def test_publishing_waits_for_build_and_clean_install() -> None:
    publish = _workflow()["jobs"]["publish"]
    assert set(publish["needs"]) == {"build", "verify-install", "attest"}
    uses = [str(step.get("uses", "")) for step in publish["steps"]]
    action = next(u for u in uses if u.startswith("pypa/gh-action-pypi-publish@"))
    # Pinned to a full commit, so a moved tag cannot change what publishes.
    assert len(action.partition("@")[2].split()[0]) == 40
    publish_step = next(s for s in publish["steps"] if s.get("uses") == action)
    assert publish_step["with"]["attestations"] is True
    # The action uploads a whole folder, so it must get only the selected files.
    assert publish_step["with"]["packages-dir"] == "upload"
    runs = [str(step.get("run", "")) for step in publish["steps"]]
    select = next(i for i, run in enumerate(runs) if "publish-order.txt" in run)
    assert 'cp "dist/$file" "upload/$file"' in runs[select]
    assert select < publish["steps"].index(publish_step)
    assert not {"password", "user"} & set(publish_step["with"])
    steps = "\n".join(str(step.get("run", "")) for step in publish["steps"])
    assert "--token" not in steps


def test_only_the_publish_and_attest_jobs_can_mint_an_oidc_token() -> None:
    workflow = _workflow()
    assert workflow["permissions"] == {"contents": "read"}
    for name, job in workflow["jobs"].items():
        assert ("permissions" in job) == (name in {"publish", "attest"}), name


def test_the_attest_job_only_signs_files_built_earlier() -> None:
    attest = _workflow()["jobs"]["attest"]
    assert attest["permissions"] == {
        "contents": "read",
        "id-token": "write",
        "attestations": "write",
    }
    assert set(attest["needs"]) == {"build", "verify-install"}
    assert "inputs.target != 'dry-run'" in attest["if"]
    # No checkout and no shell: it runs no repository code.
    assert all("run" not in step for step in attest["steps"])
    assert not any(
        str(step.get("uses", "")).startswith("actions/checkout")
        for step in attest["steps"]
    )
    action = next(
        s for s in attest["steps"] if "attest-build-provenance" in str(s.get("uses"))
    )
    assert len(action["uses"].partition("@")[2].split()[0]) == 40
    assert "attest" in _workflow()["jobs"]["publish"]["needs"]


def test_a_software_bill_of_materials_is_kept_with_the_run() -> None:
    steps = _workflow()["jobs"]["build"]["steps"]
    assert any("--format cyclonedx1.5" in str(s.get("run", "")) for s in steps)
    assert any(s.get("with", {}).get("name") == "sbom" for s in steps)


def test_metadata_problems_are_reported() -> None:
    bare = Parser().parsestr(
        "Name: x\nProject-URL: Homepage, https://example.com\n\nbody"
    )
    problems = _metadata_problems(bare)
    assert "Project-URL Issues is missing" in problems
    assert any("points outside" in p for p in problems)
    assert "keywords are missing" in problems


def _urls_problems(*entries: str) -> list[str]:
    lines = "".join(f"Project-URL: {e}\n" for e in entries)
    return _metadata_problems(Parser().parsestr(f"Name: x\n{lines}\nbody"))


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/sahajiva/safety-toolkit-other",
        "https://github.com/sahajiva/safety-toolkitX",
    ],
)
def test_lookalike_repository_urls_are_rejected(url: str) -> None:
    problems = _urls_problems(f"Homepage, {url}")
    assert any("points outside" in p and url in p for p in problems)


def test_the_public_repository_and_its_subpaths_are_accepted() -> None:
    base = "https://github.com/sahajiva/safety-toolkit"
    problems = _urls_problems(f"Homepage, {base}", f"Issues, {base}/issues")
    assert not any("points outside" in p for p in problems)


def test_a_malformed_project_url_is_a_problem_not_a_crash() -> None:
    problems = _urls_problems("https://github.com/sahajiva/safety-toolkit")
    assert any("malformed" in p for p in problems)


def test_exporters_phoenix_is_held_back_from_the_first_release() -> None:
    # Its required dependency, arize-phoenix-client, carries an Elastic-2.0 IP notice.
    assert "sahajiva-safety-toolkit-exporters-phoenix" in HELD_BACK
    assert "sahajiva-safety-toolkit-exporters-phoenix" not in {
        p.name for p in load_packages()
    }
    assert "sahajiva-safety-toolkit-exporters-phoenix" in {
        p.name for p in load_packages(include_held_back=True)
    }


def test_a_released_package_cannot_depend_on_a_held_back_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setitem(HELD_BACK, "sahajiva-safety-toolkit-core", "test")
    with pytest.raises(ReleaseError, match="held back"):
        load_packages()


def test_the_meta_package_is_released_last_with_every_extra_resolvable() -> None:
    packages = load_packages()
    assert packages[-1].name == "sahajiva-safety-toolkit"
    meta = packages[-1]
    assert meta.module == "sahajiva.safety_toolkit.meta"
    assert meta.scripts == ()
    # Extras name only released packages: the phoenix exporter stays out.
    assert not meta.internal_dependencies & set(HELD_BACK)
    assert {
        "sahajiva-safety-toolkit-judges-llm",
        "sahajiva-safety-toolkit-exporters-otel",
    } <= (meta.internal_dependencies)


def test_releasing_documents_the_meta_package_in_the_batch_order() -> None:
    text = (REPO_ROOT / "docs/RELEASING.md").read_text(encoding="utf-8")
    assert "\n7. `sahajiva-safety-toolkit`\n" in text


@pytest.mark.integration
@pytest.mark.skipif(shutil.which("uv") is None, reason="needs uv to build wheels")
@pytest.mark.parametrize(
    "package", load_packages(include_held_back=True), ids=lambda p: p.directory.name
)
def test_built_wheel_holds_only_the_package_s_own_directory(
    package: Package, tmp_path: Path
) -> None:
    subprocess.run(
        ["uv", "build", "--wheel", "-o", str(tmp_path), str(package.directory)],
        check=True,
        capture_output=True,
    )
    with zipfile.ZipFile(tmp_path / package.artifacts[0]) as wheel:
        names = wheel.namelist()
    assert "sahajiva/__init__.py" not in names
    assert "sahajiva/safety_toolkit/__init__.py" not in names
    outside = [n for n in names if not n.startswith("sahajiva/safety_toolkit/")]
    assert all(n.split("/")[0].endswith(".dist-info") for n in outside), outside
    assert layout_problems(package, names) == []


@pytest.mark.parametrize(
    "stray",
    [
        "sahajiva/__init__.py",
        "sahajiva/safety_toolkit/__init__.py",
        "sahajiva/safety_toolkit/judges/rule/base.py",
        "core/__init__.py",
        "tests/test_x.py",
    ],
)
def test_layout_check_refuses_a_file_the_package_does_not_own(stray: str) -> None:
    core = load_packages()[0]
    assert core.module == "sahajiva.safety_toolkit.core"
    assert layout_problems(core, ["sahajiva/safety_toolkit/core/a.py", stray]) == [
        f"{stray} is outside sahajiva/safety_toolkit/core/"
    ]


def test_no_source_tree_has_a_file_in_the_shared_namespaces() -> None:
    for level in ("sahajiva", "sahajiva/safety_toolkit"):
        found = REPO_ROOT.glob(f"packages/*/src/{level}/*")
        assert [p for p in found if p.is_file()] == []
