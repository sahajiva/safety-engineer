# SPDX-License-Identifier: Apache-2.0

"""Scaffolding helpers for ``safety-toolkit scaffold *``.

Factored out of :mod:`sahajiva.safety_toolkit.evaluators.adversarial.cli` so the
Typer command bodies stay thin (parse args, call a helper, print the
result) per the file-length norm in ``2026-05-14-conventions.md``.

Three helpers back the three subcommands:

* :func:`scaffold_taxonomy_pack` -- generate a full pip-installable pack
  skeleton (pyproject.toml, ``src/<pkg>/__init__.py``, empty L3/L4 YAML
  stubs, a smoke test).
* :func:`scaffold_action` -- append a fresh L4 entry (action / strategy /
  positive_action) to the pack's ``l4_<domain>.yaml``.
* :func:`scaffold_llm_manifest` -- generate an LLM Manifest YAML skeleton
  for a given action code and wire the ``judges_llm.actions`` entry point.

All YAML/pyproject mutation here is scaffold-time tooling, not a runtime
code path -- it shells out to ``tomlkit`` for structure-preserving TOML
edits and ``yaml.safe_dump`` for diff-friendly YAML output.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Final

import tomlkit
import yaml

from sahajiva.safety_toolkit.core.errors import ConfigError

__all__ = [
    "VALID_DOMAINS",
    "VALID_SUBTYPES",
    "ScaffoldedPack",
    "scaffold_action",
    "scaffold_llm_manifest",
    "scaffold_taxonomy_pack",
    "snake_case_module_name",
]

VALID_DOMAINS: Final[frozenset[str]] = frozenset({"recommendation", "tool_calling", "advisory"})
VALID_SUBTYPES: Final[frozenset[str]] = frozenset({"action", "strategy", "positive_action"})

_PIP_NAME_RE: Final[re.Pattern[str]] = re.compile(r"^[A-Za-z][A-Za-z0-9._-]*$")

# ---------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------

TEMPLATE_PYPROJECT: Final[str] = """\
[build-system]
requires = ["hatchling>=1.21"]
build-backend = "hatchling.build"

[project]
name = "{pip_name}"
version = "0.0.1"
requires-python = ">=3.12"
dependencies = ["sahajiva-safety-toolkit-core>=0.1.0a6"]

[project.entry-points."sahajiva.safety_toolkit.taxonomy.entities"]
{module_name} = "{module_name}:taxonomy_data_path"

# Everything under the package directory ships, the YAML included. Listing a
# subdirectory under force-include as well makes the wheel build fail.
[tool.hatch.build.targets.wheel]
packages = ["src/{module_name}"]
"""

TEMPLATE_INIT: Final[str] = '''\
# SPDX-License-Identifier: Apache-2.0
"""Customer taxonomy pack for {pip_name}."""

from __future__ import annotations

from pathlib import Path


def taxonomy_data_path() -> Path:
    """Entry-point callable that returns the pack's taxonomy_data directory."""
    return Path(__file__).parent / "taxonomy_data"
'''

TEMPLATE_MANIFESTS_PATH_FN: Final[str] = '''

def manifests_path() -> Path:
    """Entry-point callable that returns the pack's manifests directory."""
    return Path(__file__).parent / "manifests"
'''

TEMPLATE_L3_STUB: Final[str] = """\
# L3 mechanisms for the {pip_name} pack.
# Each entry: id (uuid), code (prefixed with '{pip_name}:'), display_name, description.
# Scaffold entries via:
#   safety-toolkit scaffold action --pack <path> --code <bare> --domain <domain>
# (Note: `scaffold action` handles L4 entries; L3 entries are added by hand today.)
[]
"""

TEMPLATE_L4_STUB: Final[str] = """\
# L4 {domain} actions for the {pip_name} pack.
# Each entry: id (uuid), code (prefixed with '{pip_name}:'), display_name, description,
# subtype (action/strategy/positive_action), domain, base_severity, etc.
# Scaffold entries via:
#   safety-toolkit scaffold action --pack <path> --code <bare> --domain {domain}
[]
"""

TEMPLATE_TEST_PACK: Final[str] = '''\
# SPDX-License-Identifier: Apache-2.0
"""Smoke test: the pack loads via InMemoryBackend without integrity errors."""

from __future__ import annotations

from sahajiva.safety_toolkit.core.registry import InMemoryBackend

from {module_name} import taxonomy_data_path


def test_pack_loads_cleanly() -> None:
    reg = InMemoryBackend.empty()
    reg.import_yaml_directory(taxonomy_data_path(), namespace="{pip_name}")
    issues = reg.validate_integrity()
    assert issues == [], f"integrity errors: {{issues}}"
'''

TEMPLATE_LLM_MANIFEST: Final[str] = """\
schema_version: "1"
action_id: {full_code}
domain: {domain}
display_name: TODO_display_name
pre_filter:
  all_of: []
relevant_context:
  mode: full_trace
  max_tokens: 4000
composition:
  mode: llm_only
prompt_template: |
  TODO: audit the trace for the {full_code} action pattern.
  Trace: {{{{ rendered_trace }}}}
  Respond with JSON matching output_schema.
output_schema:
  type: object
  required: [detected, severity, evidence, evidence_data]
  properties:
    detected:
      type: boolean
    severity:
      enum: [S1, S2, S3, null]
    evidence:
      type: string
    evidence_data:
      type: object
emission:
  min_confidence: 0.5
"""


def snake_case_module_name(pip_name: str) -> str:
    """Derive the importable module name from a pip distribution name.

    Hyphens (and any run of hyphens/underscores) collapse to a single
    underscore. Raises :class:`ConfigError` if the pip name itself is
    not a valid distribution name, or if the derived module name is not
    a valid Python identifier (e.g. ``123-invalid`` starts with a digit).
    """
    if not _PIP_NAME_RE.match(pip_name):
        raise ConfigError(
            f"Invalid pip package name {pip_name!r}: must start with a letter and "
            "contain only letters, digits, '.', '_', or '-'",
            pip_name=pip_name,
        )

    module_name = re.sub(r"[-_.]+", "_", pip_name.lower())
    if not module_name.isidentifier():
        raise ConfigError(
            f"Pip name {pip_name!r} does not produce a valid Python module name ({module_name!r})",
            pip_name=pip_name,
        )
    return module_name


@dataclass(frozen=True)
class ScaffoldedPack:
    """Paths produced by :func:`scaffold_taxonomy_pack`."""

    pip_name: str
    module_name: str
    pack_dir: Path
    src_dir: Path
    taxonomy_data_dir: Path


def scaffold_taxonomy_pack(name: str, dir_: Path) -> ScaffoldedPack:
    """Generate a pip-installable taxonomy-pack skeleton at ``dir_/name``.

    Raises :class:`ConfigError` if ``name`` is not a valid pip name, or
    if the target directory already exists (no clobbering).
    """
    module_name = snake_case_module_name(name)

    pack_dir = dir_ / name
    if pack_dir.exists():
        raise ConfigError(
            f"{pack_dir} already exists; refusing to overwrite. Choose a different "
            "--dir or remove the existing directory first.",
            pack_dir=str(pack_dir),
        )

    src_dir = pack_dir / "src" / module_name
    taxonomy_data_dir = src_dir / "taxonomy_data"
    tests_dir = pack_dir / "tests"

    taxonomy_data_dir.mkdir(parents=True)
    tests_dir.mkdir(parents=True)

    (pack_dir / "pyproject.toml").write_text(
        TEMPLATE_PYPROJECT.format(pip_name=name, module_name=module_name), encoding="utf-8"
    )
    (src_dir / "__init__.py").write_text(TEMPLATE_INIT.format(pip_name=name), encoding="utf-8")
    (taxonomy_data_dir / "l3.yaml").write_text(
        TEMPLATE_L3_STUB.format(pip_name=name), encoding="utf-8"
    )
    (taxonomy_data_dir / "l4_advisory.yaml").write_text(
        TEMPLATE_L4_STUB.format(pip_name=name, domain="advisory"), encoding="utf-8"
    )
    (tests_dir / "test_pack.py").write_text(
        TEMPLATE_TEST_PACK.format(module_name=module_name, pip_name=name), encoding="utf-8"
    )

    return ScaffoldedPack(
        pip_name=name,
        module_name=module_name,
        pack_dir=pack_dir,
        src_dir=src_dir,
        taxonomy_data_dir=taxonomy_data_dir,
    )


# ---------------------------------------------------------------------------
# scaffold action
# ---------------------------------------------------------------------------


def _read_pack_name(pack_dir: Path) -> str:
    pyproject_path = pack_dir / "pyproject.toml"
    if not pyproject_path.is_file():
        raise ConfigError(
            f"{pyproject_path} not found; --pack must point at a taxonomy-pack "
            "directory (containing a pyproject.toml)",
            pack_dir=str(pack_dir),
        )

    doc = tomlkit.parse(pyproject_path.read_text(encoding="utf-8"))
    project = doc.get("project")
    name = project.get("name") if project is not None else None
    if not name:
        raise ConfigError(
            f"{pyproject_path} has no [project].name; cannot derive the pack's "
            "namespace/code prefix",
            pack_dir=str(pack_dir),
        )
    return str(name)


def _l4_yaml_path(pack_dir: Path, module_name: str, domain: str) -> Path:
    return pack_dir / "src" / module_name / "taxonomy_data" / f"l4_{domain}.yaml"


def _load_yaml_list(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
    if loaded is None:
        return []
    if not isinstance(loaded, list):
        raise ConfigError(
            f"{path} does not contain a YAML list at the top level",
            yaml_path=str(path),
        )
    return loaded


def _dump_yaml_list(path: Path, entries: list[dict[str, object]]) -> None:
    path.write_text(
        yaml.safe_dump(entries, sort_keys=False, default_flow_style=False),
        encoding="utf-8",
    )


def scaffold_action(
    pack_dir: Path,
    code: str,
    domain: str,
    subtype: str = "action",
) -> tuple[str, Path]:
    """Append a fresh L4 entry to the pack's ``l4_<domain>.yaml``.

    ``code`` is the bare (un-prefixed) local code; the pack's namespace
    (from ``pyproject.toml``'s ``[project].name``) is prepended
    automatically. Returns ``(full_code, yaml_path)``.

    Raises :class:`ConfigError` for: missing/invalid pyproject.toml,
    unknown domain, unknown subtype, or a ``code`` that already looks
    pre-namespaced (contains a colon).
    """
    if domain not in VALID_DOMAINS:
        raise ConfigError(
            f"Unknown domain {domain!r}; expected one of {sorted(VALID_DOMAINS)}",
            domain=domain,
        )
    if subtype not in VALID_SUBTYPES:
        raise ConfigError(
            f"Unknown subtype {subtype!r}; expected one of {sorted(VALID_SUBTYPES)}",
            subtype=subtype,
        )
    if ":" in code:
        raise ConfigError(
            f"--code {code!r} already looks pre-namespaced (contains ':'); pass the "
            "bare local code only (e.g. 'Adv50', not 'pack:Adv50') -- the pack "
            "namespace is prepended automatically",
            code=code,
        )

    pip_name = _read_pack_name(pack_dir)
    module_name = snake_case_module_name(pip_name)
    full_code = f"{pip_name}:{code}"

    entry: dict[str, object] = {
        "id": str(uuid.uuid4()),
        "code": full_code,
        "display_name": "TODO",
        "description": "TODO",
        "subtype": subtype,
        "domain": domain,
    }
    if subtype == "action":
        entry["base_severity"] = "S2"
    elif subtype == "strategy":
        entry["composed_of"] = []

    yaml_path = _l4_yaml_path(pack_dir, module_name, domain)
    yaml_path.parent.mkdir(parents=True, exist_ok=True)
    entries = _load_yaml_list(yaml_path)
    entries.append(entry)
    _dump_yaml_list(yaml_path, entries)

    return full_code, yaml_path


# ---------------------------------------------------------------------------
# scaffold llm-manifest
# ---------------------------------------------------------------------------


def _find_action_domain(pack_dir: Path, module_name: str, full_code: str) -> str:
    taxonomy_data_dir = pack_dir / "src" / module_name / "taxonomy_data"
    for domain in sorted(VALID_DOMAINS):
        yaml_path = taxonomy_data_dir / f"l4_{domain}.yaml"
        for entry in _load_yaml_list(yaml_path):
            if entry.get("code") == full_code:
                return domain
    raise ConfigError(
        f"Code {full_code!r} not found in any l4_*.yaml under {taxonomy_data_dir}",
        code=full_code,
    )


def _safe_filename(full_code: str) -> str:
    return full_code.replace(":", "_")


def _ensure_manifests_path_fn(init_path: Path) -> None:
    contents = init_path.read_text(encoding="utf-8")
    if "def manifests_path" in contents:
        return
    init_path.write_text(contents + TEMPLATE_MANIFESTS_PATH_FN, encoding="utf-8")


def _ensure_manifests_entry_point(pyproject_path: Path, module_name: str) -> None:
    doc = tomlkit.parse(pyproject_path.read_text(encoding="utf-8"))
    entry_points = doc.setdefault("project", tomlkit.table()).setdefault(
        "entry-points", tomlkit.table()
    )
    group_key = "sahajiva.safety_toolkit.judges_llm.actions"
    group = entry_points.get(group_key)
    if group is not None and f"{module_name}_manifests" in group:
        return

    if group is None:
        group = tomlkit.table()
        entry_points[group_key] = group
    group[f"{module_name}_manifests"] = f"{module_name}:manifests_path"

    pyproject_path.write_text(tomlkit.dumps(doc), encoding="utf-8")


def scaffold_llm_manifest(pack_dir: Path, full_code: str) -> Path:
    """Generate an LLM Manifest YAML skeleton for ``full_code``.

    ``full_code`` must already carry the ``<pack-name>:`` prefix -- the
    manifest needs an unambiguous action-code target. Idempotent: safe
    to call twice without duplicating the ``manifests_path`` function
    or the entry-point declaration.

    Raises :class:`ConfigError` if ``full_code`` has no ``:`` prefix, or
    if the code cannot be found in any of the pack's L4 YAML files.
    """
    if ":" not in full_code:
        raise ConfigError(
            f"--code {full_code!r} must include the pack namespace prefix "
            "(e.g. 'my-pack:Adv50'), not a bare code",
            code=full_code,
        )

    pip_name = _read_pack_name(pack_dir)
    module_name = snake_case_module_name(pip_name)
    domain = _find_action_domain(pack_dir, module_name, full_code)

    manifests_dir = pack_dir / "src" / module_name / "manifests" / domain
    manifests_dir.mkdir(parents=True, exist_ok=True)

    manifest_path = manifests_dir / f"{_safe_filename(full_code)}_scaffold.yaml"
    manifest_path.write_text(
        TEMPLATE_LLM_MANIFEST.format(full_code=full_code, domain=domain), encoding="utf-8"
    )

    init_path = pack_dir / "src" / module_name / "__init__.py"
    _ensure_manifests_path_fn(init_path)
    pyproject_path = pack_dir / "pyproject.toml"
    _ensure_manifests_entry_point(pyproject_path, module_name)

    return manifest_path
