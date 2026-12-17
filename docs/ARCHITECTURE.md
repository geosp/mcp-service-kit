# Architecture

mcp-service-kit is a thin layer over [FastMCP](https://gofastmcp.com). FastMCP does the
protocol, transports and auth. The kit adds a fixed shape for a server: a split between
service and server, configuration from the environment, a standard CLI, and an optional
cache that keeps working when Redis is down. This page explains how those pieces fit
together and why.

## Layers

```mermaid
flowchart TB
    subgraph app["Your application"]
        srv["MyServer"]
        svc["MyService"]
        logic["Business logic<br/>(plain Python)"]
    end

    subgraph kit["mcp-service-kit"]
        base_srv["BaseMCPServer"]
        base_svc["BaseService"]
        cache["create_redis_store()"]
    end

    subgraph fastmcp["FastMCP 4"]
        mcp["FastMCP app<br/>transports · auth · middleware"]
        kv["AsyncKeyValue<br/>(py-key-value)"]
    end

    srv -. extends .-> base_srv
    svc -. extends .-> base_svc
    svc --> logic
    logic -. optional .-> cache
    base_srv -->|builds & runs| mcp
    base_svc -->|registers tools| mcp
    cache --> kv
```

Each layer has one job:

| Piece | Owns | Doesn't know about |
|---|---|---|
| Business logic | What the tools do | MCP, transports |
| `BaseService` | Registering tools on a `FastMCP` instance | Transport, auth, config loading |
| `BaseMCPServer` | Building the FastMCP app and choosing the transport | What the tools do |
| `create_main_with_modes()` | CLI, logging, `.env`, wiring the objects together (see [Startup](#startup)) | Anything app-specific |

Keeping tool registration in the service and transport in the server means the same
service runs over stdio, HTTP, or in memory in tests (`fastmcp.Client(mcp)`) without changes.

## Startup

`create_main_with_modes()` returns a `main()` that runs the steps below in order. The
order matters in three places:

- Logging goes to **stderr** before anything else logs, so the stdio protocol stream on
  stdout stays clean.
- `.env` is loaded before the CLI flags are written to the environment, so flags win over
  `.env`.
- Config is read only after both, so a single instantiation sees the final values.

```mermaid
sequenceDiagram
    autonumber
    participant M as main()
    participant E as os.environ
    participant C as config_factory
    participant S as service_factory
    participant B as MyServer
    participant F as FastMCP

    M->>M: parse CLI, logging → stderr
    M->>E: load .env (doesn't override existing vars)
    M->>E: CLI flags → MCP_TRANSPORT, MCP_HOST, ...
    M->>C: config_factory()
    C->>E: read MCP_* (pydantic-settings)
    C-->>M: config
    M->>S: service_factory(config)
    S-->>M: service
    Note over M: server config = config, or config.server<br/>when the app config nests it
    M->>B: MyServer(server_config, service)
    M->>B: run()
    B->>B: validate_configuration()<br/>service.initialize()
    B->>F: create_mcp_app()
    B->>F: mcp.run(transport="stdio" | "http")
    Note over B: service.cleanup() runs on exit
```

The whole config object goes to the service factory, but only its `server` section goes to
the server. The service gets everything it needs, such as API keys and cache settings,
while the server sees only transport settings.

## Building the FastMCP app

`create_mcp_app()` is where the server's hooks come together. The hooks are plain methods
with safe defaults, so a subclass only overrides what it needs.

```mermaid
flowchart LR
    hooks["service_version<br/>instructions · bootstrap_instructions()<br/>create_middleware()"] --> app
    auth{{"auth provider<br/>(see below)"}} --> app
    norm["ErrorNormalizationMiddleware<br/>first = outermost"] --> app
    app["FastMCP(name, version,<br/>instructions, auth, middleware)"]
    svc["service.register_mcp_tools(mcp)"] --> app
    app --> validator["mcp.add_middleware(<br/>OutputValidationMiddleware)<br/>last = innermost"]
    validator --> stdio["run(transport='stdio')"]
    validator --> http["run(transport='http')<br/>serves /mcp"]
    validator --> asgi["create_asgi_app()<br/>for uvicorn / gunicorn"]
```

`create_mcp_app()` runs in a fixed order: the `FastMCP` constructor takes the kit's
`ErrorNormalizationMiddleware` first (outermost), then `create_middleware()` (FastMCP applies
list order outermost-first), then the kit's `get_instructions` tool (dynamic mode with
instructions), then `service.register_mcp_tools(mcp)`, then the output validator, added last
with `add_middleware()` — so it sits innermost, closest to the tool. Dynamic mode finally adds
the search transform. Middleware a subclass adds to the app after `create_mcp_app()` returns
lands inside the validator and normalizer.

### Auth decision

Auth only means something over HTTP. The kit doesn't include an identity provider: it asks
the subclass for any FastMCP `AuthProvider` (for example `JWTVerifier`) and passes it
through unchanged.

```mermaid
flowchart TD
    start([create_mcp_app]) --> t{transport?}
    t -- stdio --> none[auth = None]
    t -- http --> en{auth_enabled?}
    en -- "false (--no-auth)" --> warn1[auth = None<br/>⚠ warn: auth disabled]
    en -- true --> hook["create_auth_provider()"]
    hook --> p{returned a provider?}
    p -- yes --> use[auth = provider]
    p -- "no (default)" --> refuse["refuse to start<br/>(ValueError: use --no-auth)"]
```

HTTP fails closed. If auth is on but there's no provider, the server doesn't start, so it
never serves its tools without auth by accident. Serving without auth has to be asked for
with `--no-auth`.

The hook is never called for stdio, so a provider that needs network access or secrets
doesn't affect local runs.

### Tool discovery

`MCP_TOOL_DISCOVERY=dynamic` (the default) wraps the registered catalog with the kit's
`ExactNameSearchTransform`, a small subclass of FastMCP's native `BM25SearchTransform` —
discovery and dispatch stay FastMCP's job, with one ranking rule added. Everything below
happens inside `create_mcp_app()`, so stdio, HTTP and `create_asgi_app()` all behave the
same:

```mermaid
flowchart LR
    reg["service.register_mcp_tools(mcp)"] --> add
    kit["get_instructions tool<br/>(when instructions exist, pinned)"] --> add["mcp.add_transform(ExactNameSearchTransform)<br/>BM25 + exact name first"]
    add --> clients["clients see:<br/>search_tools · call_tool<br/>(+ get_instructions)"]
```

- **Exact-name first.** When a query (trimmed) equals a searchable tool's name,
  case-sensitively, that tool comes first and the BM25 results follow without it, still
  capped at `max_results`. `_search` only ever receives the tools the caller may see, so
  this cannot widen visibility. Without it BM25's ranking is a heuristic that misses
  short names entirely (`q`).

- **`get_instructions`.** A pinned tool that returns `instructions`, registered before the
  transform so it stays visible and callable, and annotated read-only/idempotent so
  clients that auto-approve safe tools do not prompt for it. Detailed instructions never
  reach the constructor or search results in dynamic mode.
- **Bootstrap text.** `bootstrap_instructions()` (or text derived from the service
  description) replaces `instructions` in the initialize response; returning `""` sends
  none.
- **Startup collision check.** A FastMCP lifespan collects tools from two sources —
  the real catalog with the transform bypassed, and the server's providers listed
  directly before any server-level transform — and fails startup (`ValueError`) if a
  service tool shadows `search_tools`, `call_tool` or `get_instructions`. The provider
  listing applies no auth, enabled or visibility filtering, so hidden tools on the server
  itself (auth-only, app-only, tag-disabled) are caught too; a mounted server is listed
  through its own filtered `list_tools`, so a reserved name hidden inside one is not
  reported (documented limit). FastMCP treats duplicate names as a silent overwrite, so
  the kit registers its own `get_instructions` first, marked in tool `meta`, and the same
  two-source check detects a service tool on the server itself overwriting it, hidden or
  not.

`MCP_TOOL_DISCOVERY=eager` skips all of it: today's behavior, full catalog and detailed
instructions on connect.

### Error normalization

FastMCP turns framework failures into text-only `isError: true` results. Since 0.4.1 the
factory adds `ErrorNormalizationMiddleware` first in the middleware list, so it is outermost
and sees exceptions from the tool core and service middleware on wire `tools/call` requests:

- Normalization applies to wire `tools/call` requests at the request's outer pass. Direct
  in-process `FastMCP.call_tool()` calls (outside a request) and nested provider/middleware
  calls keep FastMCP's exception behavior. The dynamic proxy's inner target call is left to
  the outer pass, which labels failures with the proxy target's name so direct and proxied
  calls return the same envelope.
- It catches raised exceptions (except protocol-level `MCPError`, which is re-raised) and
  returns the same `{"error": {"code", "message", "details"?}}` envelope as output validation,
  with stable codes `invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error` and
  `authorization_error`.
- Classification uses exception types and explicit `__cause__` chains (`ValidationError` →
  `invalid_arguments`, `NotFoundError` → `unknown_tool`, unchained/safe `ToolError` →
  `tool_error`, `AuthorizationError` → `authorization_error`, everything else →
  `internal_error`). When `AuthMiddleware` refuses a tool it re-checks whether the tool
  resolves for the caller using the request's version; unresolvable tools stay
  `unknown_tool`, while resolvable denials are tool-independent `authorization_error`.
  Protocol errors from service middleware (including on the proxy's `tools/list` catalog
  fetch) are recorded and re-raised as the original `MCPError` on the outer pass.
- `invalid_arguments` details contain only declared top-level field names and kit-owned safe
  messages; raw inputs, unexpected top-level keys, Pydantic URLs and custom validator
  messages are discarded. `unknown_tool` is the fixed text `Unknown tool` (no tool name) and
  authorization messages are tool-independent for direct/proxy parity. A fail-safe fallback
  returns a generic `internal_error` if classification/logging/envelope construction fails
  or logging itself raises.
- Returned values pass through untouched: provider structured/text-only error results,
  success object `structuredContent`, input requests and non-`ToolResult` values are never
  wrapped or validated against a success schema. Kit logs record effective tool name, code
  and exception class names only.
- Normalized framework error results are built after service middleware unwinds, so
  result-reshaping middleware such as `ResponseLimitingMiddleware` does not see them; the
  kit's `output_validation_failed` result is produced innermost and can still be reshaped.

The client-facing rules are in [CONTRACT.md](CONTRACT.md#errors).

### Output validation

FastMCP never checks a tool's `structuredContent` against the `outputSchema` it
advertises, and in dynamic mode an SDK client can't check a proxied result either. So
after `register_mcp_tools()` the factory adds `OutputValidationMiddleware` last —
innermost, next to the tool — in **both** discovery modes:

- It checks a plain successful result of a tool that declares an `outputSchema` against
  that schema, the way the MCP SDK client does, in a worker thread. A result that is
  missing its structured content or breaks the schema is **returned** as an error result
  (`error.code` `output_validation_failed`, the original payload in `error.details`) —
  never raised, because a raised error inside the proxy degrades to text.
- Innermost is what makes it check the tool's *own* output against the schema the client
  was shown, before service middleware reshapes the result. Service middleware added
  inside `register_mcp_tools()` sits outside it; middleware added to the app after
  `create_mcp_app()` returns sits inside it.
- Pass-throughs: legacy tools, error results, input requests, task acknowledgements, and
  — dynamic mode only — the reserved `search_tools` / `call_tool` names.

The client-facing rules are in [CONTRACT.md](CONTRACT.md).

## Configuration

Each config class is a pydantic-settings model with its own env prefix. Instantiating one
reads the environment, and its type annotations do the validation. For example, a bad
`MCP_TRANSPORT` fails at startup.

```mermaid
flowchart LR
    env[".env file"] -->|load_dotenv| osenv
    cli["CLI flags"] -->|apply_cli_args_to_environment| osenv
    osenv[("os.environ")]
    osenv -->|"MCP_*"| server["BaseServerConfig"]
    osenv -->|"MCP_REDIS_*"| redis["RedisCacheConfig"]
    osenv -->|"YOUR_PREFIX_*"| own["Your BaseSettings"]
    server & redis & own --> appcfg["AppConfig<br/>(plain BaseModel that groups them)"]
```

Everything passes through `os.environ` rather than through arguments. The CLI, `.env` and a
deployment's real environment are then three ways of setting the same variables, and the
config classes work the same with or without the CLI. That covers tests, `create_asgi_app()`
and scripts.

## Cache

`create_redis_store()` doesn't wrap Redis in a custom client. It returns py-key-value's
`AsyncKeyValue`, the storage interface FastMCP itself uses, with wrappers that make Redis
optional at runtime:

```mermaid
flowchart TB
    caller["store.get / put / delete"] --> ttl
    ttl["TTLClampWrapper<br/>default TTL = MCP_REDIS_TTL"] --> fb
    fb{"FallbackWrapper"}
    fb -->|try| to["TimeoutWrapper<br/>MCP_REDIS_TIMEOUT"]
    to --> rs["RedisStore<br/>(no retries: fail fast)"]
    rs --> redis[("Redis")]
    fb -->|"on any error"| ns["UnavailableCacheStore<br/>stores nothing<br/>⚠ warns once, then debug"]
```

How it behaves:

- **Redis healthy:** a normal Redis cache.
- **Redis down or slow:** reads return `None` and writes are dropped. The caller's
  cache-miss path runs, so the tool still answers, just uncached. Retries are off so a
  dead Redis doesn't add backoff to every call. The timeout covers slow responses.
- **Same interface everywhere:** the store can be used directly in business logic, or passed
  to FastMCP's `ResponseCachingMiddleware` through `create_middleware()` to cache whole tool
  results.

Importing `mcp_service_kit.cache` without the `[redis]` extra raises an `ImportError`
explaining how to install it. The core package never imports it, so the base install
doesn't need Redis.

## Design rules

- **No side effects on import.** Logging setup, `.env` loading and env writes happen only
  inside `main()`.
- **Hooks over abstract methods.** Only `service_title`, `service_description` and
  `service_version` are required. Everything else has a safe default.
- **FastMCP does the protocol work.** Transports, auth and middleware are FastMCP's own. The
  kit chooses and wires them but doesn't reimplement them.
- **stdout belongs to the protocol.** Nothing in the kit writes to stdout.
