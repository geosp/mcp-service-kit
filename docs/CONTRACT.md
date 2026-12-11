# The Tool Contract

What a program — not a model — can rely on when it discovers, calls and validates the
tools of a kit-built MCP server. Providers write tools against this page; client authors
read it instead of probing a live server. It applies to mcp-service-kit 0.4.0 and later,
over stdio and Streamable HTTP, in both discovery modes.

## The contract of a tool

A tool's contract is its `name`, its `inputSchema`, its `outputSchema` when it declares
one, and the shape of its `CallToolResult`: `content`, `structuredContent` and `isError`.
Everything a programmatic client needs is in those fields; text blocks are for humans and
models, and a client must not parse them.

A **typed tool** declares an `outputSchema` — from its return annotation or from
`output_schema=`. A tool with none is a **legacy tool**. **Eager mode**
(`MCP_TOOL_DISCOVERY=eager`) advertises every visible tool through `tools/list`;
**dynamic mode** (the default) hides the catalog behind `search_tools` and `call_tool`,
which are **reserved tool names** (with `get_instructions`, the detailed-instructions
tool). A **direct call** is a `tools/call` of the tool's own name; a **proxied call** is a
`tools/call` of `call_tool` with `{name, arguments}`.

For a kit-built server:

- A tool's `search_tools` entry in dynamic mode equals its `tools/list` entry in eager
  mode, `outputSchema` included — the same dict, including nested, recursive (`$defs` and
  `$ref`), wrapped-scalar and mounted-server schemas. A client can fetch a tool's contract
  from whichever interface its mode has.
- A proxied call returns the same `content`, `structuredContent`, `isError` and `_meta`
  as a direct call of the same tool.
- A **successful** result of a typed tool is validated on the server against that tool's
  own `outputSchema` before it is sent, in both modes. A result that is missing
  `structuredContent` or breaks the schema arrives as an error result, never as a success.
- A failure of any kind inside a tool call — a raised exception, invalid arguments, an
  unknown name — reaches the client as `isError: true`, never as a success and (for tool
  failures) never as a JSON-RPC error.
- `serverInfo` (the server name and the server's `service_version`) identifies the
  provider release. In the current protocol era the client receives it from
  `server/discover`; in the legacy handshake era, from the initialize response.

## What FastMCP provides, what the kit adds

| Capability | Provided by |
| --- | --- |
| `inputSchema` / `outputSchema` discovery, the same entry dict in `tools/list` and `search_tools` | FastMCP |
| Nested, recursive, wrapped-scalar and mounted-server schemas | FastMCP |
| Proxied call results identical to direct ones | FastMCP |
| Tool failures as `isError` results | FastMCP (text-only; see Errors) |
| Hidden tools absent from search and refused by `call_tool` | FastMCP |
| `serverInfo` carrying name and version | FastMCP (the kit sends `service_version`) |
| Server-side validation of typed tools' output, always on | **the kit** |
| The `output_validation_failed` error result | **the kit** |
| Exact-name search returns that tool first | **the kit** |

## Authoring typed tools

Declare the return type; FastMCP derives the schema and the kit validates against it.

```python
from fastmcp import FastMCP
from pydantic import BaseModel


class Person(BaseModel):
    name: str
    nickname: str | None = None


def register(mcp: FastMCP) -> None:
    @mcp.tool()
    def get_person(name: str) -> Person:
        """Look up a person by name"""
        return Person(name=name)
```

Points that matter to the contract:

- **Pydantic returns.** A model return declares its schema. A non-object return (`-> int`,
  `-> Person | None`) gets a **wrapped schema**: `{"properties": {"result": …}, "required":
  ["result"], "x-fastmcp-wrap-result": true}`, and the result's `structuredContent` is
  `{"result": …}`, in both modes. A client that unwraps should do it on the schema's
  `x-fastmcp-wrap-result` flag, which also appears as `_meta.fastmcp.wrap_result` on the
  result.
- **Explicit schemas.** `@mcp.tool(output_schema={…})` declares one without an annotation.
  If an explicit schema is not valid JSON Schema, calls fail as error results, not as
  crashes — but fix the schema; don't ship it.
- **Legacy tools.** A tool with no return annotation, or `output_schema=None`, advertises
  no `outputSchema`, and its results are not validated. Tools declared to return
  `ToolResult` also get no schema. Prefer a typed return; legacy is for tools you cannot
  type yet.
- **Structured error results.** For failures a client must branch on, return an error
  result with the recommended shape (see Errors):

  ```python
  from fastmcp.tools import ToolResult


  @mcp.tool()
  def reserve(seats: int) -> ToolResult:
      """Reserve seats, refusing more than four with a code"""
      if seats > 4:
          return ToolResult(
              content="at most 4 seats",
              structured_content={
                  "error": {"code": "quota_exceeded", "message": "at most 4 seats"}
              },
              is_error=True,
          )
      return ToolResult(
          content=f"reserved {seats}", structured_content={"reserved": seats}
      )
  ```

- **Middleware that reshapes results must also reshape the advertised schema**, as
  FastMCP's `ResponseLimitingMiddleware` does. The kit's validator checks the tool's own
  output *before* service middleware sees it, so reshaping after validation can make a
  valid result unrecognizable to the client that read the original schema.
- Validation runs after the tool body, in a worker thread. A validation failure does not
  undo the tool's side effects.

## Calling tools programmatically

The tested recipe is [`examples/contract_client.py`](../examples/contract_client.py); it
runs against the translation example over stdio and Streamable HTTP in both modes
(`tests/test_contract_client.py`). Its shape:

```python
import jsonschema
from fastmcp import Client


def error_code(result):  # the {"error": {"code": …}} envelope is recommended, not assumed
    error = (result.structured_content or {}).get("error")
    return error.get("code") if isinstance(error, dict) else None


client = Client(...)  # your transport; connected
TOOL = "translate_text"
ARGS = {"text": "Hello", "target_language": "es"}

listed = {t.name: t for t in await client.list_tools()}
if "search_tools" in listed:  # dynamic mode: the catalog is behind search_tools
    search = await client.call_tool_mcp("search_tools", {"query": TOOL})
    if search.is_error:  # discovery itself failed — branch on the flag first
        raise RuntimeError(f"discovery failed: {error_code(search)}")
    entry = next((e for e in search.structured_content["result"]
                  if e["name"] == TOOL), None)
    if entry is None:
        raise LookupError(f"search found no tool named {TOOL!r}")
    schema = entry.get("outputSchema")
    name, arguments = "call_tool", {"name": TOOL, "arguments": ARGS}
else:  # eager mode: the full catalog is advertised
    schema = listed[TOOL].output_schema
    name, arguments = TOOL, ARGS

result = await client.call_tool_mcp(name, arguments)
if result.is_error:  # branch on the flag and the code — never on text
    raise RuntimeError(f"tool failed: {error_code(result)}")
if schema is not None:
    jsonschema.validate(result.structured_content, schema)
```

Rules that make this work in both modes:

- Query `search_tools` with the tool's exact name. The kit returns an exactly named tool
  first (case-sensitive, after trimming), so even `tool_search_max_results=1` finds it.
  A tool with no token of at least two characters (`q`) is found only this way.
- Detecting the mode by `search_tools` being in `tools/list` is sound for kit servers:
  dynamic-mode startup refuses a service tool under a reserved name. An eager-mode
  service that registers a tool of its own under that name is misread as dynamic (its
  `call_tool` does not exist) — rename it, or take the eager path by hand.
- Use `call_tool_mcp` (or the SDK's raw call): it returns the wire `CallToolResult`, and
  parsing helpers such as the FastMCP client's `.data` differ between the two call paths
  while the wire fields do not.
- Branch on `isError`, then on `structuredContent.error.code` when present. `isError:
  false` plus schema-valid `structuredContent` is success.
- Keep your copy of the schemas you call, and compare them at connect time (see
  Versioning): a tool whose schema only *adds* optional output fields is additive, but
  any other difference from the schema you were built against is breaking — never adapt
  to a mismatch silently.

## Errors

**Error results versus JSON-RPC errors.** `isError: true` means the tool call failed. A
JSON-RPC error means a protocol or transport failure instead — a malformed request, an
HTTP auth rejection, a timeout — and FastMCP clients surface those as exceptions, not as
results.

**FastMCP's own failures are text-only.** A raised `ToolError`, a raised exception,
invalid arguments and unknown names all come back as `isError: true` with a text block and
no `structuredContent`. The text differs between the paths — a proxied call prefixes it
(`Error calling tool 'call_tool': Unknown tool: 'x'`) — so it is not part of the contract
and must not be parsed.

**The kit's validation failure.** A result that breaks its schema becomes:

```json
{
  "isError": true,
  "content": [{"type": "text", "text": "<the message>"}],
  "structuredContent": {
    "error": {
      "code": "output_validation_failed",
      "message": "Tool 'get_person' returned structured content that breaks its outputSchema at $.nickname: …",
      "details": {"structured_content": {"nickname": 5}}
    }
  }
}
```

- `message` names the tool and the failing JSON path, is capped at 500 characters, and is
  repeated as the text block. When a very long detail makes the cap bite, the prefix with
  the tool and path survives and the full payload stays in `details`.
- `details.structured_content` is what the tool actually returned (or `null` when it sent
  no structured content). The tool **already ran**, so its side effects happened: do not
  retry blindly — reconcile with the saved payload (a job id, for example) and report the
  provider's bug. A tool that declares a broken schema fails this way on every call.
- FastMCP's `wrap_result` meta flag is dropped from the error result's `_meta`, even when
  the tool's successful results are wrapped; the error result itself is never wrapped.

**Provider failures should carry the same shape.** The kit recommends
`{"error": {"code": …, "message": …, "details": {…}?}}` inside `structuredContent` of an
error result — the kit's own failure uses it — but a provider may use its own codes;
`isError` is the only required signal.

**Pass-through rules.** The validator never touches: legacy tools (no `outputSchema`);
error results (`isError` is already true) — so a typed tool that returns its own
structured failure keeps it; SEP-2322 input requests; anything that isn't a tool result,
such as a task acknowledgement; and, in dynamic mode only, the reserved tools
`search_tools` and `call_tool` (in eager mode they are ordinary service tools and are
validated like any other).

## Visibility

A tool the caller lacks the `auth=` scope for, a disabled tool, and an app-only tool
(`meta.ui.visibility = ["app"]`) are **hidden** over HTTP and in-memory: `search_tools`
never returns them and `call_tool` refuses them. Exact-name search does not change this —
the search transform only ever sees the caller's own catalog. (stdio applies no `auth=`
checks; see the trust model below.)

Two details:

- **App-only tools** are listed by eager `tools/list` (with their visibility meta) for the
  host app to filter from the model's view, and a *direct* `tools/call` runs them in both
  modes — that is how the host's own UI calls them. Only model-facing discovery
  (search, `call_tool`) hides them.
- **stdio trusts the local user.** FastMCP applies no `auth=` checks on stdio: restricted
  tools, mounted ones included, are listed, searchable and callable there. Disabled and
  app-only tools stay hidden. Treat stdio as a local, single-user transport and put
  authorization on HTTP.

## Versioning

The provider's own release is its `service_version`; clients receive it as
`serverInfo.version`. A client identifies the server by `serverInfo`, then fetches only
the tools it calls by exact name and compares them against the schemas it was built
against.

For providers:

- **Additive** (your `service_version` minor/patch): new tools; new optional output
  fields.
- **Breaking** (major bump): removing or renaming tools or output fields, tightening a
  type, adding a required input.

For the kit itself: before 1.0, a minor version bump marks a breaking change (0.4.0
breaks as described in the migration section).

## Supported FastMCP versions

The kit requires `fastmcp>=4.1.3,<4.3`. The cap exists because exact-name search and the
validator rely on FastMCP internals: `BM25SearchTransform._search` and its result types,
and `_requested_version` for resolving a call's requested tool. 4.1.3 was audited for
this contract, and the whole suite — the contract tests included — passes on 4.2.8. CI
runs the highest allowed versions on every kit change and weekly, so a breaking FastMCP
patch fails here before it reaches a provider. Each new FastMCP minor needs the same
check and a kit release before the cap rises; pin `fastmcp` yourself only if you cannot
take kit upgrades quickly.

## Limits

- **Task results are never validated.** A task-augmented call returns a task
  acknowledgement, which passes through; the eventual task result is fetched outside
  `tools/call` and is checked by neither FastMCP nor the kit. Calls dispatched by a name
  `get_tool()` cannot resolve — hashed-name dispatch — are likewise not validated.
- **Validation time is outside the tool timeout.** The tool's `timeout` wraps only its
  body; a compiled check costs about 0.2 s per 10k items and 1 s per 50k (in a worker
  thread, so the event loop stays free). Size limits you set cover what you send; they do
  not cover this check.
- **Exception text reaches clients.** `fastmcp.settings.mask_error_details` defaults to
  `False`, so an uncaught exception's message appears in its error result. The kit does
  not change that; set it if your exceptions can carry secrets.
- **Mounted servers.** The kit's reserved-name startup check sees a mounted server only as
  that server advertises its tools (a reserved name hidden inside one is not reported —
  the README documents this). And a mounted server's own middleware runs *inside* the
  validator: a child server that truncates or reshapes results turns its own valid typed
  results into false `output_validation_failed` errors. Put result-reshaping middleware
  on the kit server, not inside a mounted child.
- **Result-reshaping middleware must reshape the schema too** (see Authoring). Note that
  FastMCP's `ResponseLimitingMiddleware` reshapes validation error results as well: a
  truncated error arrives as plain text with `isError: true`, losing `error.code` and the
  saved payload.
- **Middleware added after `create_mcp_app()` runs inside the validator.** The kit adds
  the validator last, and FastMCP applies later additions closer to the tool. A subclass
  that calls `mcp.add_middleware()` on the finished app is checked by the validator, not
  the other way round.
- **Response caches skip validation.** `ResponseCachingMiddleware` answers cache hits
  before the validator can see the result (see Migration for the 0.3 cache problem).

## Migrating from 0.3

0.4.0 changes two client-visible behaviors, both intended:

1. **Malformed typed output is now an error.** A tool whose `structuredContent` breaks its
   own `outputSchema` used to arrive as a success (in dynamic mode always; in eager mode
   only after an MCP SDK client raised a client-side `RuntimeError`, which now sees a
   plain `isError: true` result instead). Before upgrading a server:

   - **Pre-check it.** Run the provider's test suite against the 0.4.0 release candidate
     with the FastMCP client in **eager mode** — the client then validates every listed
     tool's result against its schema, naming each failing tool.
   - **Fix the schema to match what the tool sends** (or fix the tool). Do not delete the
     `outputSchema`: the typed schema is what clients call against; an untyped tool just
     moves the failure to the client.
2. **Clear response caches filled under 0.3.** Entries cached by
   `ResponseCachingMiddleware` before the upgrade are served as successes until their TTL
   ends, bypassing validation — flush them at upgrade time.

Also note the dependency cap: `fastmcp>=4.1.3,<4.3`. Rollback is to pin `v0.3.0` again
and redeploy — clients lose exact-name-first search and server-side validation, so a
client that has begun relying on `error.code == "output_validation_failed"` must tolerate
its absence.
