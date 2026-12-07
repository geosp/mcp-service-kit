# Changelog

## Unreleased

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
