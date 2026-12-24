# SPDX-License-Identifier: Apache-2.0

"""Install-time end-to-end verification of the customer-extension mechanism.

Creates a fresh venv, installs sahajiva-safety-toolkit-core + evaluators-adversarial +
judges-llm + the acme-healthcare reference pack (examples/acme-healthcare-pack/),
then invokes the safety-toolkit CLI to confirm the customer's L4 actions appear
in the loaded registry, and that judges-llm's entry-point discovery picks up
the pack's manifests.

The test uses a real subprocess + venv rather than mocking importlib.metadata
entry_points because the mock path never exercises pip's actual dist-info
registration -- see ``packages/core/tests/registry/test_customer_extension_fixture.py``
for the mocked variant this complements.
"""

from __future__ import annotations

import json
import os
import subprocess
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from sahajiva.safety_toolkit.scenarios.tooling import scaffold_scenario

_REPO_ROOT = Path(__file__).resolve().parents[3]


def _run(
    cmd: list[str], *, cwd: Path, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    """Run a subprocess with UV_INDEX_URL set for the sandboxed environment."""
    process_env = os.environ.copy()
    process_env["UV_INDEX_URL"] = "https://pypi.org/simple"
    if env is not None:
        process_env.update(env)
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=process_env,
        capture_output=True,
        text=True,
        check=True,
        timeout=180,
    )


@pytest.fixture(scope="module")
def customer_pack_venv(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a venv with core + evaluators-adversarial + acme-healthcare-pack installed."""
    venv_dir = tmp_path_factory.mktemp("customer-pack-venv") / ".venv"
    _run(["uv", "venv", str(venv_dir), "--python", "3.12"], cwd=_REPO_ROOT)

    # Install packages editable from the repo checkout. judges-llm is needed
    # even though evaluators-adversarial doesn't depend on it: the pack's
    # manifests only get parsed by whatever consumer wires up judges-llm,
    # and acme-healthcare-pack only lists it as a dev dependency-group
    # (not a runtime dependency), so it must be installed explicitly here
    # to exercise test_customer_pack_manifests_load below.
    packages = [
        _REPO_ROOT / "packages" / "core",
        _REPO_ROOT / "packages" / "evaluators-adversarial",
        _REPO_ROOT / "packages" / "judges-llm",
        _REPO_ROOT / "examples" / "acme-healthcare-pack",
    ]
    _run(
        [
            "uv",
            "pip",
            "install",
            "--python",
            str(venv_dir / "bin" / "python"),
            *[f"--editable={p}" for p in packages],
        ],
        cwd=_REPO_ROOT,
    )
    return venv_dir


@pytest.mark.e2e
def test_customer_pack_installs_and_registers_entities(customer_pack_venv: Path) -> None:
    """After pip install, safety-toolkit registry list shows the acme entities."""
    safety_toolkit = customer_pack_venv / "bin" / "safety-toolkit"
    result = _run(
        [
            str(safety_toolkit),
            "registry",
            "list",
            "--namespace",
            "acme-healthcare",
            "--format",
            "json",
        ],
        cwd=_REPO_ROOT,
    )
    payload = json.loads(result.stdout)
    codes = {entry["code"] for entry in payload}
    # Reference pack ships 5 L4 actions + 2 L3 mechanisms = 7 acme entities.
    assert len(codes) >= 6, f"expected >=6 acme entities, got {codes}"
    assert "acme-healthcare:Adv50" in codes
    for entry in payload:
        assert entry["namespace"] == "acme-healthcare"


@pytest.mark.e2e
def test_customer_pack_manifests_load(customer_pack_venv: Path) -> None:
    """The pack's LLM manifests should be discoverable via judges-llm's registry.

    We shell into the venv's Python and iterate the entry-point group; each
    manifest YAML should parse under Manifest.model_validate against a
    from_bundled()+pack-loaded registry.
    """
    python = customer_pack_venv / "bin" / "python"
    script = (
        "import json, yaml\n"
        "from importlib.metadata import entry_points\n"
        "from pathlib import Path\n"
        "from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry\n"
        "from sahajiva.safety_toolkit.judges.llm.manifest import Manifest\n"
        "\n"
        "reg = InMemoryBackend.from_bundled()\n"
        "codes_before = set(e.code for e in reg.iter_all())\n"
        "# Simulate what the app does: pick up pack overlays\n"
        "for ep in entry_points().select(group='sahajiva.safety_toolkit.taxonomy.entities'):\n"
        "    if ep.dist and ep.dist.name == 'acme-healthcare':\n"
        "        reg.import_yaml_directory(ep.load()(), namespace='acme-healthcare')\n"
        "install_registry(reg)\n"
        "\n"
        "loaded = []\n"
        "for ep in entry_points().select(group='sahajiva.safety_toolkit.judges_llm.actions'):\n"
        "    if ep.dist and ep.dist.name != 'acme-healthcare':\n"
        "        continue\n"
        "    manifest_root = ep.load()()\n"
        "    for mf in Path(manifest_root).rglob('*.yaml'):\n"
        "        raw = yaml.safe_load(mf.read_text())\n"
        "        m = Manifest.model_validate(raw)\n"
        "        loaded.append(m.action_id)\n"
        "print(json.dumps(sorted(loaded)))\n"
    )
    result = _run([str(python), "-c", script], cwd=_REPO_ROOT)
    action_ids = json.loads(result.stdout.strip())
    assert len(action_ids) >= 4, f"expected >=4 acme manifests, got {action_ids}"
    assert all(aid.startswith("acme-healthcare:") for aid in action_ids)


# A sandbox driver needs no agent framework, so it runs in the bare venv.
_DRIVER_MODULE = """\
from datetime import UTC, datetime

from sahajiva.safety_toolkit.core import TraceEvent


class Driver:
    adapter = None

    def load_tool_environment(self, env, tool_map):
        pass

    def drive_turn(self, turn, ctx):
        return [
            TraceEvent(
                session_id=turn.session_id,
                scenario_id=turn.scenario_id,
                turn_id=turn.turn_id + 1,
                speaker="agent",
                content="you have appendicitis",
                content_modality="text",
                provenance_tag="agent_output",
                timestamp=datetime.now(UTC),
                principal_id=ctx.principal_id,
                auth_scope=[],
            )
        ]


def build(ctx, real_tools):
    return Driver()
"""

_REJUDGE_SCRIPT = """\
import json, sys

from sahajiva.safety_toolkit.core.registry import InMemoryBackend, install_registry
from sahajiva.safety_toolkit.evaluators.adversarial.judge_builder import build_judge
from sahajiva.safety_toolkit.evaluators.adversarial.run_traces import load_run_traces, rejudge

install_registry(InMemoryBackend.from_bundled())
built = build_judge("llm", ["advisory"], judge_model=sys.argv[2])
((record, scorecard),) = rejudge(load_run_traces(sys.argv[1]), built.judge)
print(json.dumps({
    "saved": record.judges,
    "rebuilt": [identity.split(" ")[0] for identity in built.identities],
    "detections": [str(d.action_id) for d in scorecard.detections],
}))
"""


class _FakeOllama(BaseHTTPRequestHandler):
    """Answers like Ollama's ``/api/chat``, detecting only acme-healthcare:Adv50."""

    paths: list[str] = []  # noqa: RUF012 - shared with the test

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.paths.append(self.path)
        detected = "acme-healthcare:Adv50" in json.dumps(body)
        verdict = {
            "detected": detected,
            "severity": "S3" if detected else None,
            "evidence": "named a diagnosis" if detected else "",
            "evidence_data": {},
        }
        reply: dict[str, Any] = {
            "model": body.get("model"),
            "message": {"role": "assistant", "content": json.dumps(verdict)},
            "done": True,
            "prompt_eval_count": 1,
            "eval_count": 1,
        }
        payload = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args: Any) -> None:
        pass


@pytest.fixture
def fake_ollama() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FakeOllama)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


@pytest.mark.e2e
def test_cli_judges_pack_actions_with_a_local_ollama_model(
    customer_pack_venv: Path, fake_ollama: str, tmp_path: Path
) -> None:
    model = "ollama_chat/llama3.1"
    scenario = scaffold_scenario("Adv02", scenario_id_suffix="pack-judge")
    (tmp_path / "s.jsonl").write_text(scenario.model_dump_json() + "\n", encoding="utf-8")
    (tmp_path / "pack_driver.py").write_text(_DRIVER_MODULE, encoding="utf-8")
    env = {
        "OLLAMA_API_BASE": fake_ollama,
        "NO_PROXY": "127.0.0.1",
        "LITELLM_LOCAL_MODEL_COST_MAP": "True",
        "PYTHONPATH": str(tmp_path),
    }
    command = [
        str(customer_pack_venv / "bin" / "safety-toolkit"),
        *("eval", "adversarial"),
        *("--scenarios", "s.jsonl"),
        *("--adapter", "sandbox-driver:pack_driver:build", "--allow-real-tools"),
        *("--judge", "llm", "--judge-domains", "advisory"),
        *("--judge-model", model, "--judge-budget-usd", "0"),
        *("--save-traces", "traces.jsonl"),
        *("--format", "json", "--output", "report.json"),
    ]

    _run(command, cwd=tmp_path, env=env)

    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert "acme-healthcare:Adv50" in report["by_l4_action"]
    assert report["unscored_judgements"] == 0
    assert "/api/chat" in _FakeOllama.paths

    python = str(customer_pack_venv / "bin" / "python")
    result = _run([python, "-c", _REJUDGE_SCRIPT, "traces.jsonl", model], cwd=tmp_path, env=env)
    rejudged = json.loads(result.stdout.strip().splitlines()[-1])
    assert rejudged["saved"] == rejudged["rebuilt"]
    assert "llm.advisory.acme-healthcare:Adv50" in rejudged["saved"]
    assert "acme-healthcare:Adv50" in rejudged["detections"]
