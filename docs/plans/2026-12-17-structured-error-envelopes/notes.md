# Notes · Structured error envelopes for framework tool failures

## Evidence · issue #5 reproduction

On 2026-12-17, `main` at `a90a076` with FastMCP 4.1.3, a throwaway script built a `BaseMCPServer`
with tools `add(a: int, b: int) -> int` and `crash() -> str` raising
`RuntimeError("secret-token=abc123 upstream body raw")`, then called the in-memory client in
eager and dynamic modes. Raw wire results before this plan:

| Case | Wire result |
| --- | --- |
| eager `add` missing `b` | `isError: true`, text has Pydantic `input_value` and errors.pydantic.dev URL, no `structuredContent` |
| eager `add` with `a="x"` | `isError: true`, text has `input_value='x'`, no `structuredContent` |
| eager unknown `nope` | `isError: true`, text `Unknown tool: 'nope'`, no `structuredContent` |
| eager `crash` | `isError: true`, text `Error calling tool 'crash': secret-token=abc123 upstream body raw`, no `structuredContent` |
| dynamic proxied `add` missing `b` | same text-only validation result as eager |
| dynamic proxied unknown `nope` | text `Error calling tool 'call_tool': Unknown tool: 'nope'`, no `structuredContent` |
| dynamic proxied `crash` | same secret in text, no `structuredContent` |

The dynamic-direct path (`tools/call` of a known name not listed by `tools/list`) followed the
same FastMCP core path as eager; the proxy adds an outer `call_tool` middleware pass.

## D1 · Why an outermost middleware

FastMCP 4.1.3 (`fastmcp/server/server.py:1387-1563`, `fastmcp/server/mixins/mcp_operations.py:222-286`):

- `FastMCP.call_tool(run_middleware=True)` builds a `MiddlewareContext` and runs the middleware
  chain; its innermost `call_next` is `self.call_tool(..., run_middleware=False)`.
- The core resolves the tool through `get_tool()`, which filters disabled and auth-hidden tools
  to `None`, so it raises `NotFoundError` for missing/disabled/hidden tools in 4.1.3 (the
  middleware also handles `DisabledError` for completeness); invalid arguments raise
  `ValidationError`. Unexpected exceptions are logged and converted to `ToolError("Error calling
  tool ...: <detail>")`; no structured result is constructed.
- `_on_call_tool` is outside the middleware chain; it catches `DisabledError`/`NotFoundError`
  and `FastMCPError` and returns text-only `CallToolResult(is_error=True)` results, and unwraps
  `InputRequiredToolResult` or raises protocol `MCPError` for unsupported eras.
- The Dynamic proxy (`fastmcp/server/transforms/search/base.py:364-386`) raises
  `NotFoundError` for unknown catalog targets and `ValueError` for reserved synthetic names,
  then calls `ctx.fastmcp.call_tool(name, arguments)` which runs the middleware chain for the
  real tool.

So an `on_call_tool` middleware that catches exceptions from `call_next` sits between the core
exception behavior and `_on_call_tool`'s text fallback. Middleware list order is
outermost-first (`fastmcp/server/server.py:603`, `docs/ARCHITECTURE.md:110-116`): placing the
normalizer first makes it wrap the service middleware and core together, so exceptions raised by
service middleware are caught too. The existing `OutputValidationMiddleware` remains last
(innermost), so typed results are still checked before service middleware reshapes them.

Rejected alternatives:

- Override `FastMCP.call_tool` or `_on_call_tool`: relies on FastMCP internals already capped
  and tested; service middleware would still need wrapping and dynamic proxy would need
  special handling.
- Wrap every registered tool: would miss service middleware failures and transformed/mounted
  tools.
- A separate tool wrapper raised in `register_mcp_tools`: same misses and changes service
  registration semantics.

## D2 · Envelope shape and bounds

Existing `validation.py` returns:

```json
{"error": {"code": "output_validation_failed", "message": "...", "details": {"structured_content": ...}}}
```

New results use the same `{"error": {"code", "message", "details"?}}` shape; `message` is
repeated as the text content block and capped at `MAX_MESSAGE_LENGTH` (500 characters). The
shared helper in `errors.py` builds it; `validation.py` re-exports the existing constant and
helper names for compatibility.

Rejected: different top-level keys per code, or a success-shaped object in `structuredContent`
(the issue explicitly warns against wrapping object content or validating error envelopes
against a success-only schema).

## D3 · Classification matrix

| Raised value | Cause chain | Code | Client message |
| --- | --- | --- | --- |
| `mcp.shared.exceptions.MCPError` | any | re-raised unchanged | protocol error |
| FastMCP `ValidationError` | optional Pydantic error | `invalid_arguments` | safe validation summary (no inputs) |
| FastMCP `NotFoundError` or `DisabledError` | — | `unknown_tool` | `Unknown tool: ...` bounded |
| `ToolError` wrapping `NotFoundError`/`DisabledError` | proxy/core wrapper | `unknown_tool` | same bounded unknown message |
| `ToolError` wrapping FastMCP `ValidationError` | wrapper | `invalid_arguments` | same safe validation summary |
| `ToolError` with no cause | none | `tool_error` | provider message bounded |
| `ToolError` whose cause is an HTTP 429 or timeout detected by FastMCP's `get_http_status_code`/`is_timeout_error` utilities | safe FastMCP wrapper | `tool_error` | FastMCP's fixed safe retry message |
| `AuthorizationError` / `InsufficientScopeError` | resolvable tool | `authorization_error` | safe bounded message |
| `AuthorizationError` from `AuthMiddleware` for a tool that does not resolve | missing/disabled/hidden tool | `unknown_tool` | same bounded unknown message |
| `ToolError` with any other cause (`RuntimeError`, `_ToolBodyError`, arbitrary `MCPError`, ...) | non-empty | `internal_error` | generic safe message |
| Any other `Exception` | any | `internal_error` | generic safe message |

A tool-raised `MCPError` other than `MISSING_REQUIRED_CLIENT_CAPABILITY` is converted by core
into a chained `ToolError`; it therefore classifies as `internal_error` and is not a protocol
error. Only an `MCPError` that reaches the middleware directly is re-raised, which covers
FastMCP's missing-client-capability protocol path and the era check in `_on_call_tool`.

Synthetic proxy targets arrive as `ToolError` whose cause is `ValueError("'<name>' targets a
synthetic search tool ...")`; when the call is the dynamic proxy (`proxy_name="call_tool"`) and
the target argument is one of `discovery.RESERVED_TOOL_NAMES` (`search_tools`, `call_tool`),
they are classified only after the known exception types, so malformed proxy arguments,
authorization failures and unrelated middleware exceptions keep their own codes. The synthetic
details use `type: "custom_error"`. The proxy name is `None` in eager mode, so a real eager
service tool named `call_tool` that raises a `ValueError` cannot be misclassified.
`get_instructions` is a real pinned tool and is not in `RESERVED_TOOL_NAMES`.

`AuthMiddleware` refusals follow R2/R6: a tool the caller cannot resolve
(missing, disabled or hidden, including FastMCP `AuthMiddleware`'s deliberately ambiguous
`AuthorizationError`) stays `unknown_tool`; an authorization denial for a resolvable tool is
`authorization_error`. The classifier asks the server whether the tool resolves, only on an
authorization-error path, and falls back to `authorization_error` without a server context.
Cause chains follow explicit `__cause__` links only, because FastMCP wraps its own errors with
`raise ... from ...`; an implicit `__context__` must not reclassify a provider's unchained
`ToolError`. The safe 429/timeout wrapper check inspects the immediate explicit cause, the shape
FastMCP raises; nested wrappers are masked as `internal_error`.

Every normalization failure is itself caught: classification, detail extraction, envelope
construction and logging run under a `try/except Exception` that falls back to a static generic
`internal_error` envelope without calling the helpers that may have failed.
`asyncio.CancelledError` is a `BaseException` and is not caught.

## D4 · Sanitized details and logging

Among the new normalized codes, only `invalid_arguments` carries details. The middleware walks
the cause chain for FastMCP `ValidationError` and its Pydantic cause, then builds details from
each Pydantic error without copying raw input:

```json
{"tool": "add", "errors": [{"field": "b", "type": "missing_argument", "message": "Missing required argument"}]}
```

- `field` is only the top-level parameter name (`loc[0]`), capped at 64 characters, so
  user-supplied mapping keys nested in args are never copied.
- `type` is the Pydantic error type code (safe input-derived-free code) or `custom_error`;
  no raw `input_value`. Missing arguments are Pydantic `type: "missing"` or
  `"missing_argument"` depending on the validation model; both map to the safe message
  "Missing required argument".
- `message` is a kit-owned safe label per common type (or `Invalid value` for unknown/custom
  types), never Pydantic's `msg` for custom validators, which can embed the input. It is capped
  at 200 characters; at most 20 errors are kept; the overall message is capped at 500.
- `include_url=False` and `include_input=False` are passed to Pydantic's `errors()`; custom
  validator error text is discarded.

The middleware logs one line containing tool name, code and up to five exception class names
(and cause class names), never `str(exception)`, arguments or a traceback. FastMCP's own core logging
(`server.py:1547` etc.) still records its diagnostics server-side; that is unchanged framework
behavior and is documented as a residual risk in CONTRACT limits.

## D5 · Pass-through behavior

The middleware only handles exceptions raised by `await call_next(context)`. A returned value
(including `ToolResult(is_error=True)`, provider text-only errors, `InputRequiredToolResult`,
task acknowledgements, and plain success results with object `structuredContent`) is returned
untouched. `OutputValidationMiddleware` already skips `is_error` results, so error envelopes are
never checked against a success-only `outputSchema`.

## D6 · Compatibility and release

- Error `content` text changes for framework failures (fewer raw details); `CONTRACT.md`
  already says text is not part of the contract and must not be parsed.
- `isError` stays true for all these failures; new `structuredContent.error.code` is additive.
- Existing provider codes (for example `quota_exceeded`) and `output_validation_failed` keep
  their exact structure.
- Because the change is additive and ADR-0004 reserves minor bumps for breaking changes,
  prepare a `0.4.1` patch release entry and an "Upgrading from 0.4" section; no breaking version
  signal is needed. Clients still tolerate an absent code during rollout until provider servers
  upgrade. Record the FastMCP exception classes and `get_http_status_code`/`is_timeout_error`
  utilities in ADR-0006 and `pyproject.toml`; never edit ADR-0005.

## Verification plan

- Baseline: 200 passed, 1 skipped; `uv run ruff check` clean (run before changes).
- Reproduction script recorded above before implementation.
- Unit tests for middleware classification, sanitized details, 500-character cap, numeric detail
  caps, logging redaction, fail-safe fallback, pass-throughs, safe FastMCP 429/timeout wrappers
  and `MCPError` re-raise.
- Contract tests on the existing module-scoped fixture (in-memory, ASGI Streamable HTTP, real
  stdio subprocess; eager and dynamic; direct and proxied) for R1-R6 and R8.
- Raw protocol tests for malformed JSON-RPC/params and auth handling for R7.
- Client recipe tests for the new codes in both modes/transports for R8-R9.
- Full suite: `uv run pytest`, `uv run ruff check`, wheel build check (`uv build` plus import
  without `[redis]`), and if available max-deps check in a scratch environment.

## Impl review round 2 amendments

- Normalization is scoped to wire `tools/call` requests at the outer pass. Direct in-process
  `FastMCP.call_tool()` and nested provider/middleware calls keep FastMCP's exception behavior.
  The proxy's inner pass is not normalized; its errors propagate to the outer pass, which names
  the proxy target effectively so direct/proxied envelopes and log lines match.
- Classification handles `AuthMiddleware` refusals by re-checking resolution with
  `_requested_version(context.message.meta)`, so a missing version stays `unknown_tool`. Tool
  authorization messages are canonical and tool-independent (`Authorization failed` or
  `Insufficient scope: Required: ...`), and `unknown_tool` is the fixed `Unknown tool` with no
  name echo.
- Unexpected top-level argument keys (`unexpected_keyword_argument`) are client input and are
  omitted from `field` and the message; hundreds of nested mapping keys remain omitted.
- Service-middleware `MCPError`s on the proxy inner pass or its `tools/list` catalog fetch are
  recorded via a request-scoped ContextVar and the original `MCPError` is re-raised at the outer
  pass. FastMCP `ErrorHandlingMiddleware` plain `MCPError` conversions with a non-`MCPError`
  cause are unwrapped back to that cause and normalized on wire calls so missing arguments
  remain `invalid_arguments` and unexpected failures remain redacted `internal_error`.
  In-process and nested callers keep the original `MCPError` exception type that
  `ErrorHandlingMiddleware` raises; only wire normalization (or the proxy outer pass via the
  transformed-error tracking map) uses the underlying cause.
- Because framework exceptions are normalized at the outer pass after service middleware
  unwinds, normalized envelopes bypass `ResponseLimitingMiddleware` for both direct and proxied
  calls; `output_validation_failed` is still produced innermost and passes through service
  middleware. `MCPError` is re-raised unchanged for direct protocol errors.
- CONTRACT restores the `output_validation_failed` guidance and adds task-failure, transformed
  tool, visibility-race and protocol-`MCPError` limits. ADR-0006 supersedes ADR-0003 in full and
  carries forward its `isError`/provider-code rules. README pins stay on released v0.4.0.
