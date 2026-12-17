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
| Tool failures as `isError` results | FastMCP (the kit normalizes framework failures since 0.4.1; see Errors) |
| Hidden tools absent from search and refused by `call_tool` | FastMCP |
| `serverInfo` carrying name and version | FastMCP (the kit sends `service_version`) |
| Server-side validation of typed tools' output, always on | **the kit** |
| The `output_validation_failed` error result | **the kit** |
| Structured framework error envelopes (`invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error`, `authorization_error`) | **the kit** |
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
JSON-RPC error means a protocol or transport failure instead — a malformed request or JSON-RPC
message, invalid `tools/call` params, an HTTP auth rejection, a transport timeout, or a
protocol error such as a missing required client capability (`MCPError`). FastMCP clients surface those as
exceptions, not as results. The kit's normalizer re-raises `MCPError` unchanged and only ever
turns raised *tool* exceptions into error results; malformed protocol messages and HTTP auth
failures stay protocol errors.

**Framework error envelopes (0.4.1+).** Framework-level tool failures — argument validation,
unknown or hidden dispatch, authorization middleware, a raised `ToolError`, and uncaught
exceptions — return `isError: true` with this envelope in `structuredContent`:

```json
{
  "isError": true,
  "content": [{"type": "text", "text": "<the message>"}],
  "structuredContent": {
    "error": {
      "code": "invalid_arguments",
      "message": "Invalid arguments for tool 'reserve': seats: Input should be a valid integer",
      "details": {"tool": "reserve", "errors": [{"field": "seats", "type": "int_parsing", "message": "Input should be a valid integer"}]}
    }
  }
}
```

The message is repeated as the text block and capped at 500 characters. `details` is present
only when a code defines it. The stable codes are:

| Code | When | Details |
| --- | --- | --- |
| `invalid_arguments` | Missing/invalid arguments to any tool, malformed `call_tool` proxy arguments, or `search_tools`/`call_tool` passed as a proxy target | `tool` and up to 20 `errors`; each has `type`, `message` (kit safe label) and `field` only when the first location is a declared top-level parameter (64 chars max); unexpected top-level argument keys are never copied |
| `unknown_tool` | Missing, disabled, auth-hidden or app-only tool as discovery/proxy refuses it, including `AuthMiddleware`'s ambiguous not-found/not-authorized refusal when the tool does not resolve for the caller; all direct/proxy paths use the same envelope | none; the fixed message is `Unknown tool` and does not echo the requested name or reveal whether the tool exists |
| `tool_error` | A provider raises FastMCP `ToolError` with no cause, or FastMCP raises its fixed safe 429/upstream-timeout chained `ToolError` | none; provider message is bounded and repeated in the text block |
| `authorization_error` | Authorization middleware denies a resolvable tool (scope/permission failure, e.g. `AuthMiddleware`/`AuthorizationError`/`InsufficientScopeError`) | none; the tool-independent message is bounded (`Authorization failed` or `Insufficient scope: Required: ...` with server-chosen scopes) |
| `internal_error` | Any other exception from a tool or service middleware, including wrapped/chained exceptions and a tool `timeout=` expiry | none; message names the tool and says it failed internally, never the exception text, traceback, upstream body or credentials |
| `output_validation_failed` | A typed tool's output breaks its `outputSchema` (existing 0.4.0 behavior) | `structured_content`: the tool's original payload, unchanged |

**Output validation failure (`output_validation_failed`).** A typed tool’s successful
payload that breaks its `outputSchema` is returned as this error result after the tool already
ran. `details.structured_content` holds the original payload and may be `null`; do not retry
blindly — reconcile with the saved payload instead. The `_meta.fastmcp.wrap_result` flag is
dropped from the error result. The message names the failing JSON path, and that prefix is
placed first so it survives the 500-character cap.

`invalid_arguments` details never copy raw input values, Pydantic URLs, custom validator
messages, or a top-level unexpected argument key (which is client input, not a declared
parameter); only a declared top-level parameter name and a kit-owned safe label are included.
The message omits unexpected keys too. The normalizer itself falls back to a generic
`internal_error` envelope if classification, logging or envelope construction fails, so it
never raises a protocol error for a tool failure. When FastMCP's `AuthMiddleware` refuses a
call, a tool the caller cannot resolve (missing, disabled or hidden) stays `unknown_tool`; an
authorization denial for a resolvable tool is `authorization_error`.

**Wire calls only; in-process behavior is unchanged.** Normalization applies to wire
`tools/call` requests (the outer pass) and to the dynamic proxy's inner target call through
that outer pass, using the proxy target's name so direct and proxied envelopes match.
Direct in-process `FastMCP.call_tool()` calls (outside a request) and nested provider or
middleware calls keep FastMCP's exception behavior — `ValidationError`, `NotFoundError`,
`ToolError` and an `ErrorHandlingMiddleware`-converted `MCPError` still propagate unchanged
to the caller.

**Provider failures keep their own shape.** A provider that returns a `ToolResult` — including
an error result with its own `structuredContent.error.code`, or a legacy text-only error result
— passes through unchanged. The kit recommends `{"error": {"code": …, "message": …, "details":
{…}?}}` for provider errors and preserves `output_validation_failed`; `isError` is the required
failure signal. Providers can adopt the kit codes where their failure matches the vocabulary,
or keep provider-specific codes such as `quota_exceeded`.

**Retry caveat.** Normally `invalid_arguments` and `unknown_tool` fail before the tool body
runs, but classification is exception-type based: a tool or middleware that raises
`ValidationError`/`NotFoundError` itself after side effects is still labelled that way. A tool
`timeout=` expiry, `tool_error`, `authorization_error` and `internal_error` can also occur
after work or middleware side effects. Do not retry blindly unless the provider documents
idempotency or you can reconcile state.

**Redaction and diagnostics.** Client-facing framework errors never include tracebacks,
credentials, raw upstream responses, raw input values or internal exception details. The
kit's own server log line records the tool name, code and exception class names only.
FastMCP's core still logs unexpected exceptions server-side according to its own settings (an
accepted residual risk; deployments that log sensitive exception text should filter or redact
their server logs). `fastmcp.settings.mask_error_details` remains available for FastMCP's own
non-kit behavior. A plain protocol `MCPError` raised directly (including FastMCP’s
rate limiter) is re-raised unchanged, so its JSON-RPC message is not rewritten. A plain
`MCPError` with a non-`MCPError` explicit cause — FastMCP’s `ErrorHandlingMiddleware`
conversion of a tool error — is unwrapped back to that cause and normalized on normalized
wire calls (so missing arguments still become `invalid_arguments` and unexpected failures
become `internal_error` without the secret); in-process and nested callers still receive the
original `MCPError`).

**Pass-through rules.** The normalizer only handles raised exceptions, so object success
`structuredContent` is never wrapped and error results are never validated against a
success-only schema. The output validator never touches: legacy tools (no `outputSchema`);
error results (`isError` is already true) — so a typed tool that returns its own structured
failure keeps it; SEP-2322 input requests; anything that isn't a tool result, such as a task
acknowledgement; and, in dynamic mode only, the reserved tools `search_tools` and `call_tool`
(in eager mode they are ordinary service tools and are validated like any other).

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
breaks as described in the migration section); additive contract extensions ship as patch
releases (0.4.1 adds framework error codes).

## Supported FastMCP versions

The kit requires `fastmcp>=4.1.3,<4.3`. The cap exists because exact-name search, the
validator and the error normalizer rely on FastMCP internals: `BM25SearchTransform._search`
and its result types, `_requested_version` for resolving a call's requested tool, FastMCP's
exception classes and its `get_http_status_code`/`is_timeout_error` utilities. 4.1.3 was audited for
this contract, and the whole suite — the contract tests included — passes on 4.2.8. CI
runs the highest allowed versions on every kit change and weekly, so a breaking FastMCP
patch fails here before it reaches a provider. Each new FastMCP minor needs the same
check and a kit release before the cap rises; pin `fastmcp` yourself only if you cannot
take kit upgrades quickly.

## Limits

- **Task results are never validated or normalized.** A task-augmented call returns a task
  acknowledgement, which passes through; the eventual task result and background task
  failures are reported through the tasks API, not `tools/call`, and get neither the
  validator nor the structured error envelope. Calls dispatched by a name `get_tool()`
  cannot resolve — hashed-name dispatch — are likewise not validated.
- **Validation time is outside the tool timeout.** The tool's `timeout` wraps only its
  body; a compiled check costs about 0.2 s per 10k items and 1 s per 50k (in a worker
  thread, so the event loop stays free). Size limits you set cover what you send; they do
  not cover this check.
- **Framework errors are sanitized; server logs are not.** Since 0.4.1 the kit masks
  client-facing exception text for framework failures (see Errors), but FastMCP still logs
  raw exception tracebacks server-side, and a provider-authored `ToolError` message is
  forwarded as safe provider text. Filter server logs where exception text may carry secrets.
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
- **Normalized framework error results bypass result-reshaping service middleware.** The
  normalizer is outermost and builds these results after service middleware unwinds (for
  both direct and proxied calls, because the outer pass normalizes proxy failures), so
  `ResponseLimitingMiddleware` and similar middleware do not see normalized framework error
  envelopes. An `invalid_arguments` result is bounded only by its documented per-field and
  error-count caps (up to roughly 5 KB), not by a global response limit. The kit's
  `output_validation_failed` result is produced innermost and still passes through service
  middleware (previous bullet).
- **Direct protocol `MCPError` stays a JSON-RPC error.** A direct `MCPError` (including
  FastMCP's `RateLimitingMiddleware`/`RateLimitError` and missing-client-capability) is
  re-raised unchanged on direct and proxied paths, so its message is a JSON-RPC error, not a
  tool-result envelope. FastMCP's `ErrorHandlingMiddleware` conversion is unwrapped back to its
  cause and normalized instead, preserving envelopes and redaction.

- **Transformed tools are not used by the kit.** A provider that registers a
  `Tool.from_tool` transformed tool may get that transform's own adapter exceptions, which
  can fall outside FastMCP's `ValidationError` and normalize as `internal_error`; the kit
  does not create transformed tools.
- **Visibility can change between refusal and classification.** On an authorization refusal
  the normalizer re-checks whether the tool resolves for the caller to keep missing/hidden
  tools `unknown_tool`; a tool whose visibility changes between the two lookups is classified
  by the lookup at error time and never reveals the name or existence.
- **Middleware added after `create_mcp_app()` runs inside the validator.** The kit adds
  the validator last, and FastMCP applies later additions closer to the tool. A subclass
  that calls `mcp.add_middleware()` on the finished app is checked by the validator, not
  the other way round.
- **Response caches skip validation.** `ResponseCachingMiddleware` answers cache hits
  before the validator can see the result (see Migration for the 0.3 cache problem).

## Migrating from 0.4

0.4.1 adds structured error envelopes to framework-level tool failures; it is an additive
patch release with no breaking contract change. Success payloads, schemas, discovery and
pipeline behavior are unchanged.

- **New codes.** Clients can now branch on `invalid_arguments`, `unknown_tool`,
  `internal_error`, `tool_error` and `authorization_error` without parsing text. Keep
  tolerating an absent `structuredContent.error.code` until every provider server you call is
  on 0.4.1+ — a foreign or older server still returns text-only FastMCP failures.
- **Changed text.** Framework error content text is now a bounded safe message (no raw
  input values, unexpected argument keys, tracebacks, upstream bodies or internal exception
  text; explicit safe provider `ToolError`/`AuthorizationError` text stays bounded provider
  text). `unknown_tool` is the fixed message `Unknown tool` and does not echo the requested
  name. It was never part of the contract; clients must branch on `isError` and `error.code`,
  never on text.
- **Unchanged in-process behavior.** Direct in-process `FastMCP.call_tool()` and nested
  provider/middleware calls keep FastMCP's exceptions; normalization applies to wire
  `tools/call` results.
- **Protocol caveat.** A direct protocol `MCPError` (including FastMCP's rate limiter and
  missing-client-capability) remains a JSON-RPC error and is not passed through the envelope
  or redaction; on wire calls `ErrorHandlingMiddleware` conversions are unwrapped to their
  cause and normalized, while in-process/nested calls keep the original `MCPError`.
- **Preserved behavior.** Provider-returned error results (including `quota_exceeded`) and
  `output_validation_failed` keep their exact `structuredContent`; success object content is
  never wrapped; protocol-level errors (`MCPError`, malformed JSON-RPC/params, HTTP auth
  rejection) remain protocol errors.
- **Rollout order.** Publish kit `0.4.1`, providers bump/redeploy their pinned dependency,
  then clients adopt the codes. No data migration or cache flush is required. Roll back by
  redeploying the previous tag; clients must still tolerate text-only errors.
- **Logging.** The kit's own log line is redacted; FastMCP's server-side traceback logging is
  unchanged (filter logs if your exception text can carry secrets).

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