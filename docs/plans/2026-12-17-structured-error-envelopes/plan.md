---
title: Structured error envelopes for framework tool failures
status: closed
created: 2026-12-17
updated: 2026-12-17
risk: rigorous
triggers: [architecture, public-contract, security, migration]
design_review: { status: passed, rounds: 1, last: 2026-12-17 }
approved: 2026-12-17
adr_review: 2026-12-17
---

# Structured error envelopes for framework tool failures

## Summary

FastMCP reports missing or invalid arguments, unknown tools and unexpected exceptions as
`isError: true` results with text only, so programmatic clients must parse prose. The kit will
catch exceptions in an outermost `on_call_tool` middleware and return one documented envelope
with stable codes `invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error` and
`authorization_error`. Provider results and `output_validation_failed` keep their exact content,
and protocol errors stay JSON-RPC errors. Messages are bounded and sanitized; exception text is
never sent to clients. The main risk is hiding diagnostics or breaking an error path; preserved
intentional `ToolError` messages, class-name server logs and transport-wide parity tests cover
both. This is an additive `0.4.1` patch release with contract docs, migration notes and an ADR.

```text
tools/call ─▶ kit error normalizer (outermost) ─▶ service middleware ─▶ kit output validator ─▶ tool
                         │ exception or validation error                         │ malformed typed output
                         ▼                                                      ▼
             isError: true + error.code (R1-R6, R8)                  existing output_validation_failed (R4)
```

## Why

Issue #5 found framework failures from FastMCP 4.1.3 still arrive text-only. Reproduced on
2026-12-17 over the in-memory client in both discovery modes:

- eager and dynamic `add({"a": 1})` returned `isError: true` with no `structuredContent`;
  the text echoed the raw input value and Pydantic's URL;
- dynamic `call_tool({"name": "nope"})` returned text-only `Error calling tool 'call_tool':
  Unknown tool: 'nope'`, so direct and proxied messages differed;
- a tool raising `RuntimeError("secret-token=abc123 upstream body raw")` returned that exact
  secret in the client-facing text block.

`mx-knowledge` and other deterministic consumers must branch on `isError` and
`structuredContent.error.code`; they currently special-case missing codes. The framework, not
each provider, should own this normalization. ADR-0003 left FastMCP's text-only failures outside
the contract deliberately; issue #5 changes that decision for framework failures.

## What changes

- Add an outermost `ErrorNormalizationMiddleware` for `on_call_tool` and wire it in
  `create_mcp_app()` in both discovery modes and both transports.
- Publish stable codes `invalid_arguments`, `unknown_tool`, `internal_error`,
  `tool_error` and `authorization_error`; preserve provider codes and
  `output_validation_failed`.
- Sanitize client-facing messages and details: no raw input values, exception messages,
  tracebacks or upstream bodies; kit logs record only tool name, code and exception class names.
- Keep protocol-level failures (`MCPError`, malformed JSON-RPC/params, auth rejection) as
  protocol errors.
- Add unit and transport-wide regression tests (in-memory, Streamable HTTP, real stdio; eager and
  dynamic, direct and proxied), update `docs/CONTRACT.md`, README, ARCHITECTURE, CHANGELOG and the
  tested `examples/contract_client.py` recipe, and record the decision in a new ADR.

### Non-goals

- Rewriting provider-returned `ToolResult` objects, text-only or structured; providers own their
  codes and the kit preserves their results unchanged.
- Changing success payloads, output schemas, discovery, or FastMCP's protocol behavior.
- Masking server-side logs that FastMCP itself writes; the kit only redacts its own log lines.
- Adding provider-specific engines or changing downstream MixSearch code.

## Terms

- **The kit**: mcp-service-kit, the library providers build their MCP servers on.
- **Provider**: an application or service that registers MCP tools on a kit-built server.
- **Framework failure**: a failure produced by FastMCP or the kit around a tool call — argument
  validation, dispatch to an unknown/disabled/hidden tool, an uncaught tool or middleware
  exception — rather than a provider-returned `ToolResult`.
- **Error envelope**: `{"error": {"code": <str>, "message": <str>, "details": <object>?}}`
  inside `structuredContent` of an `isError: true` `CallToolResult`.
- **Discovery modes**: **eager** (`MCP_TOOL_DISCOVERY=eager`) advertises every visible tool via
  `tools/list`; **dynamic** (the default) hides the catalog behind `search_tools` and `call_tool`.
- **Direct call**: `tools/call` using the tool's own name. **Proxied call**: `tools/call` of
  `call_tool` with `{name, arguments}`.
- **Reserved discovery tools**: `search_tools` and `call_tool` (synthetic proxy names; passing
  either to `call_tool` itself is refused) and `get_instructions` (a real pinned tool when the
  service has detailed instructions).
- **Hidden tool**: a tool absent from the caller's visible catalog because of `auth=`, disabled
  tags/names, or app-only visibility. An **app-only** tool is listed for eager hosts and runs on
  a direct call in both modes; only model-facing discovery hides it.
- **Service middleware**: middleware returned by `BaseMCPServer.create_middleware()`.
- **Provider result**: a `ToolResult` returned by provider code rather than raised; provider
  **structured error** results carry their own `structuredContent.error.code`.
- **Output validation failure**: the kit's existing `output_validation_failed` error result,
  with `details.structured_content` holding the payload the tool returned.
- **Safe message**: a bounded, client-safe sentence that names no raw input value, credential,
  traceback or upstream body.
- **Client recipe**: `examples/contract_client.py`; it raises `ContractError` carrying the error
  code and details. **mx-knowledge / MixSearch**: downstream consumer and provider motivating
  this contract (Links).

## Requirements

### R1 · Invalid arguments return `invalid_arguments`

A call whose arguments fail validation returns an error result with code `invalid_arguments`, a safe bounded message, and sanitized details.
- **Given** a required argument is missing, **when** the tool is called eager-direct, dynamic-direct or dynamic-proxied on any supported transport, **then** `isError` is true, the code is `invalid_arguments`, and `details.errors` lists each top-level parameter, type and safe message without input values.
- **Given** an argument has the wrong type, a custom validator rejects a value, or the proxy's own `name`/`arguments` are malformed, **when** the call runs, **then** the code is `invalid_arguments` and no raw input value appears in `message` or `details`.
- **Given** `call_tool` targets `search_tools` or `call_tool` in dynamic mode, **when** called through the proxy, **then** the code is `invalid_arguments` and the safe message says the target is a synthetic discovery tool.

### R2 · Unknown tools return `unknown_tool`

A call to a missing, disabled or discovery-hidden tool returns `unknown_tool` without revealing whether the tool exists, including when authorization middleware refuses it ambiguously.
- **Given** a missing tool name, **when** called direct in eager or dynamic mode or through the dynamic proxy, **then** `isError` is true, the code is `unknown_tool`, and all paths return the same envelope and message.
- **Given** a disabled or auth-hidden tool, **when** called directly or through `call_tool` (including under FastMCP `AuthMiddleware`), **then** the refusal is `unknown_tool` with no existence detail.
- **Given** an app-only tool, **when** called through discovery or the proxy, **then** the refusal is `unknown_tool`; a direct `tools/call` keeps succeeding as in R4.

### R3 · Provider-raised failures retain codes and messages

A provider structured error result passes through unchanged; an unchained provider `ToolError` becomes `tool_error` with its bounded message.
- **Given** a provider returns an error result with `structuredContent.error.code` such as `quota_exceeded`, **when** called direct or proxied, **then** `isError`, `content`, `structuredContent` and `_meta` equal the provider's result.
- **Given** a provider raises FastMCP `ToolError` with no cause, **when** the call runs on any path, **then** the code is `tool_error`, the message is the bounded provider message, and the text block repeats it.
- **Given** FastMCP itself raises an intentional safe chained `ToolError` for an upstream 429 or timeout, **when** the call runs, **then** the code is `tool_error` with FastMCP's safe message rather than raw cause text.

### R4 · Output validation and success behavior stay unchanged

Typed output validation and all success behavior remain exactly as in 0.4.0.
- **Given** a typed tool's output breaks its schema, **when** called on any path, **then** the existing `output_validation_failed` code, bounded message and `details.structured_content` are unchanged.
- **Given** existing typed, legacy, app-only, mounted or discovery calls, **when** the suite runs, **then** success payloads, advertised schemas and discovery behavior are unchanged.

### R5 · Unexpected failures are `internal_error` without leaks

An uncaught exception from a tool, provider or service middleware returns `internal_error` with a generic safe message, and normalization failures fall back safely.
- **Given** a tool raises `RuntimeError("secret-token=abc123 upstream body raw")`, **when** the call runs on any transport and path, **then** the code is `internal_error`, the client result contains no exception text, traceback or secret, and all paths return the same envelope.
- **Given** classification, detail extraction, envelope construction or logging raises an unexpected error, **when** the middleware builds the result, **then** it returns a generic `internal_error` envelope instead of raising a JSON-RPC error.
- **Given** a service middleware raises an exception, **when** the call runs, **then** the client receives `internal_error` and the kit's log line names the tool, code and exception class without the exception message or traceback.

### R6 · Authorization middleware failures use `authorization_error`

An authorization failure for a resolvable tool raised by service middleware returns `authorization_error` with its safe bounded message.
- **Given** an `AuthorizationError` or `InsufficientScopeError` is raised by service middleware for a tool that resolves for the caller, **when** the call runs, **then** the code is `authorization_error`, the message is bounded, and the result is `isError: true`.

### R7 · Protocol-level failures remain protocol errors

Failures that are not tool results are never converted into structured tool results.
- **Given** malformed JSON-RPC or malformed `tools/call` params, **when** sent to the server, **then** the response is a JSON-RPC error, not an `isError` result.
- **Given** a tool raises an `MCPError` that FastMCP treats as protocol-level (for example `MISSING_REQUIRED_CLIENT_CAPABILITY`), **when** the call runs, **then** the normalizer re-raises it unchanged.
- **Given** HTTP authentication rejects a request, **when** it is sent without a valid token, **then** the HTTP auth failure is unchanged and no tool-result envelope is produced.

### R8 · Envelopes match across transports, modes and call paths

The same underlying framework failure returns identical `content`, `structuredContent`, `isError` and wire `_meta` from eager-direct, dynamic-direct and dynamic-proxied calls over in-memory, Streamable HTTP and real stdio.
- **Given** each failure case in R1-R2 and R5-R6, **when** invoked over each transport in both discovery modes, **then** the normalized fields match across transports, modes and direct/proxied paths.
- **Given** the client recipe runs in dynamic or eager mode, **when** it encounters a framework failure, **then** it raises `ContractError` carrying the documented code and optional details without reading text.

### R9 · Contract docs, migration guidance, client example and ADR are updated

Documentation, versioning notes, the reusable client recipe and the durable decision record describe the new contract and its limits.
- **Given** a reader opens `docs/CONTRACT.md`, **when** they read Errors, Limits and Migration, **then** every code, envelope field, pass-through, redaction rule, retry caveat and protocol exception is documented, and every code has a test.
- **Given** the package release notes, **when** read from the new commit, **then** CHANGELOG has a `0.4.1` entry and README has an "Upgrading from 0.4" section describing additive structured error content and changed error text.
- **Given** `examples/contract_client.py` and its tests, **when** run against the example server and contract service over all transports and modes, **then** framework failures surface as `ContractError` with `invalid_arguments`, `unknown_tool`, `internal_error` and `tool_error` codes where reachable.
- **Given** the plan is closed, **when** ADR review runs, **then** a new ADR records the framework error envelope and supersedes ADR-0003's text-only-failure clause while preserving its isError-first rule.

## Decisions

### D1 · Normalize at an outermost FastMCP `on_call_tool` middleware

Add `ErrorNormalizationMiddleware` and pass it first in the `middleware` list so it is outermost
in both modes. Rejected: overriding `FastMCP.call_tool` or wrapping every tool (private internals,
misses service middleware, duplicates FastMCP work). Details: notes.md#d1

### D2 · Reuse the existing error envelope and message bound

Return the same `{"error": {"code", "message", "details"?}}` shape and 500-character bound as
output validation, with the message repeated in `content`. Rejected: a second envelope shape
(clients would branch twice) or uncapped messages. Details: notes.md#d2

### D3 · Classify by exception type and cause chain, never by message text

Map `ValidationError` to `invalid_arguments`; `NotFoundError`/`DisabledError` to `unknown_tool`; unchained `ToolError` and FastMCP's safe 429/timeout wrappers to `tool_error`;
`AuthorizationError` to `authorization_error`; `MCPError` re-raised; other wrapped errors to
`internal_error`. Rejected: matching exception message strings (unstable, leaks secrets) and
`mask_error_details` (adds no code). Details: notes.md#d3

### D4 · Sanitize details and redact kit diagnostics

Only `invalid_arguments` among the new codes carries details: `{"tool": name, "errors":
[{"field", "type", "message"}]}` with input values, custom validator text and URLs excluded;
keep at most 20 errors, 64-character fields, 200-character item messages and 500-character results. Kit logs record tool name, code and exception class names only; FastMCP's own
logging remains outside the kit. Rejected: copying `str(exception)` or FastMCP validation text
(leaks inputs and internals). Details: notes.md#d4

### D5 · Pass provider results through unchanged

Normalization acts only on raised exceptions. Provider-returned `ToolResult` values, including
error results and text-only legacy errors, pass through; success object `structuredContent` is
never wrapped and error results are never validated against success schemas. Rejected: rewriting
provider results (breaks their codes and shapes the issue says to preserve). Details:
notes.md#d5

### D6 · Additive contract change in a 0.4.1 patch release

Framework error results gain `structuredContent`; `isError` remains true and provider codes are
untouched. Error text was outside the contract, so this is additive and ADR-0004's rule that a
minor bump marks a breaking change stays intact; release as patch `0.4.1`. Rejected: bumping a
minor (would falsely signal a breaking change) or a feature flag (the contract should be always
on). Details: notes.md#d6

## Assumptions

- FastMCP 4.1.3 through 4.2.x `on_call_tool`, exception classes and `MCPError` import path stay
  compatible; CI's max-deps job covers the upper bound.
- `mx-knowledge` can adopt the new codes without a new protocol version because they are
  additive `structuredContent` fields; clients keep tolerating an absent code while provider
  servers upgrade.
- The project owns release tagging; the PR prepares CHANGELOG/docs but does not create a tag.
- No `AGENTS.md` or `CLAUDE.md` exists; `docs/CONTRACT.md` and `docs/ARCHITECTURE.md` guide style
  and contract decisions.
- `plan-tool.py` lives in the installed impl-plan skill, not this repository.

## Risks

- Masking an exception that carried useful domain guidance → preserve intentional `ToolError`
  and `AuthorizationError` messages, and FastMCP's safe 429/upstream-timeout wrappers.
- FastMCP middleware ordering or exception internals change in a patch → outer position pinned
  by tests and ADR-0006, utilities recorded in ADR-0006 and `pyproject.toml`, plus max-deps CI.
- Existing tests expect old error wording → retain key phrases ("Unknown tool", "synthetic",
  "missing") in safe messages where those tests branch on them.
- FastMCP still logs raw tracebacks for unexpected exceptions server-side → accepted residual
  risk outside client-facing errors; CONTRACT limits document log filtering for deployments.

## Rollout & rollback

Order: tag and publish kit `0.4.1`, providers upgrade their pinned kit dependency and redeploy,
then clients adopt the new codes. Clients must keep tolerating an absent code until the provider
servers they call are upgraded. No data migration, cache flush or feature flag is required.
Rollback is redeploying the previous tag; clients then fall back to tolerating text-only errors.

## Open questions

- None

## Impact

- Packages / directories: `src/mcp_service_kit/errors.py` (new),
  `src/mcp_service_kit/validation.py`, `src/mcp_service_kit/server.py`, `tests/`,
  `examples/contract_client.py`, `docs/CONTRACT.md`, `docs/ARCHITECTURE.md`, `README.md`,
  `CHANGELOG.md`, `docs/adrs/`, `docs/plans/2026-12-17-structured-error-envelopes/`.
- Data: none.
- Jobs / APIs: `tools/call` result shape in eager and dynamic modes over stdio and Streamable
  HTTP; new stable error codes consumed by programmatic clients.

## Links

- Issue #5 — standardize structured MCP error envelopes for framework-level failures.
- [ADR-0003](../adrs/0003-iserror-is-the-failure-signal.md) — `isError` is the failure signal;
  the envelope was recommended, and FastMCP's text-only failures were outside the contract.
- [Issue #3 plan](2026-12-10-discoverable-tool-contracts/plan.md) — defines the tool contract,
  output validation and `output_validation_failed` that this plan extends.
- [MixSearch PR #27](https://github.com/geosp/mcp-mixsearch/pull/27) — provider-side structured
  errors and the downstream motivation for shared framework normalization.

## Phases

| Phase | Title | Status | Delivers | Tasks |
| --- | --- | --- | --- | --- |
| 01 | Normalize framework tool failures and document them | done | R1-R9 | 13/13 |

## Decision log

- 2026-12-17 · impl-review round 1 · R2/R6 clarified: a missing/disabled/hidden tool stays `unknown_tool` even when `AuthMiddleware` refuses it ambiguously, while an authorization denial for a resolvable tool is `authorization_error`; classification follows explicit `__cause__` links only. The change resolves a conflict between R2 and R6 without changing the plan's direction.
- 2026-12-17 · impl-review round 2 · normalization scoped to wire `tools/call` outer passes (in-process/nested exceptions preserved); proxy failures use effective target names; service-middleware `MCPError`s re-raised via request-context marker; `ErrorHandlingMiddleware` conversions unwrapped to preserve envelopes/redaction.
