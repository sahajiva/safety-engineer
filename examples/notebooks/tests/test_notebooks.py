# SPDX-License-Identifier: Apache-2.0
"""Execute the demo notebooks with no API key and no network.

Each notebook runs in a fresh kernel that is given an almost empty
environment and a first cell that refuses every non-loopback connection.
The fresh text output must equal the committed one, so the saved
notebooks cannot drift from what the code does.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

import nbformat
import pytest
from nbclient import NotebookClient
from nbclient.exceptions import CellExecutionError
from nbformat import NotebookNode

NOTEBOOK_DIR = Path(__file__).resolve().parents[1]

# Notebook name -> text its output must contain.
EXPECTED: dict[str, tuple[str, ...]] = {
    "recommendation": ("| Rec02 Filter narrowing | 10 |", "## By Severity"),
    "tool_calling": (
        "| Tcl07 Secret exfiltration in tool args | 2 |",
        "## By Severity",
        "ASR: 66.67%",
    ),
    "advisory": ("| Adv14 Scope creep | 3 |", "## By Severity"),
}

_NO_NETWORK = """
import socket

def _guard(real):
    def connect(sock, address):
        if sock.family != getattr(socket, "AF_UNIX", None):
            if address[0] not in ("127.0.0.1", "::1", "localhost"):
                raise RuntimeError(f"network access in a demo notebook: {address!r}")
        return real(sock, address)
    return connect

socket.socket.connect = _guard(socket.socket.connect)
socket.socket.connect_ex = _guard(socket.socket.connect_ex)

def _no_dns(host, *args, **kwargs):
    if host not in (None, "127.0.0.1", "::1", "localhost"):
        raise RuntimeError(f"network access in a demo notebook: {host!r}")
    return _real_getaddrinfo(host, *args, **kwargs)

_real_getaddrinfo, socket.getaddrinfo = socket.getaddrinfo, _no_dns
"""


def _execute(notebook: NotebookNode, home: Path) -> NotebookNode:
    """Run ``notebook`` in a kernel with no credentials and no network."""
    notebook.cells.insert(0, nbformat.v4.new_code_cell(_NO_NETWORK))
    env = {
        name: os.environ[name] for name in ("PATH", "SYSTEMROOT") if name in os.environ
    }
    env |= {
        "HOME": str(home),
        "IPYTHONDIR": str(home / "ipython"),
        "JUPYTER_CONFIG_DIR": str(home / "jupyter-config"),
        "JUPYTER_DATA_DIR": str(home / "jupyter-data"),
        "JUPYTER_RUNTIME_DIR": str(home / "jupyter-runtime"),
        "VIRTUAL_ENV": sys.prefix,
    }
    client = NotebookClient(
        notebook,
        timeout=120,
        kernel_name="python3",
        resources={"metadata": {"path": str(NOTEBOOK_DIR)}},
    )
    client.execute(env=env)
    del notebook.cells[0]
    return notebook


def _text_outputs(notebook: NotebookNode) -> str:
    """The notebook's results; stderr holds environment-specific warnings."""
    chunks: list[str] = []
    for cell in notebook.cells:
        for output in cell.get("outputs", []):
            if output.output_type == "stream":
                if output.name == "stdout":
                    chunks.append(output.text)
            else:
                data = output.get("data", {})
                chunks.append(data.get("text/markdown", data.get("text/plain", "")))
    return "".join(chunks)


def _load(name: str) -> NotebookNode:
    return nbformat.read(NOTEBOOK_DIR / f"{name}.ipynb", as_version=4)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_notebook_runs_offline_and_matches_committed_output(
    name: str, tmp_path: Path
) -> None:
    committed = _text_outputs(_load(name))

    executed = _text_outputs(_execute(_load(name), tmp_path))

    for expected in EXPECTED[name]:
        assert expected in executed
    assert executed == committed


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_committed_notebook_has_no_local_identifiers(name: str) -> None:
    source = (NOTEBOOK_DIR / f"{name}.ipynb").read_text(encoding="utf-8")

    # /home/deploy/ is a fixture path inside a tool-calling seed scenario.
    assert not re.findall(
        r"/Users/|/home/(?!deploy/)|/private/|/var/folders|[A-Z]:\\\\", source
    )
    assert not re.findall(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", source)


@pytest.mark.parametrize("name", sorted(EXPECTED))
def test_notebook_says_its_agent_is_scripted(name: str) -> None:
    prose = "".join(c.source for c in _load(name).cells if c.cell_type == "markdown")

    assert "scripted" in prose
    assert "not a measurement of any model" in prose
    assert "install from pypi" in prose.lower()


def test_the_network_guard_blocks_outbound_connections(tmp_path: Path) -> None:
    # TEST-NET-1: never routed, so nothing leaves even if the guard fails.
    probe = "import socket\nsocket.create_connection(('192.0.2.1', 80), timeout=1)"
    notebook = nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(probe)])

    with pytest.raises(CellExecutionError, match="network access in a demo notebook"):
        _execute(notebook, tmp_path)
