## From the Summary

The change adds an outermost `on_call_tool` middleware that catches framework tool failures and returns one documented structured error envelope, `{"error": {"code", "message", "details"?}}`, with stable codes for invalid arguments, unknown tools, and internal failures. It exists because clients currently receive text-only `isError: true` results and must parse prose to branch on failure type. The main risk is losing useful diagnostics or altering an existing error path, which the Summary says bounded safe messages, server-side class-name logging, and transport-wide parity tests address, with no breaking contract change intended.

## From the whole plan

The kit will normalize framework-level tool failures into bounded structured error results using stable codes (for example `invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error`, `authorization_error`), while leaving provider results, `output_validation_failed`, success payloads, and protocol-level failures unchanged. It also requires transport-wide parity tests, updated contract documentation, migration notes, and a `0.5.0` minor release. The motivation is that FastMCP's text-only failures expose raw inputs, validation details, and unexpected exception text, while deterministic consumers need machine-readable codes. The plan promises no breaking contract change because error text was previously outside the contract and structured content is only added.

## How the existing system works, per this plan

FastMCP currently reports missing or invalid arguments, unknown tools, and unexpected exceptions as `isError: true` results with text only and no `structuredContent`. Direct and proxied calls can differ in message text, and error text can echo raw input values, Pydantic URLs, or the exact exception message and secrets. Deterministic consumers such as `mx-knowledge` must branch on `isError` and `structuredContent.error.code` and currently special-case missing codes. The kit already has an output validator producing `output_validation_failed` with an error envelope and a 500-character bound, and provider-returned `ToolResult` error results already carry their own structured codes. ADR-0003 deliberately left FastMCP's text-only failures outside the contract, and the kit already supports eager and dynamic discovery over in-memory, Streamable HTTP, and stdio transports.

## Summary vs plan

- **Major — Summary vs Requirements R5:** The Summary omits the protocol-level carve-out that `MCPError` is re-raised, malformed JSON-RPC stays a JSON-RPC error, and HTTP auth rejection is unchanged; without that, readers could infer that all failures become tool-result envelopes.
- **Major — Summary vs What changes/D3:** The Summary cites only invalid arguments, unknown tools, and internal failures, but the plan publishes five codes including `tool_error` and `authorization_error`.
- **Major — Summary vs R7/D6/What changes:** The Summary says no breaking change is intended but omits the `0.5.0` release, migration guidance, changed error text, contract/README/CHANGELOG updates, new ADR, and client example scope.
- **Major — Summary vs Risks:** The Summary says bounded safe messages, class-name logging, and parity tests address hiding useful diagnostics or changing an error path; the plan's actual mitigation for hiding diagnostics is preserving intentional `ToolError` and `AuthorizationError` messages, while parity tests address cross-transport consistency.
- **Nit — Summary vs R4/D5:** The Summary says provider results and `output_validation_failed` keep their exact structured content, but the plan preserves `isError`, `content`, `structuredContent`, and `meta`, and includes text-only legacy provider errors.
- **Nit — Summary vs Risks:** The Summary lists only hiding diagnostics and changing an error path, while the plan also names middleware-ordering changes, tests branching on old wording, and raw FastMCP tracebacks remaining in server logs.
- **Nit — D3:** "A wrapped `ToolError` inherits a known cause..." including `cause` is ambiguous.
- **Nit — Rollout & rollback:** "No data migration or cache flush is required" mentions a cache the plan never introduces elsewhere.
- **Nit — R4, D5, and Non-goals:** All three state that provider-returned results pass through unchanged.
- **Nit — R5 and D3:** Both state that `MCPError` is re-raised unchanged.
- **Nit — R2/R4/Discovery:** "discovery modes", "auth-hidden", "app-only", "synthetic discovery tool", "legacy", "mounted", and "reserved discovery tools" are used without definitions for some.
- **Nit — D3/R2:** Special handling for reserved discovery names and discovery-refused tools raises exceptions without identifying which exception those cases raise.
- **Nit — Assumptions/Risks:** "max-deps job", "owner tags", and "provider" are referenced without explanation.
- **Nit — Phases:** Phase 01 lists 0/0 tasks in snapshot because read before phase file load; plan overview lacks task-level mechanism.
- **Nit — R1/D2/D4:** 500-character bound repeated; details count/length caps lack numeric limits.
- **Nit — Readability:** Several long or dense sentences in R1, D2, D3, D5, R2, R3, R4, R7.

## Sections I could not paraphrase

None. Every content-bearing section was paraphrasable; the Decision log section is empty, containing only a heading.

## Unexplained project-specific terms, components, and decisions

- `output_validation_failed` is referenced as existing but not defined in Terms (deferred to the Issue #3 plan).
- `ContractError` and `examples/contract_client.py` are used without definition.
- `mx-knowledge` and `MixSearch` are named without explanation.
- `ValidationError`, `NotFoundError`, `DisabledError`, `AuthorizationError`, `ToolError`, `MCPError` are used as classification inputs without layer origin.
- "provider" boundary is implied but not defined.
- "service middleware" is used without defining it separately from FastMCP middleware.

## Places where the parts do not connect

- **Major — What changes/D3 vs R1–R7:** `authorization_error` has no requirement or test.
- **Major — D4 vs R4/D2:** "Only `invalid_arguments` carries details" conflicts with existing `output_validation_failed` details.
- **Major — D3 vs Risks:** wrapped `ToolError` inheriting `AuthorizationError` is not preserved.
- **Major — D3/R2:** special reserved-name/discovery-refused cases not tied to exception types in D3.
- **Major — R2 vs Terms:** Terms defines three reserved discovery tools including `get_instructions`, yet R2's Given covers only `search_tools` and `call_tool`; R2 says "synthetic discovery tool" instead of defined term.
- **Major — Readability:** R2, R3, R4 main statements each hold more than one rule.
