# Notes · Discoverable tool contracts

Evidence for `plan.md`. Nobody needs this file to understand the plan.

## Audit method

- **Versions:** `fastmcp` 4.1.3, `mcp` 2.3.0, `pydantic` 2.14.1 (from `uv.lock`), on the
  repository's `.venv` (Python 3.13).
- **When:** 2026-12-10, on `main` at `8db0ecb`.
- **How:** two throwaway probe scripts (not committed) built a kit server with
  `BaseMCPServer` and a probe service, once with `tool_discovery="eager"` and once with
  `"dynamic"`. They compared the raw wire results from `Client.list_tools()`,
  `search_tools` and `Client.call_tool_mcp()`. That is the full `CallToolResult`, dumped
  `by_alias`, before any client-side parsing.
- **Transports:** in-memory for everything, plus Streamable HTTP through the ASGI app
  (`create_asgi_app()` with `httpx2.ASGITransport`) for discovery and a proxied call. Stdio
  was not probed. It carries the same JSON-RPC messages, but FastMCP treats it differently for
  auth (A5); phase 01 adds it to the tests.
- **Probe tools:** a nested Pydantic model with optional fields, a list and a dict (`Person`
  → `Address`); a page model (`Page` → `list[Person]`); a recursive model (`Node`); a
  model that shares a sub-model (`Pair` → `Leaf`); a scalar return (`int`); `Person | None`;
  a legacy `str` tool with `output_schema=None`; a tool with no return annotation; a list of
  content blocks with an `EmbeddedResource`; `ToolError`; a plain `RuntimeError`; invalid
  arguments; `ToolResult(is_error=True, structured_content=…)`; `auth=`-restricted,
  tag-disabled and app-only tools; and typed and `auth=`-restricted tools on a mounted
  server.

## Audit summary

| Capability | Eager | Dynamic | Verdict |
| --- | --- | --- | --- |
| `inputSchema` / `outputSchema` discovery | `tools/list` | `search_tools` entry, byte-equal to `tools/list` | works: pin (A1) |
| Nested, optional, `$ref`, wrapped-scalar, mounted schemas | ✓ | ✓, equal | works: pin (A1) |
| `structuredContent`, content blocks, embedded resources | ✓ | ✓, identical | works: pin (A2) |
| Output validated against `outputSchema` | client-side only (MCP SDK, listed tools) | **never** | missing (A3) |
| Tool failures as `isError: true` | ✓ | ✓; proxied text gets a prefix | works, text only (A4) |
| Structured error results | ✓ | ✓, identical | works (A4) |
| Hidden tools (auth, disabled, app-only, mounted) | absent from list and dispatch | absent from search and proxy | works: pin (A5) |
| Find one tool's contract by exact name | n/a (`tools/list`) | heuristic; some names unreachable | partial (A6) |
| Identify the provider release | `serverInfo` name and version | same | works: pin (A7) |

## A1 · Schema discovery parity

- `search_tools` uses FastMCP's default `serialize_tools_for_output_json`, which is
  `tool.to_mcp_tool().model_dump(mode="json", by_alias=True, exclude_none=True)`: the same
  model `tools/list` serializes (`fastmcp/server/transforms/search/base.py:62`).
- For every probe tool found by search, the search entry equalled the eager `tools/list`
  entry as a whole dict (`entry == eager_entry`), not only `inputSchema` and
  `outputSchema`.
- Pydantic sub-models that aren't recursive are inlined by FastMCP (no `$defs` in
  `Person`'s schema). A recursive model keeps `$defs` and `"$ref": "#/$defs/Node"`, and the
  search entry kept them unchanged.
- A scalar or `X | None` return is wrapped: `{"properties": {"result": …}, "required":
  ["result"], "x-fastmcp-wrap-result": true}`. Results then carry
  `structuredContent: {"result": …}` and `_meta.fastmcp.wrap_result: true`, in both modes.
- Tools with no schema: `output_schema=None` and a function with no return annotation both
  have no `outputSchema`, in both modes. A tool returning `ToolResult` also gets none. The
  kit must not invent one (issue #3).
- `search_tools` itself has an `outputSchema` (wrapped `str | list[object]`); `call_tool`
  has none.

## A2 · Result parity

The raw `CallToolResult` of a proxied call equalled the direct call's field for field
(`content`, `structuredContent`, `isError`, `_meta`) for typed, page, empty-page, scalar,
`None`, legacy text, no-annotation dict, embedded-resource, mounted, and structured-error
tools. The only difference is FastMCP's client-side convenience `.data`: in eager mode it
is a dataclass built from the listed schema, through `call_tool` a plain dict. The wire is
the same, and the contract is defined on the wire. Elicitation through the proxy is already
covered by `test_elicitation_works_through_proxy`.

## A3 · Output validation

- FastMCP never validates a function tool's result against its `outputSchema` on the
  server. A `-> Person` tool that returns `{"nickname": 5}` sends that as
  `structuredContent` with `isError: false`. The only `validate_output` switch is on the
  OpenAPI provider (`fastmcp/server/providers/openapi/provider.py:91`).
- The MCP SDK client validates (`mcp/client/session.py:1117`, `validate_tool_result`), but
  only against schemas it cached from `tools/list`, and never for `isError` results.
  - **Eager:** the client raises `RuntimeError: Invalid structured content returned by
    tool …`, client-side.
  - **Dynamic, proxied:** the client validates against `call_tool`'s schema, which is
    `None`, so the malformed payload arrives as a success.
  - **Dynamic, direct call of an unlisted tool:** the SDK logs "not listed by server, cannot
    validate" and accepts the result.
- Clients outside the MCP SDK don't validate at all, in either mode.
- `jsonschema>=4.20` is already a required dependency of `mcp`, and `referencing>=0.28.4` is
  one of `jsonschema`'s. The kit can use both without a new third-party package.

### Validation mechanics (D3)

Revised after design review round 1 (findings F1–F5 and F18 in `reviews.md`).

**Position.**

- FastMCP applies middleware in list order, first = outermost (`server.py:603`,
  `reversed(self.middleware)`).
- The kit adds its validator with `add_middleware()` after `register_mcp_tools()`, so it is
  last and innermost. A service that adds middleware inside `register_mcp_tools()` still sits
  outside it.
- Innermost means the validator checks the tool's own output against the tool's own declared
  schema, before any service middleware reshapes the result.
- Outermost was rejected. `get_tool()` runs no list middleware (`server.py:902-944`), but
  `tools/list` and search do (`catalog.py:199`). FastMCP's `ResponseLimitingMiddleware` hides
  `outputSchema` from listings for the tools it limits (`response_limiting.py:107-115`), then
  truncates their results to plain text (`response_limiting.py:75-101`). An outermost validator
  would fail every truncated result against a schema the client never saw.
- In dynamic mode the outer `call_tool` pass of service middleware also runs after the inner
  call. So "outermost" never meant "last to see the result" for proxied calls.
- The rule CONTRACT.md states: middleware that reshapes results must also reshape the
  advertised schema, as `ResponseLimitingMiddleware` does.

**What passes through unchanged.** Everything below follows FastMCP's own result-reading
middleware (`response_limiting.py:131-143`, `caching.py:485-499`).

- `call_tool` and `search_tools`, by name, before any lookup. `get_tool("call_tool")` builds a
  fresh `Tool` on every call (`transforms/search/base.py:345-348`), and neither has a schema to
  check.
- Names `get_tool(name, version=…)` returns `None` for. This includes hashed-name dispatch, which
  FastMCP resolves later through `get_tool_by_hash` (`server.py:1488-1494`). FastMCP's
  `AuthMiddleware` raises in this case (`authorization.py:229-234`); the validator must not.
- `InputRequiredToolResult`, a SEP-2322 input request (`tools/base.py:194-229`). It has
  `is_error=False` and no `structured_content`, and a typed guard tool keeps its data schema
  (`tools/function_parsing.py:433-438`). On the default 2026-07-28 protocol era it is the only
  way to ask for input: `ctx.elicit()` raises there (`server/context.py:1113-1114`).
- Any result that isn't a `ToolResult`, such as the tasks extension's `CreateTaskResult`
  (`server/mixins/mcp_operations.py:273-280`). Crashing on it would fire after the task is
  queued, so a client retry could repeat side effects (`caching.py:492-497`). The eventual task
  result is fetched outside `tools/call` and is never validated; CONTRACT.md lists this as a
  limit. The optional task backend (`pydocket`) isn't installed, so a unit test with a stubbed
  result covers this.
- Results with `is_error=True` (A4), and tools without an `outputSchema`.

**What is checked.**

- A missing `structured_content` counts as a failure, matching the SDK client's "has an output
  schema but did not return structured content" (`mcp/client/session.py:1137-1138`).
- The schema is checked the way the SDK client does (`mcp/client/session.py:1141-1185`):
  `validator_for(schema).check_schema(schema)`, a validator built with `registry=Registry()` so
  no remote `$ref` is fetched, and `Unresolvable` caught.
- FastMCP checks only that an explicit `output_schema=` is an object schema
  (`tools/function_tool.py:395-399`). So `SchemaError`, `UnknownType` and `Unresolvable` all
  become the R6 error result. They are never raised: `_on_call_tool` turns any other exception
  into a JSON-RPC -32603 error (`server/mixins/mcp_operations.py:250-272`).

**Cost.**

- Compiling a validator costs about 60× a validation (SDK comment). Validators are cached by
  canonical schema JSON (`json.dumps(schema, sort_keys=True)`) in a bounded LRU, not by object
  identity, since `get_tool` may build new `Tool` objects.
- The zoom-out reviewer measured jsonschema 4.26 with a compiled validator on an array of
  6-field objects:

  | Items | Time |
  | --- | --- |
  | 1k | ~20 ms |
  | 10k | ~192 ms |
  | 50k | ~954 ms |

  Validation therefore runs in `anyio.to_thread.run_sync`. The tool's own `timeout` wraps only
  the tool body (`tools/function_tool.py:471-483`), so validation time is outside it.

**On failure.**

- The validator **returns** `ToolResult(is_error=True, …)` rather than raising. A raised error
  inside the proxy becomes text, `"Error calling tool 'call_tool': …"`, and loses its
  structured content. A returned error result reaches the client unchanged (A4).
- `structuredContent` is
  `{"error": {"code": "output_validation_failed", "message": …, "details": {"structured_content": <original or null>}}}`.
  Keeping the original lets a client reconcile, for example by reading a job id, because the
  tool already ran.
- The message names the tool and the failing JSON path, is capped at 500 characters, and is
  repeated as the text block.

## A4 · Errors

| Failure | Eager wire | Proxied wire |
| --- | --- | --- |
| `raise ToolError("domain failure…")` | `isError: true`, text `domain failure…` | identical |
| `raise RuntimeError("internal secret detail")` | `isError: true`, `Error calling tool 'crash': internal secret detail` | identical |
| Invalid arguments | `isError: true`, Pydantic validation text | identical |
| Unknown or hidden name | `isError: true`, `Unknown tool: 'x'` | `isError: true`, `Error calling tool 'call_tool': Unknown tool: 'x'` |
| `ToolResult(is_error=True, structured_content={"error": {…}})` | `isError: true`, `structuredContent` kept | identical |

- FastMCP 4.1.3 reports an unknown tool as an `isError` result, not as a JSON-RPC error.
  JSON-RPC errors remain for protocol and transport failures: malformed requests, HTTP auth
  rejection, timeouts. The FastMCP client surfaces them as exceptions, not as results.
- Only the `isError` flag is stable across modes. The text differs (the proxy prefix) and
  must not be parsed.
- `fastmcp.settings.mask_error_details` defaults to `False`, so an uncaught exception's
  message reaches the client. That is security hardening, out of scope for issue #3.
  Document it as a limit.
- A typed tool that returns an error result whose `structuredContent` doesn't match its
  `outputSchema` passes unchanged. The SDK skips validation for `isError` results, and the
  kit's validator must do the same (R5).

## A5 · Visibility and authorization

- Search and `call_tool` read `CatalogTransform.get_tool_catalog(ctx)`, which runs the
  middleware, auth and enabled filters and drops tools the model may not see
  (`catalog.py:172`). The proxy refuses any name that isn't in that catalog
  (`base.py:382`).
- Searching for an `auth=`-restricted, tag-disabled or app-only tool, or an
  `auth=`-restricted tool on a mounted server, returned nothing. Calling them through
  `call_tool` gave `Unknown tool`. The same holds for a direct `tools/call` in dynamic
  mode, except for app-only tools.
- **App-only tools by design:** eager `tools/list` includes them with
  `meta.ui.visibility = ["app"]`, and the host filters them out of the model's view (MCP
  Apps). A direct `tools/call` works in both modes, which is how the app calls them. Only
  model-facing discovery (search, `call_tool`) hides them. Not a leak: the host owns that
  filter.
- No existing test covers the positive case: a caller with the right scope finding and
  calling a restricted tool. FastMCP ships `StaticTokenVerifier`
  (`fastmcp/server/auth/providers/jwt.py:684`), which makes that test possible over HTTP.
- **Stdio trust model:** on stdio FastMCP skips component auth entirely. In
  `_get_auth_context()` (`fastmcp/server/server.py:251-266`), the comment reads: "STDIO trusts
  the local execution environment; component authorization provides no access restriction on
  this transport". `list_tools` and `get_tool` both apply that check (`server.py:874,896`).
  So on stdio, `auth=`-restricted tools, mounted ones included, are listed, searchable and
  callable. Disabled and app-only tools stay hidden. (Corrected after design review round 1;
  the first draft claimed the opposite without probing stdio.)
- In-memory transports are not marked as stdio, so component auth applies there, as it does
  over HTTP.

## A6 · Exact-name lookup

- BM25 tokenizes with `[^\W_]{2,}` (`bm25.py:23`). With `max_results=1`, searching a
  tool's exact name returned it first for `get_person` against `get_person_history` and
  `person_get_all`, even with keyword-stuffed descriptions.
- Names whose every token is shorter than 2 characters (`q`, `a_b`) returned **nothing**.
- Ranking is a relevance heuristic. No upstream code promises that an exact name wins.
- `_search(tools, query)` is the documented hook concrete transforms implement
  (`base.py:410`, module docstring). It receives only the visible catalog, so a subclass
  that puts an exact-name match first can't widen visibility.

## A7 · Contract identification

- The server name and `version`, which is the kit's `service_version`, reach the client as
  `serverInfo`:
  - in the legacy (handshake) protocol era, through the initialize response;
  - in the default 2026-07-28 era, through `server/discover`, since that era has no initialize
    response (`fastmcp/client/client.py:909-912`).
- `Client.server_info` returns it in both eras. An in-memory, legacy-era check already exists
  (`tests/test_server.py:132`).
- In the default era, results also carry `_meta["io.modelcontextprotocol/serverInfo"]`.
  Handshake-era results are not stamped (`mcp/server/runner.py:397-410`), so the contract
  relies on `server_info`, not on that stamp.
- A programmatic client can therefore identify the provider release without listing any tools,
  and compare only the tools it uses, fetched by exact name (A6).

## Existing tests that already cover parts of the contract

`tests/test_discovery.py`:

- `test_search_finds_tool_by_exact_name_and_task` asserts only that `inputSchema` is
  present.
- `test_proxied_call_matches_eager_call` compares `.data` and `structured_content` for one
  scalar tool.
- `test_proxied_errors_match_eager_errors` compares exception types.
- `test_invisible_tools_absent_from_search_and_dispatch` covers anonymous, non-mounted
  hidden tools.
- `test_elicitation_works_through_proxy` covers elicitation.

No test covers `outputSchema`, nested or recursive schemas, embedded resources, malformed
output, structured errors, mounted hidden tools, authorized callers, or any of this over
stdio or HTTP.

## FastMCP 4.2 check

Run on 2026-12-10, when 4.2.8 was the newest FastMCP release, to decide D8's cap.

- **Method:** a scratch environment synced from `uv.lock` (Python 3.13), then
  `fastmcp==4.2.8` installed over it; `mcp` stayed at 2.3.0. The whole suite ran there,
  phase 01's contract tests included.
- **Result:** 114 passed, 1 skipped (the real-Redis test), the same as on 4.1.3.
- **Internals D2 and D3 use, 4.1.3 against 4.2.8:**
  - `BM25SearchTransform._search(tools, query)` keeps its signature. Its staleness hash now
    covers tool names as well as their searchable text.
  - `fastmcp.tools` exports the same `Tool`, `ToolResult` and `InputRequiredToolResult`.
  - `server/middleware/middleware.py` changed only a `datetime` import.
  - `_requested_version(meta)` in `server/middleware/authorization.py`, which the validator
    reuses to look up the version a call names, is the same function in both (compared as
    an AST on 2026-12-11; line 55 in 4.1.3, line 57 in 4.2.8).
  - `server/server.py` differs by 844 diff lines. They weren't audited line by line; the
    contract tests cover what the kit relies on.
