## Scope review: phase 01 (structured error envelopes), diff a90a076..be87373, excluding docs/plans

Lens: scope and composition. I read the code (errors.py, server.py, validation.py), the tests (test_errors.py, test_contract.py, contract_service.py, test_contract_client.py, test_server.py) and the docs. I also checked FastMCP 4.1.3 internals in .venv: AuthMiddleware, ResponseLimitingMiddleware, RateLimitingMiddleware, ErrorHandlingMiddleware, ResponseCachingMiddleware, the search-transform proxy, and `_on_call_tool`. I ran nothing.

Main structural fact behind most findings: the normalizer runs once per middleware-chain invocation, not once per client request. A proxied call runs the chain twice: an outer pass named `call_tool`, then an inner pass for the target, started by `ctx.fastmcp.call_tool(name, arguments)` at `fastmcp/server/transforms/search/base.py:384`. The inner normalizer turns target failures into returned results. The outer normalizer classifies anything raised on the outer pass under the name `call_tool`.

### Major

**M1. R8 parity for R5/R6 service-middleware failures only holds when the middleware fails on the inner (target) pass.**
- Location: `src/mcp_service_kit/errors.py:296` (`tool_name = context.message.name`), `:245-248` (`_internal_message`), `:306-314`; test fixture `tests/contract_service.py` `FrameworkFailingMiddleware` (raises only when `name == "get_pair"` / `"tree"`).
- Requirements: R8 ("each failure case in R1-R2 and R5-R6 … match across … direct/proxied paths"), R5, R6, R2.
- Scenario 1: a service middleware that is not keyed on tool name fails on every call, for example an audit middleware whose backend is down and raises `RuntimeError`.
  - Direct `get_pair` returns `internal_error` with "Tool 'get_pair' failed with an internal error".
  - Proxied `get_pair` fails on the outer pass and returns "Tool 'call_tool' failed with an internal error". `dump(direct) != dump(proxied)`, and the kit's log line names `call_tool`, not the tool.
- Scenario 2: real FastMCP `AuthMiddleware(require_scopes("admin"))` with reader-token. AuthMiddleware also checks the synthetic `call_tool` (`authorization.py:224-245`).
  - Direct `get_person` gives "Authorization failed for tool 'get_person': insufficient scope (required: admin)".
  - Proxied gives the same text naming 'call_tool'.
  - Proxied to a missing tool returns `authorization_error`, because the outer `InsufficientScopeError` is never checked for resolvability. Direct to the same missing tool returns `unknown_tool`. That breaks R2's "including under FastMCP AuthMiddleware … all paths return the same envelope".
- Evidence on test scope: `test_auth_middleware_refusals_follow_visibility_and_scope` checks only `code` for the reader case and has no `dump(...)` equality. `FrameworkFailingMiddleware` never fails the outer pass, so the parity test in `test_service_middleware_failures_are_normalized` and the cross-transport test only cover the narrower case.
- Test that would expose it:
  - Add a middleware that raises for every tool name (including `call_tool`) and assert `dump(direct) == dump(proxied)`.
  - Add `assert dump(through_proxy) == dump(direct)` to the reader case.
  - Add a reader-token proxied call to `no_such_tool` asserting `unknown_tool`.
- Proposed action: name the proxy target in outer-pass envelopes and logs, and resolve the target for the unknown/hidden check. Otherwise, scope R8/CONTRACT parity to failures of the target pass and document that outer-pass failures name `call_tool`.

**M2. A protocol `MCPError` raised by service middleware is re-raised on direct calls but masked as `internal_error` on proxied calls.**
- Location: `errors.py:393-394` (blanket `except MCPError: raise`) combined with FastMCP core `server.py:~1527-1563`. Core wraps any non-capability `MCPError` that escapes a tool body into `ToolError(...) from e`.
- Requirements: R7, R8; CONTRACT.md:185-191 ("The kit's normalizer re-raises `MCPError` unchanged").
- Scenario: a service uses `RateLimitingMiddleware`, which the kit's own docstring recommends at `server.py:169` and README.md:185. It raises `RateLimitError(MCPError, code=-32000)`. README.md:221 notes that proxied calls consume two tokens.
  - When the bucket has one token left, the outer pass consumes it and the inner pass raises `RateLimitError`.
  - The inner normalizer re-raises it, the proxy body propagates it, and the outer core wraps it as `ToolError("Error calling tool 'call_tool': Rate limit exceeded") from RateLimitError`.
  - The outer normalizer finds no known type, and `get_http_status_code` returns None for it, so the client gets `internal_error` "Tool 'call_tool' failed with an internal error".
  - A direct call that is rate-limited gets a JSON-RPC -32000 error.
- Wrong outcomes:
  - Parity breaks.
  - The rate-limit signal is lost. Before 0.4.1 the proxied text at least said "Rate limit exceeded".
  - Per the CONTRACT retry caveat, `internal_error` discourages the retry that a rate limit invites.
- Test that would expose it: a `RateLimitingMiddleware` (capacity tuned so the inner pass trips) on the dynamic fixture. Assert that the proxied failure has the same shape as the direct one (a protocol error), or at least is not `internal_error`.
- Proposed action: decide and document the proxied-path behavior for middleware-raised `MCPError`. Options: map it to a code, or re-raise it from the outer pass when the cause is an `MCPError`.

**M3. Service middleware that converts exceptions into `MCPError` bypasses R5 redaction and every envelope.**
- Location: `errors.py:393-394`, composed with FastMCP `ErrorHandlingMiddleware._transform_error` (`fastmcp/server/middleware/error_handling.py:84-107`; `transform_errors=True` by default).
- Requirements: R5 ("an uncaught exception from a tool, provider or service middleware returns `internal_error` … no exception text"), R1, R2, R9 (redaction rules documented).
- Scenario: a provider adds `ErrorHandlingMiddleware()` in `create_middleware()`, a standard FastMCP middleware. A tool raises `RuntimeError("secret-token=abc123 upstream body raw")`.
  - Core wraps it into a `ToolError`. ErrorHandlingMiddleware (inside the normalizer) turns that into `MCPError(-32603, "Internal error: Error calling tool 'crash': secret-token=abc123 upstream body raw")`.
  - The normalizer re-raises it, and the client gets a JSON-RPC error that contains the secret.
  - Missing arguments become `MCPError(-32602, "Invalid params: …input_value…")`, so no `invalid_arguments` envelope ever reaches the client either.
- This was already the behavior before 0.4.1. Even so, CONTRACT.md's redaction paragraph ("Client-facing framework errors never include tracebacks, credentials, …") and R5 are stated unconditionally, and the Limits section does not mention this bypass. D3 sanctions re-raising `MCPError`, so this is a contract/limits gap at least.
- Test that would expose it: a `ContractServer` subclass whose `create_middleware()` returns `[ErrorHandlingMiddleware()]`. Call `crash` and assert no secret appears and the code is `internal_error`.
- Proposed action: document this in CONTRACT Limits, or narrow the re-raise to protocol-level codes that FastMCP itself treats that way.

**M4. CONTRACT's "framework error results bypass result-reshaping service middleware" is false for proxied calls.**
- Location: docs/CONTRACT.md:333-336; ADR-0006:40-41; `errors.py` combined with `ResponseLimitingMiddleware.on_call_tool` (`response_limiting.py:143-168`).
- Requirements: R8, R9.
- Scenario: `ResponseLimitingMiddleware(max_size=2048)` with the default `tools=None` (all tools). A proxied call has invalid arguments producing many errors, giving an envelope of about 3-5 KB.
  - The inner normalizer returns the envelope as a result, and the proxy hands it to the outer chain.
  - The outer limiter (`_limits_tool("call_tool")` is true) truncates it to plain text, dropping `structuredContent.error.code`.
  - The direct call keeps the full envelope.
  - With small limits even `unknown_tool`/`internal_error` envelopes are truncated on the proxied path only.
- The existing test sets `tools=["get_pair", "tree"]`, which excludes `call_tool`, so it checks the claim only at the narrower scope. It is a Major only because the documented guarantee is unconditional; whether it happens in practice depends on how small the configured limit is.
- Test that would expose it: add a `MiddlewareFailureServer` variant with `ResponseLimitingMiddleware(max_size=10)` and `tools=None`. Call a missing-argument tool proxied and assert `structuredContent.error.code == invalid_arguments` and `dump(proxied) == dump(direct)`.
- Proposed action: fix the docs (state that the proxied path's outer pass can reshape), or protect envelopes on the outer pass.

**M5. Normalization applies at in-process `FastMCP.call_tool` scope, not just client `tools/call`, which is an undocumented behavior change for provider code.**
- Location: `server.py` wiring (middleware runs for every `call_tool(run_middleware=True)`, `fastmcp/server/server.py:1393`); `errors.py:391-396`.
- Requirements: D5, D6 ("additive" patch), R4; CHANGELOG 0.4.1 and README "Upgrading from 0.4" say nothing about this.
- Scenario: a provider tool composes tools with `res = await ctx.fastmcp.call_tool("lookup", {"id": x})`, relying on `ToolError`/`NotFoundError`/`ValidationError` to abort, or uses `pytest.raises(ToolError)` around `await mcp.call_tool(...)`.
  - In 0.4.1 the nested failure comes back as a returned `ToolResult(is_error=True, structured_content={"error": …})`.
  - The provider code continues as if it succeeded. For example, it reads `res.structured_content["result"]` and gets a `KeyError` or uses wrong data.
  - Its tests stop seeing the exception.
- The kit's own proxy depends on this nested normalization. That makes it a deliberate mechanism, but its scope is wider than the plan's stated surface (`tools/call` results).
- Test that would expose it: an in-process `await mcp.call_tool("crash", {})` asserting the behavior that gets documented (raise vs. return).
- Proposed action: document the change in CHANGELOG/Upgrading/CONTRACT, or limit normalization to the request's top-level and proxied passes.

### Nits

- `errors.py:286`: `_is_missing_or_hidden` calls `fastmcp.get_tool(tool_name)` without `version=_requested_version(context.message.meta)`. AuthMiddleware (`authorization.py:224-225`) and the kit's own validator (`validation.py:132-133`) both pass the version. So with AuthMiddleware, a call requesting a nonexistent version returns `authorization_error` ("not found or not authorized"), while without AuthMiddleware the same call returns `unknown_tool`. This is an R2 mismatch; it is a Nit because the trigger needs a version meta plus AuthMiddleware and nothing leaks.
- `errors.py:308-312`: the unknown/hidden check resolves `tool_name` (`call_tool` on the outer pass) but the message names `proxy_target`. Resolvability and naming use different scopes. Part of M1; listed separately because it is a one-line inconsistency.
- `tests/test_contract.py` `test_tool_mcp_error_stays_a_protocol_error`: R7's capability `MCPError` is tested only direct (in-memory, both modes), never proxied or over HTTP/stdio. By the core code it should hold, but it is not tested at the promised path scope.
- `tests/test_errors.py:331-355`: R3's safe 429/timeout wrapper ("when the call runs") is tested only with hand-built chained exceptions in a unit `call_next`. No contract-level test has a tool raise an httpx 429 or timeout through the real FastMCP core on any transport or path.
- `tests/test_contract.py` `test_auth_middleware_refusals_follow_visibility_and_scope`: R2's "direct in eager or dynamic mode … under FastMCP AuthMiddleware" is exercised only in dynamic mode (`token_clients("dynamic", …)`). The eager direct path follows the same code, so the risk is low.
- `errors.py:361-368` plus the proxy path: for a proxied failure on the outer pass, the R5 log line "names the tool" as `call_tool` rather than the target. This is the logging side of M1; it is a Nit because the log is server-side only.

### Checked and found sound at the promised scope
- Message, field, item, error-count and tool-label caps are applied per envelope, and the 20-error cap is applied before the summary message is built.
- The fail-safe paths reset to static constants.
- `_walk_causes` follows only explicit `__cause__` links.
- The eager `proxy_name=None` guard holds.
- The validator stays innermost and the normalizer first (test_server).
- `ResponseCachingMiddleware` never caches `is_error` results, so inner-pass envelopes cannot be cached on the proxied path.
- The cross-transport parity test runs every listed case over memory/HTTP/stdio and both modes and paths, within the limits noted in M1/M4.

Files referenced:
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/errors.py
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/server.py
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/validation.py
- /home/geo/develop/projects/mcp-service-kit/tests/contract_service.py
- /home/geo/develop/projects/mcp-service-kit/tests/test_contract.py
- /home/geo/develop/projects/mcp-service-kit/tests/test_errors.py
- /home/geo/develop/projects/mcp-service-kit/docs/CONTRACT.md
- /home/geo/develop/projects/mcp-service-kit/docs/adrs/0006-framework-failures-use-structured-error-codes.md
- /home/geo/develop/projects/mcp-service-kit/README.md
- /home/geo/develop/projects/mcp-service-kit/CHANGELOG.md
