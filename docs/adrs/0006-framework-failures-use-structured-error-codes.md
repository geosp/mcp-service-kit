---
status: accepted
date: 2026-12-17
supersedes: ADR-0003
plan: docs/plans/2026-12-17-structured-error-envelopes
---

# ADR-0006: Framework tool failures use structured error codes

## Context

Issue #5 changed a decision ADR-0003 made deliberately. FastMCP reports argument validation,
dispatch and unexpected-exception failures as `isError: true` results with text only, and
those strings differ between direct and proxied paths, echo raw validation inputs and can
contain unexpected exception text. Deterministic clients need a stable machine-readable
reason. Rewriting provider-defined results would break their codes and shapes; mapping prose
to codes is guesswork; leaving FastMCP's framework failures text-only leaves the gap. The
kit also relies on FastMCP exception classes and its `get_http_status_code`/`is_timeout_error`
utilities for safe classification, which belongs in the audited internals list beside
`BM25SearchTransform._search`, its result types and `_requested_version`.

## Decision

We will normalize framework-level tool failures on wire `tools/call` requests in an
outermost `on_call_tool` middleware (the outer pass also labels the dynamic proxy's inner
call by its target, while in-process and nested calls keep FastMCP exceptions) into the kit
error envelope with stable codes `invalid_arguments`, `unknown_tool`,
`tool_error`, `authorization_error` and `internal_error`, using exception types and explicit
cause chains, sanitized bounded messages/details and redacted kit log lines. Provider-returned
results (including error results and `output_validation_failed`) pass through unchanged;
protocol-level errors (`MCPError`, malformed JSON-RPC/params, HTTP auth rejection) stay
protocol errors — including a service-middleware `MCPError` raised during the proxy's inner
catalog fetch, re-raised from the outer pass — and a missing/disabled/hidden tool stays
`unknown_tool` even when `AuthMiddleware` refuses it ambiguously. This supersedes ADR-0003 in
full while carrying forward its `isError: true` failure-signal rule and provider-code
ownership. The change is additive and ships as patch `0.4.1`, consistent with ADR-0004's
rule that minor bumps mark breaking changes.

## Consequences

Clients can branch on `structuredContent.error.code` across eager/direct, dynamic/direct and
proxied calls on memory, Streamable HTTP and stdio; `invalid_arguments` details are safe but
bounded only by per-field/error caps (up to roughly 5 KB), and normalized framework error
results are built after service middleware unwinds so result-reshaping middleware such as
`ResponseLimitingMiddleware` does not see them (the kit's `output_validation_failed` result
still passes through it). Provider results keep their contract without rewrites; intentional
`ToolError`/`AuthorizationError` text remains bounded, tool-independent safe text while
unexpected exception text is masked, and direct protocol `MCPError` (including FastMCP's
rate limiter) stays a JSON-RPC error while `ErrorHandlingMiddleware` conversions are unwrapped
back to their cause and normalized on wire calls for envelope/redaction; in-process and nested
callers keep the original `MCPError` type. FastMCP's
own server-side tracebacks are unchanged and remain an operational log-filtering concern.
Future changes must preserve the code vocabulary, sanitization, fail-safe fallback, and the
audited FastMCP internals when moving the dependency cap.
