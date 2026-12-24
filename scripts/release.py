# SPDX-License-Identifier: Apache-2.0
"""Build, check and smoke-test the release set. Nothing here uploads anything.

Used by ``.github/workflows/release.yml`` and runnable locally; see
``docs/RELEASING.md``. Stdlib only, so it runs without a synced workspace::

    python scripts/release.py build /tmp/dist
    python scripts/release.py check /tmp/dist
    python scripts/release.py smoke /tmp/dist
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass
from email.message import Message
from email.parser import Parser
from graphlib import TopologicalSorter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
PREFIX = "sahajiva-safety-toolkit-"
# Packages in the repository that a release leaves out, with the reason.
HELD_BACK: dict[str, str] = {
    "sahajiva-safety-toolkit-exporters-phoenix": (
        "its required dependency arize-phoenix-client states Apache-2.0 but ships an "
        "IP notice for Elastic License 2.0 and two patents; decided 2026-12-23 to leave "
        "it out of the first release (see docs/RELEASING.md)"
    ),
}
PUBLISH_TARGETS = ("testpypi", "pypi")
SEED_FILE = "data/seed-scenarios/tool-calling/secret-exfiltration/01-basic.jsonl"

# Namespaces shared by every package. A file directly in one of them would hide
# the other packages, or be overwritten by them.
NAMESPACE = "sahajiva/safety_toolkit/"

PUBLIC_REPOSITORY = "https://github.com/sahajiva/safety-toolkit"
REQUIRED_URL_LABELS = ("Homepage", "Documentation", "Repository", "Issues")
REQUIRED_CLASSIFIERS = (
    "Development Status :: 3 - Alpha",
    "License :: OSI Approved :: Apache Software License",
    "Programming Language :: Python :: 3.12",
    "Typing :: Typed",
)

_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9._-]+)\s*(?:\[[^\]]*\])?\s*([^;]*)")

# Runs inside the clean environment, so it may use only what the wheels install.
_IMPORT_CHECK = """
import importlib, sys
for name in sys.argv[1:]:
    module = importlib.import_module(name)
    assert "site-packages" in module.__file__, f"{name} imported from {module.__file__}"
    for symbol in getattr(module, "__all__", ()):
        try:
            getattr(module, symbol)
        except ImportError as error:
            # Lazy exports that need an extra say so; anything else is a bug.
            if "extra" not in str(error):
                raise
            print(f"skipped {name}.{symbol}: needs an extra")
    print("imported", name)
"""

_NAMESPACE_CHECK = """
import importlib.util
import sahajiva, sahajiva.safety_toolkit
for namespace in (sahajiva, sahajiva.safety_toolkit):
    assert getattr(namespace, "__file__", None) is None, f"{namespace} has a file"
assert importlib.util.find_spec("safety_engineer") is None  # the old name
print("sahajiva and sahajiva.safety_toolkit are implicit namespaces")
"""


class ReleaseError(Exception):
    """A release precondition does not hold."""


@dataclass(frozen=True)
class Package:
    """The facts about one workspace package that a release depends on."""

    name: str
    directory: Path
    version: str
    module: str
    requirements: tuple[tuple[str, str], ...]
    scripts: tuple[str, ...]

    @property
    def internal_dependencies(self) -> set[str]:
        return {name for name, _ in self.requirements if name.startswith(PREFIX)}

    @property
    def artifacts(self) -> tuple[str, str]:
        stem = f"{self.name.replace('-', '_')}-{self.version}"
        return f"{stem}-py3-none-any.whl", f"{stem}.tar.gz"


def _load_package(pyproject: Path) -> Package:
    config: dict[str, Any] = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    project = config["project"]
    declared: list[str] = list(project.get("dependencies", []))
    # The ``dev`` extra is contributor tooling and does not order the release.
    for extra, requirements in project.get("optional-dependencies", {}).items():
        if extra != "dev":
            declared.extend(requirements)
    parsed: list[tuple[str, str]] = []
    for requirement in declared:
        match = _REQUIREMENT.match(requirement)
        if match is None:
            raise ReleaseError(f"{pyproject}: unreadable requirement {requirement!r}")
        parsed.append((match.group(1), match.group(2).strip()))
    source = config["tool"]["hatch"]["build"]["targets"]["wheel"]["packages"][0]
    return Package(
        name=project["name"],
        directory=pyproject.parent,
        version=project["version"],
        module=source.removeprefix("src/").replace("/", "."),
        requirements=tuple(parsed),
        scripts=tuple(project.get("scripts", {})),
    )


def load_packages(
    root: Path = REPO_ROOT, *, include_held_back: bool = False
) -> list[Package]:
    """Every package under ``packages/``, dependencies before dependents.

    Packages in ``HELD_BACK`` are left out unless ``include_held_back`` is set.
    """
    found = [_load_package(p) for p in sorted(root.glob("packages/*/pyproject.toml"))]
    by_name = {package.name: package for package in found}
    graph: dict[str, set[str]] = {}
    for package in found:
        unknown = package.internal_dependencies - by_name.keys()
        if unknown:
            raise ReleaseError(
                f"{package.name} depends on unknown packages {sorted(unknown)}"
            )
        graph[package.name] = package.internal_dependencies
    ordered = [by_name[name] for name in TopologicalSorter(graph).static_order()]
    if include_held_back:
        return ordered
    released = [package for package in ordered if package.name not in HELD_BACK]
    for package in released:
        blocked = sorted(package.internal_dependencies & HELD_BACK.keys())
        if blocked:
            raise ReleaseError(
                f"{package.name} depends on held back packages {blocked}"
            )
    return released


def release_version(packages: list[Package]) -> str:
    """The one version every package ships, with matching internal floors."""
    versions = {package.version for package in packages}
    if len(versions) != 1:
        raise ReleaseError(f"packages disagree on version: {sorted(versions)}")
    version = versions.pop()
    for package in packages:
        for name, specifier in package.requirements:
            if name.startswith(PREFIX) and specifier != f">={version}":
                raise ReleaseError(
                    f"{package.name} requires {name}{specifier}, expected >={version}"
                )
    return version


def select(packages: list[Package], selection: str) -> list[Package]:
    """``all``, or a comma-separated list of names, kept in dependency order."""
    if selection.strip() == "all":
        return packages
    wanted = {name.strip() for name in selection.split(",") if name.strip()}
    unknown = wanted - {package.name for package in packages}
    if unknown or not wanted:
        raise ReleaseError(f"unknown or empty package selection: {selection!r}")
    return [package for package in packages if package.name in wanted]


def check_gate(target: str, confirmation: str, version: str) -> None:
    """Refuse a publishing run unless the operator typed what it will do."""
    if target == "dry-run":
        return
    if target not in PUBLISH_TARGETS:
        raise ReleaseError(f"unknown target {target!r}")
    expected = f"publish {version} to {target}"
    if confirmation != expected:
        raise ReleaseError(f"to publish, the confirm input must be exactly: {expected}")


def _metadata_problems(metadata: Message) -> list[str]:
    problems: list[str] = []
    urls: dict[str, str] = {}
    for entry in metadata.get_all("Project-URL") or []:
        label, separator, url = str(entry).partition(", ")
        if separator:
            urls[label] = url
        else:
            problems.append(
                f"Project-URL is malformed (expected 'Label, URL'): {entry}"
            )
    problems += [
        f"Project-URL {label} is missing"
        for label in REQUIRED_URL_LABELS
        if label not in urls
    ]
    problems += [
        f"Project-URL {label} points outside {PUBLIC_REPOSITORY}: {url}"
        for label, url in urls.items()
        if url != PUBLIC_REPOSITORY and not url.startswith(PUBLIC_REPOSITORY + "/")
    ]
    classifiers = metadata.get_all("Classifier") or []
    problems += [
        f"classifier {required!r} is missing"
        for required in REQUIRED_CLASSIFIERS
        if required not in classifiers
    ]
    if not metadata["Keywords"]:
        problems.append("keywords are missing")
    return problems


def _wheel_problems(package: Package, wheel: Path) -> list[str]:
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
        info = f"{package.name.replace('-', '_')}-{package.version}.dist-info"
        metadata = Parser().parsestr(archive.read(f"{info}/METADATA").decode("utf-8"))
    problems: list[str] = []
    expected = {
        "Name": package.name,
        "Version": package.version,
        "License-Expression": "Apache-2.0",
    }
    for field, value in expected.items():
        if metadata[field] != value:
            problems.append(f"{field} is {metadata[field]!r}, expected {value!r}")
    for field in ("Summary", "Requires-Python", "Description-Content-Type"):
        if not metadata[field]:
            problems.append(f"{field} is missing")
    if not str(metadata.get_payload()).strip():
        problems.append("long description is empty")
    problems += _metadata_problems(metadata)
    problems += layout_problems(package, names)
    if f"{info}/licenses/LICENSE" not in names:
        problems.append("wheel has no LICENSE")
    marker = f"{package.module.replace('.', '/')}/py.typed"
    if marker not in names:
        problems.append(f"wheel has no {marker}")
    return [f"{wheel.name}: {problem}" for problem in problems]


def layout_problems(package: Package, names: list[str]) -> list[str]:
    """Files in a wheel outside the one directory the package owns."""
    owned = package.module.replace(".", "/") + "/"
    info = f"{package.name.replace('-', '_')}-{package.version}.dist-info/"
    if not owned.startswith(NAMESPACE) or owned == NAMESPACE:
        return [f"{package.module} is not a package of its own under {NAMESPACE}"]
    return [
        f"{name} is outside {owned}"
        for name in names
        if not name.startswith((owned, info))
    ]


def _content_problems(artifact: Path, names: list[str]) -> list[str]:
    # The seed corpus has its own licence and a clinical sign-off gate, so it
    # must never ride along inside a package.
    if any("seed-scenarios/" in name for name in names):
        return [f"{artifact.name}: contains the seed corpus"]
    return []


def check_dist(packages: list[Package], dist: Path) -> list[str]:
    """Return every problem with the built artifacts; empty means releasable."""
    problems: list[str] = []
    expected = {artifact for package in packages for artifact in package.artifacts}
    present = {path.name for path in (*dist.glob("*.whl"), *dist.glob("*.tar.gz"))}
    problems += [f"missing artifact {name}" for name in sorted(expected - present)]
    problems += [f"unexpected artifact {name}" for name in sorted(present - expected)]
    for package in packages:
        if not (package.directory / "CHANGELOG.md").is_file():
            problems.append(f"{package.name}: no CHANGELOG.md")
        wheel, sdist = (dist / name for name in package.artifacts)
        if wheel.is_file():
            problems += _wheel_problems(package, wheel)
            with zipfile.ZipFile(wheel) as archive:
                problems += _content_problems(wheel, archive.namelist())
        if sdist.is_file():
            with tarfile.open(sdist) as archive:
                names = archive.getnames()
            problems += _content_problems(sdist, names)
            if not any(name.endswith("/CHANGELOG.md") for name in names):
                problems.append(f"{sdist.name}: sdist has no CHANGELOG.md")
    return problems


def _run(command: list[str], cwd: Path | None = None) -> None:
    print("+", " ".join(command[:6]), "..." if len(command) > 6 else "", flush=True)
    # deepeval is a hard dependency of one exporter and phones home by default.
    env = {**os.environ, "DEEPEVAL_TELEMETRY_OPT_OUT": "YES"}
    subprocess.run(command, check=True, cwd=cwd, env=env)


def build(packages: list[Package], dist: Path) -> None:
    for package in packages:
        _run(
            ["uv", "build", "--package", package.name, "--out-dir", str(dist)],
            cwd=REPO_ROOT,
        )


def smoke(packages: list[Package], dist: Path, python: str) -> None:
    """Install the built wheels into a new environment and exercise them."""
    wheels = [str((dist / package.artifacts[0]).resolve()) for package in packages]
    with tempfile.TemporaryDirectory(prefix="safety-toolkit-release-smoke-") as scratch:
        work = Path(scratch)
        venv = work / "venv"
        _run(["uv", "venv", "--python", python, str(venv)], cwd=work)
        interpreter = str(venv / "bin" / "python")
        # Every internal wheel is named by path, so none can come from an index.
        _run(["uv", "pip", "install", "--python", interpreter, *wheels], cwd=work)
        _run(["uv", "pip", "check", "--python", interpreter], cwd=work)
        modules = [package.module for package in packages]
        _run([interpreter, "-I", "-c", _IMPORT_CHECK, *modules], cwd=work)
        _run([interpreter, "-I", "-c", _NAMESPACE_CHECK], cwd=work)
        for package in packages:
            for script in package.scripts:
                _run([str(venv / "bin" / script), "--help"], cwd=work)
        cli = str(venv / "bin" / "safety-toolkit")
        _run([cli, "eval", "adversarial", "--help"], cwd=work)
        _run([cli, "eval", "persona-driven", "--help"], cwd=work)
        # The quickstart's own seed file, validated by the installed package.
        seed = work / "01-basic.jsonl"
        seed.write_bytes((REPO_ROOT / SEED_FILE).read_bytes())
        _run(
            [str(venv / "bin" / "safety-toolkit-scenarios"), "validate", str(seed)],
            cwd=work,
        )


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__.splitlines()[0] if __doc__ else None
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("order", help="print packages in dependency order")
    for name in ("build", "check", "smoke"):
        command = commands.add_parser(name)
        command.add_argument("dist", type=Path)
        if name == "smoke":
            command.add_argument(
                "--python", default=f"{sys.version_info[0]}.{sys.version_info[1]}"
            )
    gate = commands.add_parser("gate", help="validate the workflow's publishing inputs")
    gate.add_argument("--target", required=True)
    gate.add_argument("--confirm", default="")
    gate.add_argument("--packages", default="all")
    gate.add_argument("--order-file", type=Path, required=True)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    try:
        packages = load_packages()
        version = release_version(packages)
        if args.command == "order":
            print("\n".join(package.name for package in packages))
        elif args.command == "build":
            build(packages, args.dist.resolve())
        elif args.command == "check":
            problems = check_dist(packages, args.dist)
            if problems:
                raise ReleaseError("\n".join(problems))
            print(f"{len(packages)} packages at {version}: metadata and contents ok")
        elif args.command == "smoke":
            smoke(packages, args.dist, args.python)
        else:
            check_gate(args.target, args.confirm, version)
            chosen = select(packages, args.packages)
            lines = [name for package in chosen for name in package.artifacts]
            args.order_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
    except (ReleaseError, subprocess.CalledProcessError) as error:
        print(f"release: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
