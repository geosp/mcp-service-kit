# mcp-service-kit

A small library for building [FastMCP](https://gofastmcp.com) servers. Subclass two
base classes and you get:

- stdio and HTTP (streamable HTTP) transports
- a standard CLI: `--mode stdio|http`, `--host`, `--port`, `--no-auth`, `--log-level`
- configuration from environment variables and `.env`, via pydantic-settings
- progressive tool discovery by default: clients find tools through `search_tools` and
  run them through `call_tool`, instead of receiving the whole catalog (see below)
- a validated tool contract: a typed tool's output is checked against its own
  `outputSchema` on the server, and a `search_tools` query that is exactly a tool's name
  returns it first (see [Tool contracts](#tool-contracts))
- hooks for an HTTP auth provider and FastMCP middleware
- an optional Redis-backed key-value store (`[redis]` extra)

It has no REST API and no built-in identity provider.

For how the pieces fit together, with diagrams, see [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Install

The package isn't on PyPI yet. Install a tagged release straight from GitHub
(see [Releases](https://github.com/geosp/mcp-service-kit/releases) for available versions):

```bash
# core
pip install "mcp-service-kit @ git+https://github.com/geosp/mcp-service-kit@v0.4.0"
# with create_redis_store()
pip install "mcp-service-kit[redis] @ git+https://github.com/geosp/mcp-service-kit@v0.4.0"

# with uv (records the exact commit in uv.lock)
uv add "mcp-service-kit[redis] @ git+https://github.com/geosp/mcp-service-kit" --tag v0.4.0
```

To depend on it from another project, pin the tag in `pyproject.toml`:

```toml
dependencies = [
    "mcp-service-kit[redis] @ git+https://github.com/geosp/mcp-service-kit@v0.4.0",
]
```

Each GitHub Release also has the built wheel attached, if you'd rather install a file.

Requires Python 3.11+ and FastMCP 4.1.3 through 4.2.x (`fastmcp>=4.1.3,<4.3`; the kit
relies on FastMCP internals for exact-name search, output validation and framework error normalization, so versions
beyond the cap are untested — see [docs/CONTRACT.md](docs/CONTRACT.md)).

### Upgrading from 0.4

- **Added (no breaking change):** framework-level tool failures now return
  `isError: true` with a structured envelope, `structuredContent.error.code` being
  `invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error` or
  `authorization_error` (see [docs/CONTRACT.md](docs/CONTRACT.md#errors)). Provider
  error results and `output_validation_failed` keep their existing codes and structured
  content; protocol-level failures stay JSON-RPC/HTTP errors. Messages are bounded and
  sanitized (no raw input values, unexpected argument keys, tracebacks or internal exception
  text; explicit safe provider `ToolError`/`AuthorizationError` text stays bounded provider
  text); error text was never part of the contract, so branch on `isError` and `error.code`.
  Normalization applies to wire `tools/call` results: direct in-process
  `FastMCP.call_tool()` and nested provider composition keep FastMCP's exceptions.
  A direct protocol `MCPError` stays a JSON-RPC error (including FastMCP's rate limiter);
  `ErrorHandlingMiddleware` conversions are unwrapped and normalized on wire calls, while
  in-process/nested callers keep the original `MCPError` type. Clients should keep tolerating an absent code until every
  provider server they call is on 0.4.1+. Release order: kit
  `0.4.1`, then provider servers, then clients. No cache flush or data migration is needed.

### Upgrading from 0.3

- **Breaking:** a typed tool's result that breaks its own `outputSchema` is now an error
  result (`isError: true`, `error.code` `output_validation_failed`) in both discovery
  modes. Eager-mode MCP SDK clients receive that error result instead of a client-side
  `RuntimeError`. Before upgrading a server, run its tests against the release candidate
  with the FastMCP client in eager mode, fix any schema that fails (don't remove it), and
  clear response caches filled under 0.3. See the migration section of
  [docs/CONTRACT.md](docs/CONTRACT.md).
- **Breaking:** the `fastmcp` dependency is now capped below 4.3 (see above).
- Added: exact-name search returns that tool first, `docs/CONTRACT.md` defines the
  contract, and `examples/contract_client.py` is a tested programmatic client recipe.

### Upgrading from 0.2

- **Breaking:** servers now advertise the [progressive tool discovery
  interface](#progressive-tool-discovery) by default, so the client-visible tool list
  changes. To keep the 0.2 behavior, set `MCP_TOOL_DISCOVERY=eager`. Otherwise upgrade,
  rebuild, and let clients discover tools through `search_tools`.
- Detailed `instructions` are no longer sent at initialization. The model gets them only
  if it calls `get_instructions`. Services whose instructions carry safety or workflow
  rules must override `bootstrap_instructions()` (or use eager).
- Services with per-tool client approval policies or rate-limit middleware should review
  the two caveats in [Progressive tool discovery](#progressive-tool-discovery).

### Upgrading from 0.1

- HTTP servers whose `create_auth_provider()` returns `None` now refuse to start. Return
  an auth provider, or add `--no-auth` (`MCP_AUTH_ENABLED=false`) to the HTTP launch
  command to keep serving without auth.
- The MCP endpoint is `/mcp`, with no trailing slash. The server always served `/mcp`; only
  the logs and docs were wrong. Point clients and gateways at `/mcp` to avoid a 307 redirect.

See [CHANGELOG.md](CHANGELOG.md).

## Quickstart

```python
# my_server.py
from fastmcp import FastMCP

from mcp_service_kit import BaseMCPServer, BaseServerConfig, BaseService, create_main_with_modes


class GreetingService(BaseService):
    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "greeting"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool()
        def greet(name: str) -> str:
            """Greet someone by name"""
            return f"Hello, {name}!"


class GreetingServer(BaseMCPServer):
    service_title = "Greeting MCP Server"
    service_description = "Says hello"
    service_version = "0.1.0"


main = create_main_with_modes(
    GreetingServer,
    service_factory=lambda config: GreetingService(),
    config_factory=BaseServerConfig,
    service_name="greeting-server",
)

if __name__ == "__main__":
    main()
```

```bash
python my_server.py --mode stdio                       # for local MCP clients
python my_server.py --mode http --port 3000 --no-auth  # local use only: serves http://localhost:3000/mcp
```

`GreetingServer` has no auth provider, so over HTTP it needs `--no-auth`. Without it the
server refuses to start (see [Authentication](#authentication)).

To debug interactively, run `npx @modelcontextprotocol/inspector` and point it at either transport.

`config_factory` can return a `BaseServerConfig` or your own config object with a
`server: BaseServerConfig` field. In the second case the whole object goes to
`service_factory` and `config.server` goes to the server. See
[examples/translation](examples/translation/config.py).

## Configuration

Config classes are pydantic-settings models. Instantiating one reads its variables, so
`BaseServerConfig()` reads the ones below. The CLI flags set them, and the flags take
precedence over `.env`. Pass `_env_prefix="APP_"` to read a different prefix.

| Variable                        | CLI flag                   | Default   |
|---------------------------------|----------------------------|-----------|
| `MCP_TRANSPORT`                 | `--mode`                   | `stdio`   |
| `MCP_HOST`                      | `--host`                   | `0.0.0.0` |
| `MCP_PORT`                      | `--port`                   | `3000`    |
| `MCP_AUTH_ENABLED`              | `--no-auth`                | `true`    |
| `MCP_TOOL_DISCOVERY`            | `--tool-discovery`         | `dynamic` |
| `MCP_TOOL_SEARCH_MAX_RESULTS`   | `--tool-search-max-results` | `5`       |

A flag that isn't passed leaves its variable alone, so you can set everything, including the
transport, through the environment alone, for example in a container's `env:` section.

Logs go to stderr so they never mix with the stdio protocol stream.

For your own settings, subclass `pydantic_settings.BaseSettings` and combine the sections in
one model. See [examples/translation/config.py](examples/translation/config.py).

## Server hooks

Besides the three required properties, `BaseMCPServer` has optional overrides:

| Override                 | Default | Purpose                                                    |
|--------------------------|---------|------------------------------------------------------------|
| `instructions`           | `None`  | Detailed guidance for using your tools; in dynamic mode fetched via `get_instructions`, in eager mode sent on connect |
| `bootstrap_instructions()` | `None`  | Short guidance sent on connect in dynamic mode; defaults to derived text, override to keep safety/workflow rules visible without `get_instructions` |
| `create_middleware()`    | `[]`    | FastMCP middleware, e.g. `ResponseCachingMiddleware`, `RateLimitingMiddleware` |
| `create_auth_provider()` | `None`  | Auth for HTTP transport (see below)                        |
| `validate_configuration()` | no-op | Extra startup checks; raise `ValueError` to abort        |

`service_version` is reported to clients as the server version.

## Progressive tool discovery

By default (`MCP_TOOL_DISCOVERY=dynamic`) a kit-built server does **not** advertise its
full tool list. Clients see a small discovery interface — `search_tools` and `call_tool`
(plus `get_instructions` when the server has detailed `instructions`) — and find tools on
demand. FastMCP's native BM25 search transform does the discovery and dispatch; the kit
only adds the `get_instructions` tool, the bootstrap text and a startup collision check.
No changes are needed in a service's tool handlers or `register_mcp_tools()`, and both
transports get discovery because it is applied in `create_mcp_app()`. The model's path is
`search_tools(query)` → `call_tool(name, arguments)`; proxied calls return exactly what a
direct call returns, including structured content and elicitation round trips. Since 0.4.0
the typed results behind both paths are first validated on the server against the tool's
own `outputSchema`, so a malformed output reaches the client as an error result (see
[Tool contracts](#tool-contracts)).

Detailed `instructions` are not sent at initialization in dynamic mode; a client that
calls `get_instructions` receives them. Override `bootstrap_instructions()` to keep
essential workflow or safety guidance in the initialize response.

Set `MCP_TOOL_DISCOVERY=eager` (or `--tool-discovery eager`) to advertise every tool
directly, exactly as in 0.2 — there is no automatic fallback for small catalogs. Prefer
eager when:

- **The catalog is small.** A handful of tools gains little from discovery and pays an
  extra search round trip before doing any work.
- **Clients apply per-tool policies.** Clients only ever see `call_tool`, so per-tool
  approval rules no longer apply and tool annotations (`readOnlyHint`, `destructiveHint`,
  …) are invisible to them — a client that auto-approves read-only tools will treat every
  proxied call alike. Keep approval and elicitation server-side, or use eager.
- **Middleware counts per tool.** A proxied call runs the middleware chain twice: once
  for `call_tool`, once for the real tool. Rate limiters count both (an effective limit of
  half), and logging, timing and caching middleware see both calls. Middleware keyed on
  the tool name should ignore `call_tool`.

`MCP_TOOL_SEARCH_MAX_RESULTS` caps how many tools one search returns (default `5`,
FastMCP's own default; the original issue #1 spec table suggested 3 — this kit ships 5 for
better BM25 recall on vague queries).

Startup fails with a `ValueError` naming the tool(s) if a service tool is named
`search_tools`, `call_tool` or `get_instructions` — the discovery interface would silently
shadow it. The check covers every tool registered on the server itself, including ones an
anonymous client could never see (`auth=`-restricted, app-only, tag-disabled). Tools from
mounted servers are checked as that server advertises them; a reserved name *hidden*
inside a mounted server by auth or disable is not reported. Rename the tool or choose
eager.

`scripts/benchmark_discovery.py` (not run in CI) compares the eager and dynamic
initialization payload for a large catalog: `uv run scripts/benchmark_discovery.py`.

## Tool contracts

[docs/CONTRACT.md](docs/CONTRACT.md) defines what a program — not a model — can rely on
when it discovers, calls and validates a kit server's tools, in both discovery modes and
on both transports. The kit's guarantees on top of FastMCP:

- **Server-side output validation.** A typed tool (a return annotation or
  `output_schema=`) has every plain successful result checked against its own
  `outputSchema`, innermost, before service middleware sees it. A result missing its
  structured content or breaking the schema arrives as `isError: true` with
  `structuredContent.error.code == "output_validation_failed"` and the original payload in
  `error.details` — never as a success, in either mode.
- **Exact-name search.** A `search_tools` query that (trimmed) equals a tool's name,
  case-sensitively, returns that tool first, so a client that knows a name always finds a
  tool it is allowed to see — including names BM25 alone never matches, such as `q`.
  Hidden tools (auth-restricted, disabled, app-only) stay hidden from search.
- **Structured framework errors.** Invalid arguments, unknown tools, authorization
  middleware refusals, provider `ToolError` raises and unexpected failures now carry the
  kit error envelope with stable codes and sanitized messages, while provider-returned
  errors and protocol errors keep their existing behavior.

Author typed tools against the contract (`-> SomeModel`, explicit `output_schema=`, or
legacy), and call them with the tested client recipe in
[`examples/contract_client.py`](examples/contract_client.py), which discovers, calls and
validates `translate_text` in `examples/translation` without reading any text content.

## Authentication

Authentication applies only to HTTP transport. Override `create_auth_provider()` to
return any FastMCP `AuthProvider`. For example, you can verify JWTs from your identity
provider:

```python
from fastmcp.server.auth import JWTVerifier


class GreetingServer(BaseMCPServer):
    ...

    def create_auth_provider(self):
        return JWTVerifier(
            jwks_uri="https://auth.example.com/.well-known/jwks.json",
            issuer="https://auth.example.com",
            audience="greeting-server",
        )
```

The hook runs only when the transport is `http` and `MCP_AUTH_ENABLED` is true.
If it returns `None` (the default), the HTTP server refuses to start: `run()` logs a
configuration error and exits with code 1. To serve without auth, for example locally,
pass `--no-auth` (`MCP_AUTH_ENABLED=false`). The server then logs one warning.

## Running under an ASGI server

`create_asgi_app()` returns the FastMCP Starlette app, so you can run it with uvicorn or
gunicorn:

```python
# asgi.py
from mcp_service_kit import BaseServerConfig

# No auth provider, so auth must be off, or create_asgi_app() raises ValueError
config = BaseServerConfig(transport="http", auth_enabled=False)
app = GreetingServer(config, GreetingService()).create_asgi_app()
```

```bash
uvicorn asgi:app --port 3000
```

## Redis cache

`create_redis_store()` returns a py-key-value `AsyncKeyValue` store, the same storage
interface FastMCP uses:

```python
from mcp_service_kit import RedisCacheConfig
from mcp_service_kit.cache import create_redis_store

store = create_redis_store(RedisCacheConfig())   # reads MCP_REDIS_*
await store.put("key", {"value": 1}, collection="translations", ttl=3600)
await store.get("key", collection="translations")
```

It reads `MCP_REDIS_HOST`, `_PORT`, `_DB`, `_PASSWORD`, `_NAMESPACE` (the default
collection), `_TTL` (the default TTL) and `_TIMEOUT`. If Redis is unreachable or times out,
reads return `None` and writes are dropped. A single warning is logged and the service
keeps working without caching.

To cache whole tool results instead, pass the store to FastMCP's middleware:

```python
from fastmcp.server.middleware.caching import ResponseCachingMiddleware


class GreetingServer(BaseMCPServer):
    ...

    def create_middleware(self):
        return [ResponseCachingMiddleware(cache_storage=create_redis_store())]
```

## Utilities

- `mcp_service_kit.utils.inject_docstring`: sets a function's docstring from a string or callable.
- `mcp_service_kit.utils.load_instruction`: reads a markdown file next to a module.

## Development

```bash
uv sync --all-extras
uv run pytest
# optional: also test against a real Redis
docker run -d --rm -p 56379:6379 redis:8-alpine && TEST_REDIS_PORT=56379 uv run pytest
uv run ruff check
uv run python -m examples.translation.server --mode stdio
```

CI ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs on every pull request and push to
`main`:
- ruff;
- the tests on Python 3.11 and 3.14 against a real Redis;
- the tests against the minimum dependency versions;
- a check that the built wheel imports without the `[redis]` extra.

## Releasing

Releases are git tags on `main`. The version comes from the tag (via `hatch-vcs`), so there's
no version number to edit by hand.

```bash
git checkout main && git pull
git tag v0.3.0            # semver; use v0.3.0-rc1 for a prerelease
git push origin v0.3.0
```

The [release workflow](.github/workflows/release.yml) then:
1. runs the full CI suite;
2. checks that the tag is on `main` and that the built version matches it;
3. creates a GitHub Release with generated notes and the wheel and sdist attached. Tags
   containing `-` are marked as prereleases.

Untagged builds get a development version such as `0.2.1.dev3+g1a2b3c4`. Publishing to PyPI
can be added later as one more job in the release workflow, using trusted publishing.

## License

Apache License 2.0. See [LICENSE](LICENSE) and [NOTICE](NOTICE).
