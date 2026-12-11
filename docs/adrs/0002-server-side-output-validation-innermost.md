---
status: accepted
date: 2026-12-11
supersedes: null
plan: docs/plans/2026-12-10-discoverable-tool-contracts
---

# ADR-0002: Server-side output validation, always on, innermost

## Context

FastMCP never checks a typed tool's `structuredContent` against the `outputSchema` it
advertises, and in dynamic discovery the MCP SDK client cannot check a proxied result (it
validates only against cached `tools/list` schemas, and `call_tool` has none). A tool
annotated `-> Person` returning `{"nickname": 5}` therefore arrives as a success. Programs
like mx-knowledge build on the schema, so a malformed success corrupts them silently.
Rejected alternatives: validating outermost (it would check results against schemas that
result-shaping middleware — e.g. FastMCP's `ResponseLimitingMiddleware` — had already
hidden, and in dynamic mode the outer `call_tool` pass runs after it anyway); an opt-out
flag (a provider would silence the check instead of fixing its schema).

## Decision

Every kit-built server validates each typed tool's own plain successful output against the
schema that tool declared, in both discovery modes, always on. The validator is added last
in `create_mcp_app()`, so it sits innermost, next to the tool, before any service
middleware reshapes the result. Every failure — including an uncheckable or invalid
declared schema — is returned as an error result, never raised; validation runs in a worker
thread with compiled validators cached by canonical schema JSON.

## Consequences

A malformed success can no longer reach a client: it gets `isError: true` and the original
payload to reconcile (ADR-0003). Providers whose payloads break their own schemas see
failures on upgrade — the 0.4.0 breaking change, softened by the eager-mode pre-check in
the release notes. Service middleware that reshapes results must also reshape the
advertised schema; mounted children's own middleware runs inside the validator, so
result-shaping middleware belongs on the kit server. Validation time is outside the tool
timeout (≈1 s per 50k items). The validator reuses FastMCP internals (`_requested_version`,
its result types), covered by ADR-0005's version cap.
