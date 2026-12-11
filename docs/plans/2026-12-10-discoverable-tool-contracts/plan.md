---
title: Discoverable tool contracts in eager and dynamic modes
status: in-progress
created: 2026-12-10
updated: 2026-12-11
risk: rigorous  # lightweight | standard | rigorous; see impl-plan SKILL.md, Review policy
triggers: [public-contract, security]
design_review: { status: waived, rounds: 1, last: 2026-12-10 }
approved: 2026-12-10
adr_review: null
---

# Discoverable tool contracts in eager and dynamic modes

## Summary

Programs such as mx-knowledge must call MCP providers (ScanScribe, Pandoc, MixSearch, MX
Transcription) without an LLM reading prose. Issue #3 asks the kit to define that contract
first. An audit of FastMCP 4.1.3 (notes.md#audit-summary) found most of it already works:
`search_tools` returns the same schemas as `tools/list`, and `call_tool` relays results and
visibility rules unchanged. Error *text* differs between modes, so clients must branch on
`isError`, never on prose. Two gaps remain. No one validates `structuredContent` on the server,
so a malformed payload can arrive as a success. And some tool names can't be found by exact-name
search. Phase 01 pins what works with tests over three transports. Phase 02 adds an always-on
validator and exact-name-first search. Phase 03 documents the contract, a typed example, a client
recipe and a schema versioning policy, and prepares 0.4.0. Main risk: payloads that break their
own schema fail in both modes, so 0.4.0 ships as breaking, after a release candidate.

```text
client ─ search_tools(name) ─▶ exact name first (D2) ─▶ same entry as tools/list (R1)
client ─ tools/call or call_tool ─▶ service middleware ─▶ kit validator, innermost (D3) ─▶ tool
                                                              │ breaks outputSchema
                                                              ▼
                                isError: true, error.code = output_validation_failed (R4, R6)
```

## Why

- Four providers and one consumer wait on this baseline (Links); without it, each invents its own.
- Since 0.3.0 the default is dynamic mode. The MCP SDK client then can't check a proxied result
  against the real tool's `outputSchema`. A tool annotated `-> Person` that returns
  `{"nickname": 5}` arrives as `isError: false` (notes.md#a3). FastMCP never checks on the server.
- No exact-name search finds a tool whose name has no token of 2+ characters, such as `q`. For
  other names, ranking first is likely, not guaranteed (notes.md#a6).
- No test pins what works. Of the 77 tests on `main`, none asserts `outputSchema`, structured
  errors or authorized callers, or checks a call result over stdio or HTTP.

## What changes

- New protocol-level contract tests, run in-memory, over Streamable HTTP and over stdio.
- **BREAKING:** a typed tool's result that breaks its schema becomes an error result, in both
  modes. Eager-mode MCP SDK clients get `isError: true` instead of a client-side `RuntimeError`.
- `search_tools` puts a tool whose name equals the query first.
- `fastmcp` is capped below 4.3, and CI gains a job at the highest allowed versions (D8).
- `translate_text` in the translation example returns its typed `TranslateResponse`. A new
  `examples/contract_client.py` shows a programmatic client.
- New `docs/CONTRACT.md`: contract, authoring, client recipe, errors, versioning, limits and
  migration from 0.3. README, ARCHITECTURE and CHANGELOG are updated for 0.4.0.

### Non-goals

- Provider schemas, idempotency, artifact lifecycle, and any change to provider repositories.
- A kit-mandated success envelope, or a parallel RPC protocol: issue #3 forbids both.
- Rewriting FastMCP's own error results (unknown tool, bad arguments, raised exceptions).
- Security hardening beyond keeping hidden tools hidden, such as masking exception text
  (`mask_error_details`). Issue #3 leaves it to separate work; CONTRACT.md lists it as a limit.

## Terms

- **The kit**: mcp-service-kit, the library providers build their MCP servers on.
- **Eager mode**: `MCP_TOOL_DISCOVERY=eager`; `tools/list` advertises every tool the caller sees.
- **Dynamic mode**: the default. `tools/list` shows only the reserved tools, and clients find
  the rest through `search_tools`.
- **Reserved tools**: `search_tools`, `call_tool` and `get_instructions` (the service's detailed
  instructions, pinned in the list). Startup fails if a service tool takes one of these names.
- **`service_version`**: the provider's own release, set on its server class. FastMCP sends it
  to clients as `serverInfo.version`.
- **Mounted server**: a FastMCP server added to another with `mount()`; its tools get a prefix.
- **Contract** (of one tool): its name, `inputSchema`, `outputSchema` when declared, and the
  shape of its `CallToolResult`: `content`, `structuredContent` and `isError`.
- **Typed tool**: a tool with an `outputSchema`, derived from its return annotation or given as
  `output_schema=`. A non-object return gets a **wrapped schema**: `{"result": …}`, marked
  `x-fastmcp-wrap-result`.
- **Legacy tool**: a tool without an `outputSchema`.
- **Searchable tool**: a tool the caller may see that is not a reserved tool.
- **Direct call**: `tools/call` with the tool's own name. **Proxied call**: `tools/call` of
  `call_tool` with `{name, arguments}`.
- **Error result**: a `CallToolResult` with `isError: true`, meaning the tool call failed. A
  JSON-RPC error means a protocol or transport failure instead.
- **Input request**: a result in which a tool asks the client for input (MCP SEP-2322).
  **Task acknowledgement**: what a task-augmented call returns instead of a tool result.
- **Hidden tool**: a tool the caller lacks the `auth=` scope for, a disabled tool, or an
  app-only tool (`meta.ui.visibility = ["app"]`). App-only tools are hidden only from
  `search_tools` and `call_tool`. On stdio FastMCP runs no `auth=` checks (notes.md#a5).
- **Programmatic client**: a client that reads JSON fields only, never prose (mx-knowledge).

## Requirements

### R1 · Search shows the same contract as tools/list

A tool's `search_tools` entry in dynamic mode must equal its `tools/list` entry in eager mode.
- **Given** a tool returning a nested model with optional fields, **when** it is listed in eager mode and searched in dynamic mode, **then** the two entries are equal, `outputSchema` included.
- **Given** a recursive model whose schema keeps `$defs` and `$ref`, **when** it is listed and searched, **then** the entries are equal.
- **Given** a tool returning a scalar, **when** it is listed and searched, **then** both entries have the same wrapped schema.
- **Given** a legacy tool, **when** it is listed and searched, **then** neither entry has an `outputSchema`.
- **Given** a typed tool on a mounted server, **when** it is listed and searched, **then** the entries are equal.

### R2 · An exact-name search returns that tool first

When a search query, trimmed of surrounding whitespace, equals a searchable tool's name exactly (case-sensitive), that tool must be the first result.
- **Given** a searchable tool named `q`, **when** a client searches for ` q `, **then** the first result is `q`.
- **Given** tools `get_person` and `get_person_history` on a server with `tool_search_max_results=1`, **when** a client searches for `get_person`, **then** the only result is `get_person`.
- **Given** a query that equals no tool name, such as `Get_Person`, **when** a client searches, **then** the results equal FastMCP's BM25 results.

### R3 · A proxied call returns the direct call's result

A proxied call must return the same `content`, `structuredContent`, `isError` and `_meta` as a direct call of the same tool.
- **Given** a typed tool with nested optional fields, **when** it is called directly and through `call_tool`, **then** the two results are equal.
- **Given** tools returning an empty page, `None` and a scalar, **when** each is called both ways, **then** the results are equal.
- **Given** a tool returning text plus an embedded resource, **when** it is called both ways, **then** both results carry the same two content blocks.
- **Given** a tool returning an error result with `structuredContent`, **when** it is called both ways, **then** both results keep that `structuredContent` and `isError: true`.

### R4 · Malformed structured output is never a success

A successful result whose `structuredContent` is missing or breaks the tool's `outputSchema` must reach the client as an error result.
- **Given** a tool declaring `Person` that returns `{"nickname": 5}`, **when** it is called directly in eager mode, **then** the client gets `isError: true`.
- **Given** the same tool, **when** it is called through `call_tool` in dynamic mode, **then** the client gets `isError: true`.
- **Given** a typed tool that returns a `ToolResult` with no `structuredContent`, **when** it is called, **then** the client gets `isError: true`.
- **Given** a tool whose explicit `output_schema` is not a valid JSON Schema, **when** it is called, **then** the client gets `isError: true`, not a JSON-RPC error.

### R5 · Only plain successful results of typed tools are validated

The kit must validate a result only when the tool declares an `outputSchema` and the result is a tool result with `isError: false`, not an input request or a task acknowledgement.
- **Given** a legacy tool returning a dict, **when** it is called, **then** the result reaches the client unchanged.
- **Given** a typed tool returning an error result whose `structuredContent` breaks its schema, **when** it is called, **then** the result reaches the client unchanged.
- **Given** a typed tool that returns an input request, **when** a client calls it in the default protocol era, directly and through `call_tool`, **then** the client receives the input request.
- **Given** a task acknowledgement coming back through the middleware, **when** the validator sees it, **then** it returns it unchanged.

### R6 · Validation failures carry a stable error code and the original payload

A validation failure's `structuredContent` must be `{"error": {"code": "output_validation_failed", "message": …, "details": {"structured_content": <original or null>}}}`.
- **Given** a malformed result, **when** the tool is called directly or through `call_tool`, **then** `error.code` is `output_validation_failed` and `error.details.structured_content` equals what the tool returned.

### R7 · Tool failures are error results in both modes

A failure inside a tool call must reach the client as `isError: true` in both modes, never as a success.
- **Given** a tool that raises `ToolError`, **when** it is called directly and through `call_tool`, **then** both results have `isError: true`.
- **Given** a tool that raises an unexpected exception, **when** it is called both ways, **then** both results have `isError: true`.
- **Given** invalid arguments, **when** the tool is called both ways, **then** both results have `isError: true`.
- **Given** a name that matches no tool, **when** it is called both ways, **then** both results have `isError: true`.

### R8 · Hidden tools are unreachable through discovery

A hidden tool must be absent from `search_tools` results and refused by `call_tool`.
- **Given** an anonymous caller in-memory or over HTTP and a tool restricted by `auth=`, **when** the caller searches for its exact name and calls it through `call_tool`, **then** search returns nothing and the call is an error result.
- **Given** a disabled tool, **when** it is searched by exact name and called through `call_tool`, **then** search returns nothing and the call is an error result.
- **Given** an app-only tool, **when** it is searched by exact name and called through `call_tool`, **then** search returns nothing and the call is an error result.
- **Given** an `auth=`-restricted tool on a mounted server and an anonymous HTTP caller, **when** it is searched and proxied, **then** search returns nothing and the call is an error result.
- **Given** an HTTP caller whose token has the required scope, **when** it searches for the restricted tool and calls it through `call_tool`, **then** the tool is found and runs.
- **Given** eager mode and an anonymous HTTP caller, **when** it lists tools and calls the restricted and disabled tools directly, **then** neither is listed and both calls are error results.

### R9 · A programmatic client needs no prose

A client must be able to discover, call and validate a typed tool using only `name`, `inputSchema`, `outputSchema`, `structuredContent` and `isError`, over stdio and Streamable HTTP.
- **Given** the translation example in dynamic mode over stdio, **when** `examples/contract_client.py` searches for `translate_text` by name, calls it through `call_tool` and validates the result, **then** validation passes without reading any text content.
- **Given** the same server over Streamable HTTP, **when** the client runs, **then** validation passes.
- **Given** the server in eager mode, **when** the client reads the schema from `tools/list` and calls the tool directly, **then** validation passes.

### R10 · Existing tests pass unmodified

Every test on `main` at `8db0ecb` must pass after each phase without being edited.
- **Given** the 77 passing tests, among them discovery, initialize-guidance, reserved-name, middleware-order, elicitation and authorization tests, **when** the suite runs after each phase, **then** all 77 pass unmodified.

### R11 · The provider release is identifiable

The `serverInfo` a client receives must carry the server's name and `service_version`.
- **Given** a server named `contract` with `service_version` `1.4.0`, **when** a client connects in either protocol era, **then** `client.server_info` has name `contract` and version `1.4.0`.

### R12 · A validation message is short and points at the fault

A validation failure's `error.message`, also sent as the text block, must name the tool and the failing JSON path in at most 500 characters.
- **Given** a malformed result whose failing field holds a 10 kB string, **when** the tool is called, **then** the message names the tool and the path and is at most 500 characters.

## Decisions

### D1 · Keep FastMCP's native search and serializer for discovery
Search entries already equal `tools/list` entries for nested, recursive, wrapped and mounted
schemas (notes.md#a1). The kit keeps them and pins them with tests (R1). Rejected: a custom
serializer (duplicates upstream to fix nothing); FastMCP's compact text serializer (drops the
raw schemas programs need).

### D2 · An exact-name match ranks first, through a small search subclass
Subclass `BM25SearchTransform` and override `_search`. If the trimmed query equals a searchable
tool's name, return that tool first, then the BM25 results without it, capped at `max_results`.
`_search` only receives searchable tools, so visibility can't widen. Rejected: a `describe_tool`
tool (another reserved tool and a second lookup path); documenting the limit only (names like
`q` stay unreachable). Details: notes.md#a6

### D3 · The kit validates each tool's own output, innermost and always on
The validator goes last in the middleware list, next to the tool. It checks what the tool
returned against the schema the tool declared, before service middleware reshapes the result.
Middleware that reshapes results must also reshape the advertised schema, as FastMCP's
`ResponseLimitingMiddleware` does. Validation runs in a worker thread. Every failure, an invalid
schema included, is returned as an error result, never raised. Rejected: outermost (it checks
schemas the client never saw); an opt-out flag (a provider fixes its schema instead). Details:
notes.md#validation-mechanics-d3

### D4 · isError is the failure signal; the error shape is recommended, not required
FastMCP's error text differs between modes (notes.md#a4), so CONTRACT.md tells clients to branch
on `isError` and `error.code`, never on text. CONTRACT.md recommends `{"error": {"code",
"message", "details"?}}` for failures a provider defines, and the kit's own error uses it (R6).
`output_validation_failed` means the tool ran and its side effects happened, so a client must
not retry blindly. Rejected: rewriting FastMCP's errors into the shape (maps prose to codes); a
text-only kit error (forces prose parsing).

### D5 · One contract test service, run across three transports
Phase 01 adds one test service with a tool for each audited behavior. A fixture runs each
contract test in-memory, over Streamable HTTP and over a stdio subprocess. HTTP uses the ASGI app
in-process, with no socket, as the existing HTTP tests do. Rejected: in-memory only (issue #3
requires stdio and HTTP); a test file per transport (the same assertions three times).

### D6 · The translation example becomes the sample typed tool
`translate_text` returns the `TranslateResponse` model that already exists, and the client recipe
drives it. Rejected: a sample only tests use (provider authors never see it); a new example
service (more code to maintain).

### D7 · Version and compatibility policy
The kit releases 0.4.0; before 1.0 a minor bump marks a breaking change. A client identifies a
provider by `serverInfo` (R11). It then fetches only the tools it uses by exact name (R2) and
compares them with the schemas it was built against. For providers: new tools and new optional
output fields are additive. Removing or renaming fields, tightening types and adding required
inputs are breaking and need a major `service_version` bump. Rejected: a kit-computed catalog
hash (reads the whole catalog); a version field in a kit envelope (see Non-goals).

### D8 · Cap FastMCP below the first unchecked minor
Set `fastmcp>=4.1.3,<4.3`: D2 and D3 rely on FastMCP internals (`_search`, its result types).
4.1.3 is audited; 4.2.8 passes the same suite with them unchanged (notes.md#fastmcp-42-check).
`min-deps` tests the floor and a new CI job the highest versions, so a breaking patch fails here
first. Each new minor needs that check and a kit release. Rejected: `<4.2` (holds back 4.2.x
users); no cap (untested versions); an exact pin (blocks patch fixes).

## Assumptions

- The kit imports `jsonschema` and `referencing` directly, so it declares both, at the floors
  `mcp` and `jsonschema` already require (`>=4.20`, `>=0.28.4`).

## Risks

- A FastMCP release changes `_search`, the serializer or result types → the cap and CI job (D8).
- Providers ship payloads that break their own schemas → the release candidate and eager-mode
  pre-check (Rollout); the error names tool and path (R12). Fix the schema, don't remove it (D7).
- Large payloads slow validation (~1 s for 50k items, notes.md#validation-mechanics-d3) → a
  worker thread keeps the event loop free.
- A client retries after `output_validation_failed` and repeats side effects → D4's no-retry
  rule, and the original payload in `error.details` (R6) for reconciling.

## Rollout & rollback

1. Merge the phases to `main`. The owner tags `v0.4.0-rc1`, published as a prerelease.
2. Each provider pins the candidate and runs its tests with the FastMCP client in eager mode,
   which already validates client-side (notes.md#a3). Failing tools get their schemas fixed.
3. The owner tags `v0.4.0`. Providers adopt it one at a time.
4. mx-knowledge relies on R2 and R6 for a provider only once that provider runs 0.4.0.

Rollback: a provider pins `v0.3.0` again and redeploys, losing validation and exact-name search,
which mx-knowledge must tolerate. There is no data, migration or server-side state.

## Open questions

- None. The engineer chose D2, D3 and D4 on 2026-12-10.

## Impact

- Packages / directories: `src/mcp_service_kit/` (`discovery.py`, `server.py`, new
  `validation.py`), `pyproject.toml`, `uv.lock`, `.github/workflows/ci.yml`, `tests/`,
  `examples/`, `docs/`, `README.md`, `CHANGELOG.md`.
- Data: none.
- Jobs / APIs: the `tools/call` results of typed tools (both modes), `search_tools` ordering, and
  the `fastmcp` version range providers can resolve.

## Links

- geosp/mcp-service-kit#3: this change. Define and enforce discoverable tool contracts.
- geosp/mcp-service-kit#1 (0.3.0): hide the catalog behind `search_tools` and `call_tool`.
- geosp/scanscribe-mcp#18, geosp/pandoc-mcp#1 and #2, geosp/mx-transcription-mcp#1,
  geosp/mcp-mixsearch#26: provider schema work waiting on this baseline.
- geosp/mx-knowledge#9: the programmatic consumer.

## Phases

| Phase | Title | Delivers | Status | Tasks |
| --- | --- | --- | --- | --- |
| 01 | Pin the native contract with protocol tests | R1, R3, R7, R8, R11 | done | 9/9 |
| 02 | Validate output, rank exact names first, cap FastMCP | R2, R4, R5, R6, R10, R12 | done | 8/8 |
| 03 | Document the contract and prepare 0.4.0 | R9 | approved | 0/7 |

## Decision log

- 2026-12-10 · D8: cap `<4.2` → `<4.3`, after FastMCP 4.2.8 passed the contract suite.
