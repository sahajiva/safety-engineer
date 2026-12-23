# SPDX-License-Identifier: Apache-2.0

"""GitHub webhook handler for docs content refresh.

This module delivers task 5 of the docs-mcp app (bd issue ``se-5dh``):
the webhook endpoint that lets a push to the docs-site source markdown
on ``main`` trigger an in-process :meth:`ContentIndexer.reindex` on the
running server, without redeploying.

The public surface is intentionally framework-agnostic:

* :class:`WebhookHandler` -- pure object that takes the raw request body
  and the ``X-Hub-Signature-256`` header value, verifies the signature,
  decides whether to dispatch a reindex, and returns a
  :class:`WebhookResponse`. The HTTP transport (Starlette / FastAPI /
  bare ASGI) is wired up by the deploy task (``se-xuu``); this module
  does not import any HTTP framework so the unit tests stay hermetic
  and the dependency graph stays small.
* :class:`WebhookResponse` -- value object carrying ``status_code`` +
  JSON-serialisable ``body``. Mapping that to a real HTTP response is
  one ``Response(content=json.dumps(body), status_code=...)`` call away.
* :func:`verify_github_signature` -- pure HMAC-SHA256 check using
  :func:`hmac.compare_digest` for a constant-time comparison. Exposed
  separately so adapter code that wants to verify signatures outside
  the handler (e.g. an alternative transport) does not have to re-derive
  the GitHub-specific ``sha256=...`` prefix handling.

Behaviour summary (per ``docs/superpowers/specs/components/docs-mcp/
05-webhook-refresh.md`` §5 + the orchestrator-brief refinements):

=========================================  =====
Condition                                  Response
=========================================  =====
No secret configured                       403 disabled
Missing or empty signature header          401 invalid signature
Malformed signature header                 401 invalid signature
HMAC mismatch                              401 invalid signature
Non-JSON / non-mapping payload             400 invalid payload
Ping event (``zen`` / ``hook_id`` keys)    200 ignored (noop)
Push to non-main ``ref``                   200 ignored (noop)
Push to main without docs-content paths    200 ignored (noop)
Push to main with docs-content paths       200 ok + reindex
=========================================  =====

The "docs-content paths" filter is the spec invariant that keeps an
unrelated push to ``apps/docs-mcp/`` or a workflow file from triggering
a wasteful reindex. The watched prefix is
``apps/docs-site/src/content/docs/`` per overview §1: the indexer
reads from that tree, so changes anywhere else are by construction
irrelevant to the served content.

Security notes:

* The shared secret is held as :class:`pydantic.SecretStr` on the
  config object and is only unwrapped inside
  :func:`verify_github_signature` when the HMAC is actually computed.
  No log line, exception message, or response body in this module
  contains the raw secret value.
* HMAC comparison goes through :func:`hmac.compare_digest`. A direct
  ``==`` comparison against an attacker-controlled signature leaks
  timing information about which prefix matched and is forbidden by
  the orchestrator brief.
* Disabled mode (``refresh_webhook_secret=None``) deliberately returns
  403 instead of silently accepting unsigned requests. The spec's
  task-4 example collapses dev-mode and prod-mode into the same
  branch; the orchestrator brief is stricter -- a deployment without a
  secret configured must not accept refresh triggers from the public
  internet, full stop. Local dev that needs the unsigned path can set
  any non-empty secret and use it from the test client.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final, cast

from pydantic import SecretStr

if TYPE_CHECKING:
    from safety_engineer_docs_mcp.config import MCPDocsServerConfig
    from safety_engineer_docs_mcp.content_indexer import ContentIndexer

__all__ = [
    "WebhookHandler",
    "WebhookResponse",
    "verify_github_signature",
]


_log = logging.getLogger(__name__)


# Prefix every GitHub HMAC-SHA256 signature carries. The header value
# we receive is ``sha256=<hex>``; everything before the first ``=`` is
# the algorithm tag GitHub uses to disambiguate from the legacy
# ``X-Hub-Signature`` (SHA-1) header.
_SIGNATURE_PREFIX: Final[str] = "sha256="

# Path prefix on the docs-site source tree. A pushed commit only
# triggers a reindex if at least one changed path starts with this
# string. The trailing slash matters: without it, a hypothetical
# ``apps/docs-site/src/content/docs-extra/`` would also match.
_DOCS_CONTENT_PREFIX: Final[str] = "apps/docs-site/src/content/docs/"

# Branch ref a push must target to count. GitHub ships full refs in the
# ``ref`` field of a push payload, e.g. ``refs/heads/main``. Anything
# other than this exact value (release branches, tag pushes, PR
# branches) is a 200-noop.
_MAIN_REF: Final[str] = "refs/heads/main"


@dataclass(frozen=True)
class WebhookResponse:
    """Outcome of a single :meth:`WebhookHandler.handle` call.

    Attributes:
        status_code: HTTP status code the transport layer should
            return verbatim. One of ``200``, ``400``, ``401``, ``403``.
        body: JSON-serialisable response body. Always contains a
            ``status`` field; ``"ok"`` paths additionally include
            ``documents_indexed`` (the indexer's reported count).
            ``"ignored"`` paths include a human-readable ``reason``.
            Error paths (4xx) include ``error_code`` + ``message`` per
            the framework convention in design-principles.md §11.
    """

    status_code: int
    body: dict[str, Any] = field(default_factory=dict[str, Any])


def verify_github_signature(
    payload: bytes,
    signature: str,
    secret: SecretStr,
) -> bool:
    """Verify a GitHub ``X-Hub-Signature-256`` header against ``payload``.

    Args:
        payload: Raw request body bytes exactly as received over the
            wire. The signature GitHub computed is over these bytes;
            re-serialising the parsed JSON is *not* equivalent because
            whitespace and key order differ.
        signature: The ``X-Hub-Signature-256`` header value, including
            its ``sha256=`` prefix. An empty string, a missing prefix,
            or any non-hex tail is treated as an invalid signature
            (returns ``False``); we never raise, so the handler can
            map every shape of invalidity to the same 401 branch.
        secret: Shared secret configured on the GitHub webhook and
            held in :attr:`MCPDocsServerConfig.refresh_webhook_secret`.
            Wrapped in :class:`SecretStr` so the raw value cannot be
            ``repr``-ed accidentally; we unwrap once here, immediately
            before computing the HMAC.

    Returns:
        ``True`` iff the signature is well-formed and the HMAC-SHA256
        of ``payload`` under ``secret`` matches the supplied digest.
        Comparison uses :func:`hmac.compare_digest` for constant-time
        equality; never ``==``.
    """
    if not signature.startswith(_SIGNATURE_PREFIX):
        return False
    raw_secret = secret.get_secret_value()
    if not raw_secret:
        # An empty secret would HMAC-verify against anyone -- belt and
        # braces against a misconfigured deployment that set the env
        # var to the empty string. ``MCPDocsServerConfig`` defaults to
        # ``None`` (which the handler routes to 403 before we ever
        # reach this function), but a literal empty string would slip
        # past that check, so we guard here too.
        return False
    expected_digest = hmac.new(
        raw_secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()
    expected_header = _SIGNATURE_PREFIX + expected_digest
    return hmac.compare_digest(expected_header, signature)


class WebhookHandler:
    """Validates GitHub webhook deliveries and dispatches reindexes.

    The handler is constructed once at server startup with the typed
    config (for the secret) and the live :class:`ContentIndexer` (the
    object whose :meth:`~ContentIndexer.reindex` we call on a relevant
    push). It carries no other state; every request is independent.

    Args:
        config: The app's :class:`MCPDocsServerConfig`. Only
            :attr:`~MCPDocsServerConfig.refresh_webhook_secret` is read.
        indexer: The live content indexer the docs server is serving
            from. ``handle`` calls :meth:`~ContentIndexer.reindex`
            exactly once on a relevant push and includes the returned
            document count in the response body.

    Example:
        >>> handler = WebhookHandler(config=cfg, indexer=indexer)
        >>> resp = handler.handle(payload=body, signature=sig)
        >>> resp.status_code, resp.body["status"]
        (200, 'ok')
    """

    def __init__(
        self,
        config: MCPDocsServerConfig,
        indexer: ContentIndexer,
    ) -> None:
        self._config = config
        self._indexer = indexer

    def handle(
        self,
        *,
        payload: bytes,
        signature: str | None,
    ) -> WebhookResponse:
        """Process one webhook delivery; return the structured response.

        The control flow is the spec's table verbatim. We deliberately
        do not raise exceptions for the 4xx branches -- an HTTP-error
        response is a normal outcome of webhook validation, not a
        program error -- so callers can map :attr:`WebhookResponse`
        straight onto a transport response without try/except.

        Args:
            payload: Raw request body bytes. Required even for the
                disabled / unsigned branches because the JSON parse
                still happens after signature verification.
            signature: The ``X-Hub-Signature-256`` header value, or
                ``None`` if the header was absent. Both ``None`` and
                an empty string are treated as "no signature
                supplied" (401).

        Returns:
            A :class:`WebhookResponse` with the appropriate
            ``status_code`` and a JSON-serialisable ``body``.
        """
        secret = self._config.refresh_webhook_secret
        if secret is None:
            # 403 (not 401) so an operator running ``curl`` against a
            # disabled deployment immediately understands the webhook
            # path is turned off, rather than thinking they have a
            # signature problem.
            return WebhookResponse(
                status_code=403,
                body={
                    "status": "disabled",
                    "error_code": "webhook_disabled",
                    "message": (
                        "Refresh webhook is disabled because no secret "
                        "is configured (refresh_webhook_secret=None)."
                    ),
                },
            )

        if not signature or not verify_github_signature(payload, signature, secret):
            return WebhookResponse(
                status_code=401,
                body={
                    "status": "unauthorized",
                    "error_code": "invalid_signature",
                    "message": "X-Hub-Signature-256 missing or did not verify.",
                },
            )

        parsed = _parse_json_payload(payload)
        if parsed is None:
            return WebhookResponse(
                status_code=400,
                body={
                    "status": "bad_request",
                    "error_code": "invalid_payload",
                    "message": "Request body is not a JSON object.",
                },
            )

        if _is_ping_event(parsed):
            return WebhookResponse(
                status_code=200,
                body={"status": "ignored", "reason": "ping event"},
            )

        ref = parsed.get("ref")
        if ref != _MAIN_REF:
            return WebhookResponse(
                status_code=200,
                body={
                    "status": "ignored",
                    "reason": f"push not to {_MAIN_REF} (ref={ref!r})",
                },
            )

        if not _push_touches_docs_content(parsed):
            return WebhookResponse(
                status_code=200,
                body={
                    "status": "ignored",
                    "reason": (f"push did not touch {_DOCS_CONTENT_PREFIX}**"),
                },
            )

        _log.info("Webhook accepted; reindexing docs content.")
        count = self._indexer.reindex()
        return WebhookResponse(
            status_code=200,
            body={"status": "ok", "documents_indexed": count},
        )


def _parse_json_payload(payload: bytes) -> dict[str, Any] | None:
    """Parse ``payload`` as a JSON object; return ``None`` on any failure.

    GitHub always posts JSON objects (never arrays or scalars), so a
    successful parse to anything other than ``dict`` is treated as an
    invalid payload and routed to 400 by the caller.
    """
    try:
        decoded = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    if not isinstance(decoded, dict):
        return None
    # ``json.loads`` on a JSON object always yields ``dict[str, Any]``
    # at runtime (object keys are strings by spec); the cast tells
    # pyright the same thing without forcing a per-key isinstance walk.
    return cast("dict[str, Any]", decoded)


def _is_ping_event(payload: dict[str, Any]) -> bool:
    """True if ``payload`` looks like the GitHub ping event.

    GitHub sends a one-shot ping immediately after a webhook is
    configured. Its payload has no ``ref`` field but does carry
    ``zen`` (a quote string) and ``hook_id`` (the integer ID of the
    webhook itself). We require both keys so a malformed push that
    happens to omit ``ref`` does not get silently masked as a ping.
    """
    return "zen" in payload and "hook_id" in payload


def _push_touches_docs_content(payload: dict[str, Any]) -> bool:
    """True if any path mentioned by the push starts with the docs prefix.

    A push event lists changed paths under each commit's ``added``,
    ``removed``, and ``modified`` arrays. We union all three across
    every commit in the push and check if any entry starts with
    :data:`_DOCS_CONTENT_PREFIX`. An empty union (e.g. a force-push
    that GitHub reports with no commit detail) returns ``False`` so
    we do not reindex on a push we cannot verify is content-relevant.
    """
    commits_raw = payload.get("commits")
    if not isinstance(commits_raw, list):
        return False
    commits = cast("list[Any]", commits_raw)
    for commit in commits:
        if not isinstance(commit, dict):
            continue
        commit_dict = cast("dict[str, Any]", commit)
        for field_name in ("added", "removed", "modified"):
            paths_raw = commit_dict.get(field_name)
            if not isinstance(paths_raw, list):
                continue
            paths = cast("list[Any]", paths_raw)
            for path in paths:
                if isinstance(path, str) and path.startswith(_DOCS_CONTENT_PREFIX):
                    return True
    return False
