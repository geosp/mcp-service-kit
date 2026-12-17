## Failure-lens review: phase 01, structured error envelopes (a90a076..be87373)

**Scope.** The diff has no long-running unit: no workflow, batch loop, queue consumer or persisted state. The only runtime unit is `ErrorNormalizationMiddleware.on_call_tool`, which runs once per request (`src/mcp_service_kit/errors.py:386-429`). It holds no mutable state; the only instance field is `_proxy_name` (errors.py:383-384). `create_mcp_app()` builds a new instance per app (`src/mcp_service_kit/server.py:248-253`).

So most of the lens questions have empty answers:
- Nothing is saved before or after a call, so there is no partly applied kit write.
- No key or id is reused across runs.
- Overlapping requests share no state.

The real failure surface is narrower: what a client is told when a tool, or a service middleware, dies partway, and whether that code steers a retry correctly. I traced the await sequence:

1. `call_next` runs, then the FastMCP core wraps any exception (fastmcp `server/server.py:1496-1562`).
2. On an exception, `_classify` runs. It may await `fastmcp.get_tool` (errors.py:286).
3. `_log_failure` runs.
4. `error_result` builds the envelope.

For the proxied path, `call_tool` calls `ctx.fastmcp.call_tool(name, arguments)` with `run_middleware=True` (fastmcp `transforms/search/base.py:386`, `server.py:1387-1393`). The whole chain therefore runs a second time inside, and the inner normalizer handles failures of the target tool.

The failure lens itself found no Blocker. One Major falls outside the lens but breaks R2, and I reproduced it.

### Major

**M1. A missing tool version under `AuthMiddleware` gets `authorization_error` instead of `unknown_tool`** (R2, plus the R2/R6 decision-log clarification)
- **Location:** `src/mcp_service_kit/errors.py:286`, which is `return await fastmcp.get_tool(tool_name) is None`.
- **Cause:** this re-check drops the requested version. `AuthMiddleware` resolves with `get_tool(tool_name, version=_requested_version(meta))` (fastmcp `server/middleware/authorization.py:228-234`). The kit's own validator passes the version (`src/mcp_service_kit/validation.py:132`).
- **Scenario:** a tool is registered with `version="1.0"` and the client calls `version="2.0"`.
  - With `AuthMiddleware`, its lookup returns None and it raises the vague "not found or not authorized" refusal. The kit's re-check without a version finds 1.0, so the call is classified as a denial for a resolvable tool.
  - I reproduced this with an in-memory script:
    - with `AuthMiddleware(auth=lambda ctx: True)`: `{'code': 'authorization_error', 'message': "Authorization failed for tool 'v': not found or not authorized"}`
    - without it: `{'code': 'unknown_tool', 'message': "Unknown tool: 'v'"}`
- **Wrong outcome:** the same missing target gets different codes depending on service middleware. R2 says a missing tool is `unknown_tool` "including when authorization middleware refuses it ambiguously". Retry impact: a client that treats `authorization_error` as "refresh credentials and retry" will loop.
- **Fix:** pass `version=_requested_version(context.message.meta)` in `_is_missing_or_hidden`.
- **Test that exposes it:** call a versioned tool with a version that doesn't exist, with and without `AuthMiddleware`, and assert both return `unknown_tool`.
- **Likelihood:** only providers that use tool versions together with `AuthMiddleware` hit this.

### Nits

- **N1. Tool `timeout=` expiry becomes `internal_error`** (errors.py:343-350; R3, D3, R9). FastMCP's per-tool timeout raises `MCPError(-32000, "Tool 'x' execution timed out after Ns") from None` (fastmcp `tools/function_tool.py:475-497`). The core then wraps it as `ToolError(...) from MCPError` (server.py:1561-1562). I reproduced the result: `{'code': 'internal_error', 'message': "Tool 'slow' failed with an internal error"}`, after the body was cancelled partway through.
  - For a sync tool in a worker thread, the body finishes, and so do all its side effects. The result is then rejected as timed out (function_tool.py:479-482). The client still gets `internal_error`.
  - This matches D3's "upstream timeout" wording, so it is consistent with the plan. But it is no longer possible to tell a timeout apart from a crash. CONTRACT.md:186-187 still lists "a timeout" among JSON-RPC errors, which a reader can take to include tool `timeout=`.
  - No test pins this case. Suggest stating in the Errors table and the Retry caveat that a tool `timeout=` expiry is `internal_error` and may have partly or fully applied.
- **N2. A tool body raising `NotFoundError` after side effects becomes `unknown_tool` naming a tool that exists** (errors.py:303-305; R2). Confirmed: a `lookup` tool appended to a side-effect list, then raised `NotFoundError`, and the client got `{'code': 'unknown_tool', 'message': "Unknown tool: 'lookup'"}`. FastMCP re-raises it unwrapped. `fastmcp.exceptions.NotFoundError` is a plain `Exception`, not a `FastMCPError` (exceptions.py:70), so it falls through to the core's generic wrapping. The Retry caveat at CONTRACT.md:237-242 documents this, so it is recorded only for completeness.
- **N3. Task-augmented (`task=True`) background failures are outside the normalizer and not documented as such** (R5, R9). The normalizer only sees the acknowledgement returned at submission (fastmcp server.py:712-713). A background body that dies partway reports its failure through the tasks API, not `tools/call`: no code, and possibly raw exception text. I could not verify this because docket is not installed in the venv. CONTRACT.md:311-313 says task results aren't validated, but the Errors section doesn't say task failures carry no envelope.
- **N4. Service middleware that raises `MCPError` bypasses the envelope** (errors.py:393-394; R1, R2, R5, R7, D3).
  - The README recommends `RateLimitingMiddleware` for `create_middleware()` (README.md:185). It raises `RateLimitError(MCPError)` (rate_limiting.py:18,192,199), which the normalizer re-raises as a JSON-RPC error. That is a retryable refusal with no code, and CONTRACT.md:185-191 does not list it.
  - FastMCP's `ErrorHandlingMiddleware` used as service middleware turns every tool exception into `MCPError(message=f"...: {error!s}")` (error_handling.py:93-107). That disables R1/R2/R5 normalization and forwards the raw exception text.
  - This follows D3 ("MCPError re-raised"), but CONTRACT should warn about it.
- **N5. Proxied failures are now returned results to the outer service middleware** (server.py:1456-1467 together with base.py:386; R8). Before 0.4.1, a target's exception propagated through the outer chain around `call_tool`. Now the inner normalizer turns it into a returned `isError` result.
  - Example effect: a `ResponseLimitingMiddleware(tools=None)` with a `max_size` below the envelope size would rebuild a proxied error as text only and drop `structuredContent` (response_limiting.py:161-169). A direct call keeps its envelope. This needs an unrealistically small limit, since the worst-case envelope is about 6.5 KB.
  - `ResponseCachingMiddleware` is not affected because it never caches `is_error` results (caching.py:503-504).
- **N6. Time-of-check gap between the two auth lookups** (errors.py:309). `AuthMiddleware`'s `get_tool` and the kit's re-check are separate awaits. If a runtime enable/disable or a mounted upstream catalog change lands between them, one refusal can flip between `unknown_tool` and `authorization_error`. The message stays vague, so nothing leaks. The window is low-probability.

### Verified fine for this lens
- **Cancellation propagates.** Only `Exception` is caught (errors.py:395), so `CancelledError` and `KeyboardInterrupt` pass through. `tests/test_errors.py:446-456` covers this.
- **Classification and logging fail safe.** Fallbacks are at errors.py:403-429, tested at `tests/test_errors.py:397-428`. A logging failure intentionally downgrades a correct code to `internal_error`, as R5 specifies.
- **The cause walk is cycle-safe** (errors.py:128-133).
- **Kit logging is single and redacted.** Proxied failures are logged once, by the inner normalizer. The log line carries no `exc_info` (errors.py:361-368).
- **Errors raised after side effects are documented.** A service middleware that raises after `call_next` returns gives `internal_error` after the tool already ran (reproduced). The Retry caveat covers this.
- **Continuation state stays a protocol error.** Unsealing SEP-2322 `request_state` happens at the wire before any handler (fastmcp low_level.py:487-501), so stale or foreign continuation state never reaches the normalizer.

I verified behaviour with read-only, in-memory Python run from stdin with `-B -I`; nothing was written.
