# syntax=docker/dockerfile:1.7
# SPDX-License-Identifier: Apache-2.0
#
# Multi-stage build for the docs MCP server (apps/docs-mcp/).
# Host-neutral: runs on any container host. Hosting is not decided.
#
# Build context expectation: the repo root, so this Dockerfile can COPY
# sibling packages (packages/core, packages/adapters-mcp) and the docs
# content tree (apps/docs-site/src/content/docs) directly:
#
#   docker build -f apps/docs-mcp/Dockerfile -t sahajiva-safety-toolkit-docs-mcp .
#   docker run --rm -p 8080:8080 sahajiva-safety-toolkit-docs-mcp
#
# fly.toml (a draft for one option) sets the same context with
# `build-context = ".."`.

# ---------- Stage 1: builder -------------------------------------------------
FROM python:3.12-slim AS builder

# uv from the official static-binary image. Pinned to `latest` here
# because the lockfile is the source of truth for dependency versions;
# uv itself is just the resolver.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /usr/local/bin/

ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /build

# Copy the workspace packages the app depends on. Order matters for
# Docker layer caching: pyproject + lockfiles first (slow-changing),
# source second (fast-changing).
COPY apps/docs-mcp/pyproject.toml apps/docs-mcp/uv.lock apps/docs-mcp/README.md apps/docs-mcp/LICENSE ./apps/docs-mcp/
COPY packages/core/pyproject.toml ./packages/core/
COPY packages/adapters-mcp/pyproject.toml ./packages/adapters-mcp/

# Source trees for the workspace packages (editable installs need them
# present at sync time).
COPY packages/core/src ./packages/core/src
COPY packages/core/README.md packages/core/LICENSE ./packages/core/
COPY packages/adapters-mcp/src ./packages/adapters-mcp/src
COPY packages/adapters-mcp/README.md packages/adapters-mcp/LICENSE ./packages/adapters-mcp/

# Source tree for the app itself.
COPY apps/docs-mcp/src ./apps/docs-mcp/src

# Sync into a project-local .venv so we can copy it into stage 2.
WORKDIR /build/apps/docs-mcp
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ---------- Stage 2: runtime -------------------------------------------------
FROM python:3.12-slim AS runtime

# Run as a non-root user. Fly.io does not require this but it is the
# standard hardening for a public-facing service.
RUN useradd --system --create-home --uid 1001 docsmcp

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:${PATH}"

WORKDIR /app

# Copy the resolved virtualenv + the app source from the builder.
COPY --from=builder --chown=docsmcp:docsmcp /build/apps/docs-mcp/.venv /app/.venv
COPY --from=builder --chown=docsmcp:docsmcp /build/apps/docs-mcp/src /app/src
COPY --from=builder --chown=docsmcp:docsmcp /build/packages /app/packages

# Bake in a copy of the docs content. Fresh content arrives via the
# /webhook endpoint after deploy; this is the cold-start corpus.
COPY --chown=docsmcp:docsmcp apps/docs-site/src/content/docs /app/content

# Server-config defaults the runtime image relies on. Each is also
# overridable via flyctl secrets / fly.toml [env] for ops flexibility.
ENV SAFETY_TOOLKIT_DOCS_MCP_TRANSPORT=http \
    SAFETY_TOOLKIT_DOCS_MCP_HTTP_HOST=0.0.0.0 \
    SAFETY_TOOLKIT_DOCS_MCP_HTTP_PORT=8080 \
    SAFETY_TOOLKIT_DOCS_MCP_DOCS_CONTENT_ROOT=/app/content

USER docsmcp

EXPOSE 8080

CMD ["python", "-m", "safety_toolkit_docs_mcp.main"]
