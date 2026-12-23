# SPDX-License-Identifier: Apache-2.0

"""Tests for ``safety_engineer_docs_mcp.webhook``.

Acceptance criteria covered (per the orchestrator brief for ``se-5dh``
and ``docs/superpowers/specs/components/docs-mcp/05-webhook-refresh.md``
§5):

* Valid signature on a push to ``main`` that touches docs content
  triggers :meth:`ContentIndexer.reindex` and returns ``200`` with
  ``status="ok"``.
* Bad signature returns ``401``.
* Missing signature header returns ``401``.
* Disabled mode (no secret configured) returns ``403``.
* Ping event returns ``200`` with ``status="ignored"`` and does not
  reindex.
* Push to a non-main ref returns ``200`` ignored, no reindex.
* Push to main that does not touch ``apps/docs-site/src/content/docs/``
  returns ``200`` ignored, no reindex.
* Malformed JSON returns ``400``.
* The HMAC pure function rejects unprefixed and tampered signatures.

The handler under test is purely synchronous + framework-agnostic; the
spy indexer below replaces the real :class:`ContentIndexer` so no
filesystem access is required.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import SecretStr

from safety_engineer_docs_mcp import (
    ContentIndexer,
    MCPDocsServerConfig,
    WebhookHandler,
    WebhookResponse,
    verify_github_signature,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


_SECRET_VALUE = "s3cret-shared-with-github"


class _SpyIndexer:
    """Minimal :class:`ContentIndexer` stand-in that records reindex calls.

    The handler only ever calls ``reindex()`` on its indexer, so this is
    the smallest contract we need. Returning a configurable count lets
    tests assert the value is forwarded into the response body verbatim.
    """

    def __init__(self, *, count: int = 7) -> None:
        self._count = count
        self.calls: int = 0

    def reindex(self) -> int:
        self.calls += 1
        return self._count


def _make_handler(
    *,
    secret: str | None = _SECRET_VALUE,
    indexer: _SpyIndexer | None = None,
) -> tuple[WebhookHandler, _SpyIndexer]:
    """Build a handler + spy pair with the requested secret state."""
    spy = indexer if indexer is not None else _SpyIndexer()
    config = MCPDocsServerConfig(
        refresh_webhook_secret=SecretStr(secret) if secret is not None else None,
    )
    # The spy does not subclass ``ContentIndexer`` -- duck typing is
    # fine for the handler's needs and avoids pulling in the real
    # filesystem-touching constructor. We narrow the cast at the call
    # site so pyright accepts the spy where the handler signature
    # demands a ``ContentIndexer``.
    handler = WebhookHandler(config=config, indexer=spy)  # type: ignore[arg-type]
    return handler, spy


def _sign(payload: bytes, secret: str = _SECRET_VALUE) -> str:
    """Compute the GitHub-style ``sha256=<hex>`` header for ``payload``."""
    digest = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    return f"sha256={digest}"


def _push_payload(
    *,
    ref: str = "refs/heads/main",
    paths: tuple[str, ...] = ("apps/docs-site/src/content/docs/index.md",),
    field: str = "modified",
) -> bytes:
    """Build a minimal push event body with the requested changed paths."""
    body: dict[str, Any] = {
        "ref": ref,
        "commits": [
            {
                "id": "deadbeef",
                "message": "test",
                "added": [],
                "removed": [],
                "modified": [],
            },
        ],
    }
    body["commits"][0][field] = list(paths)
    return json.dumps(body).encode("utf-8")


def _ping_payload() -> bytes:
    return json.dumps(
        {
            "zen": "Anything added dilutes everything else.",
            "hook_id": 12345,
            "hook": {"type": "Repository"},
        },
    ).encode("utf-8")


# ---------------------------------------------------------------------------
# Pure function: verify_github_signature
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_verify_signature_accepts_correct_digest() -> None:
    payload = b'{"ref":"refs/heads/main"}'
    secret = SecretStr(_SECRET_VALUE)
    sig = _sign(payload)

    assert verify_github_signature(payload, sig, secret) is True


@pytest.mark.unit
def test_verify_signature_rejects_tampered_payload() -> None:
    payload = b'{"ref":"refs/heads/main"}'
    secret = SecretStr(_SECRET_VALUE)
    sig = _sign(payload)

    assert verify_github_signature(b"tampered", sig, secret) is False


@pytest.mark.unit
def test_verify_signature_rejects_wrong_secret() -> None:
    payload = b'{"ref":"refs/heads/main"}'
    sig = _sign(payload, secret="other-secret")

    assert verify_github_signature(payload, sig, SecretStr(_SECRET_VALUE)) is False


@pytest.mark.unit
def test_verify_signature_rejects_missing_prefix() -> None:
    payload = b'{"ref":"refs/heads/main"}'
    digest = hmac.new(_SECRET_VALUE.encode(), payload, hashlib.sha256).hexdigest()

    # Same hex digest but without the GitHub-mandated ``sha256=`` prefix.
    assert verify_github_signature(payload, digest, SecretStr(_SECRET_VALUE)) is False


@pytest.mark.unit
def test_verify_signature_rejects_empty_secret() -> None:
    payload = b'{"ref":"refs/heads/main"}'
    sig = _sign(payload, secret="")

    assert verify_github_signature(payload, sig, SecretStr("")) is False


@pytest.mark.unit
def test_verify_signature_rejects_garbage_signature() -> None:
    payload = b'{"ref":"refs/heads/main"}'

    assert verify_github_signature(payload, "sha256=not-hex", SecretStr(_SECRET_VALUE)) is False
    assert verify_github_signature(payload, "", SecretStr(_SECRET_VALUE)) is False


# ---------------------------------------------------------------------------
# Handler: happy path
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_valid_signature_to_main_with_docs_changes_reindexes() -> None:
    handler, spy = _make_handler(indexer=_SpyIndexer(count=42))
    body = _push_payload()
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ok"
    assert response.body["documents_indexed"] == 42
    assert spy.calls == 1


@pytest.mark.unit
def test_added_or_removed_paths_also_trigger_reindex() -> None:
    handler, spy = _make_handler()
    for change_field in ("added", "removed"):
        body = _push_payload(field=change_field)
        sig = _sign(body)
        response = handler.handle(payload=body, signature=sig)
        assert response.status_code == 200
        assert response.body["status"] == "ok"
    assert spy.calls == 2


# ---------------------------------------------------------------------------
# Handler: signature failures (401)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_invalid_signature_returns_401() -> None:
    handler, spy = _make_handler()
    body = _push_payload()

    response = handler.handle(payload=body, signature="sha256=" + "0" * 64)

    assert response.status_code == 401
    assert response.body["error_code"] == "invalid_signature"
    assert spy.calls == 0


@pytest.mark.unit
def test_missing_signature_header_returns_401() -> None:
    handler, spy = _make_handler()
    body = _push_payload()

    response = handler.handle(payload=body, signature=None)

    assert response.status_code == 401
    assert spy.calls == 0


@pytest.mark.unit
def test_empty_signature_header_returns_401() -> None:
    handler, spy = _make_handler()
    body = _push_payload()

    response = handler.handle(payload=body, signature="")

    assert response.status_code == 401
    assert spy.calls == 0


@pytest.mark.unit
def test_signature_for_different_payload_returns_401() -> None:
    handler, spy = _make_handler()
    body = _push_payload()
    other_sig = _sign(b'{"ref":"refs/heads/other"}')

    response = handler.handle(payload=body, signature=other_sig)

    assert response.status_code == 401
    assert spy.calls == 0


# ---------------------------------------------------------------------------
# Handler: disabled mode (403)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_disabled_when_no_secret_configured_returns_403() -> None:
    handler, spy = _make_handler(secret=None)
    body = _push_payload()

    response = handler.handle(payload=body, signature=_sign(body))

    assert response.status_code == 403
    assert response.body["error_code"] == "webhook_disabled"
    assert spy.calls == 0


@pytest.mark.unit
def test_disabled_takes_precedence_over_signature_check() -> None:
    """Even a perfectly valid signature is rejected when no secret is configured."""
    handler, spy = _make_handler(secret=None)
    body = _push_payload()

    # No secret means we cannot sign correctly; an attacker-supplied
    # signature should not change the disabled outcome.
    response = handler.handle(payload=body, signature="sha256=" + "f" * 64)

    assert response.status_code == 403
    assert spy.calls == 0


# ---------------------------------------------------------------------------
# Handler: payload validation (400)
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_non_json_payload_returns_400() -> None:
    handler, spy = _make_handler()
    body = b"not json at all"
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 400
    assert response.body["error_code"] == "invalid_payload"
    assert spy.calls == 0


@pytest.mark.unit
def test_json_array_payload_returns_400() -> None:
    """GitHub never sends arrays at the top level; treat as invalid."""
    handler, spy = _make_handler()
    body = b"[1, 2, 3]"
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 400
    assert spy.calls == 0


@pytest.mark.unit
def test_invalid_utf8_payload_returns_400() -> None:
    handler, spy = _make_handler()
    body = b"\xff\xfe\x00bad"
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 400
    assert spy.calls == 0


# ---------------------------------------------------------------------------
# Handler: 200-noop branches
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_ping_event_returns_200_noop() -> None:
    handler, spy = _make_handler()
    body = _ping_payload()
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert "ping" in response.body["reason"]
    assert spy.calls == 0


@pytest.mark.unit
def test_push_to_non_main_branch_returns_200_noop() -> None:
    handler, spy = _make_handler()
    body = _push_payload(ref="refs/heads/feature-x")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert spy.calls == 0


@pytest.mark.unit
def test_tag_push_returns_200_noop() -> None:
    handler, spy = _make_handler()
    body = _push_payload(ref="refs/tags/v1.0.0")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert spy.calls == 0


@pytest.mark.unit
def test_push_to_main_without_docs_paths_returns_200_noop() -> None:
    handler, spy = _make_handler()
    body = _push_payload(paths=("packages/core/src/foo.py", "README.md"))
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert "apps/docs-site/src/content/docs/" in response.body["reason"]
    assert spy.calls == 0


@pytest.mark.unit
def test_push_to_main_with_no_commits_returns_200_noop() -> None:
    """Force-pushes can land in this state (commits omitted)."""
    handler, spy = _make_handler()
    body = json.dumps({"ref": "refs/heads/main"}).encode("utf-8")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert spy.calls == 0


@pytest.mark.unit
def test_push_with_sibling_prefix_does_not_match() -> None:
    """``apps/docs-site/src/content/docs-extra/`` must not trigger a reindex."""
    handler, spy = _make_handler()
    body = _push_payload(paths=("apps/docs-site/src/content/docs-extra/page.md",))
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert spy.calls == 0


@pytest.mark.unit
def test_push_with_mixed_paths_triggers_when_any_match() -> None:
    handler, spy = _make_handler()
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "commits": [
                {
                    "id": "c1",
                    "added": ["README.md"],
                    "removed": [],
                    "modified": ["packages/core/foo.py"],
                },
                {
                    "id": "c2",
                    "added": [],
                    "removed": [],
                    "modified": ["apps/docs-site/src/content/docs/quickstart.md"],
                },
            ],
        },
    ).encode("utf-8")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ok"
    assert spy.calls == 1


@pytest.mark.unit
def test_push_with_non_string_path_entries_ignored() -> None:
    """Robust against malformed ``modified`` arrays (e.g. nulls)."""
    handler, spy = _make_handler()
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "commits": [
                {
                    "id": "c1",
                    "added": [None, 42],
                    "removed": "not-a-list",
                    "modified": [],
                },
            ],
        },
    ).encode("utf-8")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ignored"
    assert spy.calls == 0


@pytest.mark.unit
def test_push_with_non_dict_commit_entries_ignored() -> None:
    handler, spy = _make_handler()
    body = json.dumps(
        {
            "ref": "refs/heads/main",
            "commits": ["not-a-commit-object", None],
        },
    ).encode("utf-8")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert spy.calls == 0


@pytest.mark.unit
def test_push_with_non_list_commits_ignored() -> None:
    handler, spy = _make_handler()
    body = json.dumps(
        {"ref": "refs/heads/main", "commits": "oops"},
    ).encode("utf-8")
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert spy.calls == 0


# ---------------------------------------------------------------------------
# Misc invariants
# ---------------------------------------------------------------------------


@pytest.mark.unit
def test_response_is_immutable_value_object() -> None:
    response = WebhookResponse(status_code=200, body={"status": "ok"})

    with pytest.raises(Exception):  # noqa: B017 -- frozen dataclass raises FrozenInstanceError
        response.status_code = 500  # type: ignore[misc]


@pytest.mark.unit
def test_handler_uses_constant_time_compare(monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression guard: the HMAC check must route through ``hmac.compare_digest``.

    A direct ``==`` comparison would leak timing information about the
    expected signature. We patch :func:`hmac.compare_digest` with a
    counting wrapper and assert the handler invokes it on the verify
    path.
    """
    calls: list[tuple[str, str]] = []
    real_compare = hmac.compare_digest

    def _counting_compare(a: object, b: object) -> bool:
        # Record + delegate so verification still works correctly.
        calls.append((str(a), str(b)))
        return real_compare(a, b)  # type: ignore[arg-type]

    monkeypatch.setattr(
        "safety_engineer_docs_mcp.webhook.hmac.compare_digest",
        _counting_compare,
    )
    handler, _ = _make_handler()
    body = _push_payload()

    handler.handle(payload=body, signature=_sign(body))

    assert calls, "Expected hmac.compare_digest to be called on the verify path."


@pytest.mark.unit
def test_secret_is_not_in_response_or_repr() -> None:
    """The shared secret must never appear in the handler's response or its repr."""
    handler, _ = _make_handler()
    body = _push_payload()

    valid = handler.handle(payload=body, signature=_sign(body))
    invalid = handler.handle(payload=body, signature="sha256=" + "0" * 64)
    disabled, _ = _make_handler(secret=None)
    disabled_resp = disabled.handle(payload=body, signature=None)

    for response in (valid, invalid, disabled_resp):
        assert _SECRET_VALUE not in json.dumps(response.body)
        assert _SECRET_VALUE not in repr(response)


@pytest.mark.unit
def test_real_indexer_smoke(tmp_path: Path) -> None:
    """End-to-end smoke: real :class:`ContentIndexer` is reindexed on a valid push."""
    (tmp_path / "page.md").write_text("# Hello\n", encoding="utf-8")
    indexer = ContentIndexer(tmp_path)
    indexer.reindex()

    config = MCPDocsServerConfig(refresh_webhook_secret=SecretStr(_SECRET_VALUE))
    handler = WebhookHandler(config=config, indexer=indexer)
    body = _push_payload()
    sig = _sign(body)

    response = handler.handle(payload=body, signature=sig)

    assert response.status_code == 200
    assert response.body["status"] == "ok"
    assert response.body["documents_indexed"] == 1
