## Findings

### Major

1. **`notes.md` D4 / `plan.md` D4 and R1 — Pydantic `msg` is copied verbatim and can leak raw input values.**
   Location: `docs/plans/2026-12-17-structured-error-envelopes/notes.md:100-108`, `plan.md:93-95,164-170`.
   The plan promises `invalid_arguments` details exclude input values and URLs, but Pydantic copies custom validator text into `msg` (e.g. `Value error, bad <input>`). FastMCP avoids this at `fastmcp/server/server.py:137-147` (`_validation_error_summary`) using counts and built-in codes and mapping unknown types to `custom_error` without `msg`. The implementation needs to sanitize/replace custom `msg` and add a test whose validator message contains the input.

2. **`notes.md` D4 — documented Pydantic fields do not match actual output.** Pydantic v2 produces `type: "missing"`, `msg: "Field required"` for a missing argument; the plan example claims `missing_argument`/`Missing required argument` while Risks wants the existing `"missing"` assertion. State whether the kit normalizes `type`/`msg` or copies verbatim and guarantee the existing `"missing"` assertion.

3. **`plan.md` D3 vs Risks — chained `ToolError`s carrying FastMCP's safe actionable messages are masked as `internal_error`.** FastMCP raises intentional `ToolError` with a cause for 429 (`Rate limited by upstream API, please retry later`) and timeout (`Upstream request timed out, please retry`) at `server.py:1551-1558`, and tool timeout MCPError at `function_tool.py:494-497` is wrapped into a chained `ToolError`. Matrix should explicitly preserve or cover these safe cases.

4. **`plan.md` R2 — "when called" makes app-only refusal conflict with existing documented direct-call behavior.** `docs/CONTRACT.md:243-246`, `tests/test_contract.py:428-433` require a direct `tools/call` of an app-only tool to succeed. Scope the refusal scenario to discovery/proxy calls for app-only tools, and direct/proxy for disabled/auth-hidden tools.

### Nit

- `plan.md` Terms vs `discovery.py:27-31,191-209`: reserved discovery tools include `get_instructions`, but `RESERVED_TOOL_NAMES` omits it, and only `search_tools`/`call_tool` raise FastMCP's synthetic ValueError (`base.py:375-378`).
- `notes.md` D1 lines 42-43: "service middleware sits outside it" is backwards; list order is outermost-first and service middleware is inside, caught because normalizer wraps the chain.
- `notes.md` D1 lines 29-31: core raises `NotFoundError`, not `DisabledError`, for disabled tools in FastMCP 4.1.3 (`server.py:935-966,1493-1494`); classification still covers it.
- `phases/01-normalize-and-document.md:25-27` vs `notes.md:65-68`: state one source of truth for shared helper/re-exports to avoid circular import wording.
- `phases/01-normalize-and-document.md:30-32`: synthetic-proxy classification guard must be active only in dynamic mode because eager mode can host a real `call_tool` tool (`tests/contract_service.py:356-369`).
- `phases/01-normalize-and-document.md:37-48`: R3 service-middleware exception scenario not explicitly exercised by a contract test; add service middleware raising and assert internal_error plus redacted log.
- `plan.md` R7 / task 2.3: end-to-end recipe against example can only exercise invalid_arguments/internal_error (unknown tool raises LookupError; example has only translate_text); specify which codes are tested against example vs contract_service.
- `plan.md:244` phase table omits task counts/delivers convention.
- `notes.md` D3 table: `MCPError` re-raise only holds for MCPError reaching middleware; most tool-raised MCPErrors other than missing-capability are converted to ToolError with MCPError cause and classified internal_error; clarify.
- `plan.md` D3/requirements: `authorization_error` has no Given/When/Then scenario; add coverage for AuthorizationError/InsufficientScopeError through middleware.
- `phases/01-normalize-and-document.md:59-62`: `plan-tool.py` is not in the repo; clarify external path or provide script.
