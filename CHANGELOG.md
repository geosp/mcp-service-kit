# Changelog

## 0.4.1

### Added

- **Structured framework error envelopes.** Framework-level tool failures now return
  `isError: true` with `structuredContent.error.code` in `invalid_arguments`,
  `unknown_tool`, `internal_error`, `tool_error` or `authorization_error`, a safe bounded
  message, and sanitized details for invalid arguments. Eager-direct, dynamic-direct and
  dynamic-proxied calls over stdio and Streamable HTTP return the same envelope. Provider
  error results and `output_validation_failed` keep their exact codes and structured
  content; protocol-level errors (`MCPError`, malformed JSON-RPC/params, HTTP auth
  rejection) remain protocol errors.
- Client-facing framework errors no longer echo raw input values, Pydantic URLs, tracebacks,
  upstream bodies or exception text. The kit's own log line records tool name, code and
  exception class names; FastMCP's server-side traceback logging is unchanged.

### Changed

- Normalization applies to wire `tools/call` requests and the dynamic proxy's outer pass;
  direct in-process `FastMCP.call_tool()` and nested provider/middleware calls keep
  FastMCP's exception behavior. Proxied framework failures now use the proxy target's name,
  match direct messages/envelopes, and re-raise service-middleware `MCPError`s (for example
  `RateLimitingMiddleware`) as the original protocol error. A plain `MCPError` with a
  non-`MCPError` explicit cause (FastMCP `ErrorHandlingMiddleware` conversion) is unwrapped
  back to that cause and normalized on wire calls so the envelope and redaction still apply;
  in-process and nested callers keep the original `MCPError` exception type. On proxy inner
  passes, `ErrorHandlingMiddleware` failures are tracked back to their cause for the outer
  wire envelope without changing the exception type seen by nested callers.
- `unknown_tool` content text is the fixed `Unknown tool` (it no longer echoes the requested
  name), `invalid_arguments` omits unexpected top-level argument keys from details/message,
  and authorization messages are tool-independent with bounded required scopes. A direct
  protocol `MCPError` (including `RateLimitingMiddleware`) remains a JSON-RPC error.
- Error text for framework failures is now a bounded safe message; it was never part of the
  contract, so clients should branch on `isError` and `error.code`. `docs/CONTRACT.md` adds
  the error-code table, retry caveat, redaction rules and migration from 0.4. No breaking
  contract change: release `0.4.1` is additive (publish kit, upgrade providers, then adopt
  client codes; no cache flush or data migration).

## 0.4.0

### Breaking

- **Malformed typed output is now an error result.** A tool that declares an
  `outputSchema` has every plain successful result validated on the server against that
  schema, in both discovery modes, innermost (before service middleware reshapes it). A
  result missing its `structuredContent` or breaking the schema arrives as `isError: true`
  with `structuredContent.error.code == "output_validation_failed"` and the original
  payload in `error.details` — never as a success. Eager-mode MCP SDK clients now get that
  error result instead of a client-side `RuntimeError`. Run a provider's tests against the
  release candidate with the FastMCP client in eager mode to find its failing tools, fix
  the schema rather than removing it, and clear response caches filled under 0.3. Task
  results and calls dispatched by hashed names are not validated; validation time is
  outside the tool timeout. See the migration section of `docs/CONTRACT.md`.
- **The `fastmcp` dependency is capped `>=4.1.3,<4.3`.** Exact-name search and the
  validator rely on FastMCP internals (`_search`, its result types, `_requested_version`);
  4.1.3 is audited and 4.2.8 passes the full suite, and CI tests the highest allowed
  versions. Each new FastMCP minor needs the same check and a kit release before the cap
  rises.

### Added

- **Exact-name search.** A `search_tools` query that equals a tool's name (trimmed,
  case-sensitive) returns that tool first, BM25 results without it after. Names BM25
  cannot match at all (every token shorter than two characters, such as `q`) become
  findable; a hidden tool stays hidden because the lookup only sees the caller's catalog.
- **`docs/CONTRACT.md`**: the tool contract for providers and programmatic clients — the
  wire contract in both discovery modes and on both transports, authoring typed tools, the
  client recipe, error semantics (`isError` and `error.code`, never text), visibility and
  the stdio trust model, the versioning policy, the supported FastMCP range, and its
  limits.
- **`translate_text` in the translation example is typed**: it returns the
  `TranslateResponse` model instead of a plain dict, so the example advertises an
  `outputSchema` naming every field (with the confidence bounds) like a real provider tool.
- **`examples/contract_client.py`**: a tested programmatic client — it detects the
  discovery mode, finds a tool by exact name, calls it (proxied or direct) and validates
  `structuredContent` with `jsonschema`, branching on `isError` and the error code only.
  `tests/test_contract_client.py` runs it against the example over in-memory, Streamable
  HTTP and stdio in both modes.

## 0.3.0

### Breaking

- **Servers advertise a discovery interface by default.** With the new default
  `MCP_TOOL_DISCOVERY=dynamic`, clients no longer see the full tool catalog or the detailed
  `instructions` at initialization. They see `search_tools` and `call_tool` — FastMCP's
  search transform handles discovery and dispatch — plus `get_instructions` when the server
  has `instructions`, which returns them on request. Tool handlers and `register_mcp_tools()`
  are unchanged, and a proxied `call_tool` returns exactly what a direct call returns.
  Integrations that call tools from the advertised list directly, clients with per-tool
  approval policies, and services whose instructions carry safety or workflow rules should
  set `MCP_TOOL_DISCOVERY=eager` (the 0.2 behavior) or adapt. A proxied call runs the
  middleware chain twice (`call_tool`, then the real tool), which halves the effective rate
  limit of counting middleware; see the README. Startup now fails with `ValueError` if a
  registered service tool is named `search_tools`, `call_tool` or `get_instructions`,
  including `auth=`-restricted, app-only and tag-disabled tools (mounted servers are
  checked as they advertise their tools).

### Added

- `BaseServerConfig.tool_discovery` (`MCP_TOOL_DISCOVERY`, CLI `--tool-discovery`, default
  `dynamic`) and `tool_search_max_results` (`MCP_TOOL_SEARCH_MAX_RESULTS`, CLI
  `--tool-search-max-results`, default **5**). Note: issue #1's spec table said the default
  would be 3; 5 (FastMCP's own default) was chosen deliberately for better BM25 recall on
  vague queries.
- `BaseMCPServer.bootstrap_instructions()` hook: short guidance sent in the initialize
  response in dynamic mode; defaults to text derived from the service description and the
  available operations.
- `scripts/benchmark_discovery.py`: eager-vs-dynamic initial payload sizes for a large
  catalog (development aid, not run in CI).

## 0.2.1

### Fixed

- `MCP_TRANSPORT` now selects the transport when `--mode` isn't passed, as the README
  documents. Before, the CLI's `--mode` default (`stdio`) always overwrote it. `--mode`
  still takes precedence, and the default is still stdio when neither is set. If
  `MCP_TRANSPORT=http` is set in the environment or a `.env` file, a launch without
  `--mode` now starts HTTP; pass `--mode stdio` to force stdio.

## 0.2.0

### Breaking

- **HTTP fails closed when there is no auth provider.** If the transport is `http`, auth is
  enabled (the default) and `create_auth_provider()` returns `None` (also the default),
  the server now refuses to start instead of serving every tool without authentication.
  `create_mcp_app()` and `create_asgi_app()` raise `ValueError`; `run()` logs
  `Configuration error: ...` and exits with code 1. To serve without auth, return an
  `AuthProvider` or pass `--no-auth` (`MCP_AUTH_ENABLED=false`). stdio is unaffected.

### Added

- `BaseMCPServer.http_endpoint_url()` returns the URL of the MCP endpoint, built from the
  configured host and port and FastMCP's streamable HTTP path.

### Fixed

- The startup log, the CLI help and the docs now give the endpoint as `/mcp`, the path
  FastMCP actually serves. They used to say `/mcp/` with a trailing slash, which only
  answers with a 307 redirect.
- `--no-auth` logs a single warning instead of two.
