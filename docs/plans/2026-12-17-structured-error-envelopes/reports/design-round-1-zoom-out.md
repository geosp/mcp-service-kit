## 1. Root cause
Outermost middleware is right boundary. Major: invalid_arguments details can still echo raw input values via Pydantic loc mapping keys and custom validator msg. Pydantic keeps input-derived text; FastMCP `_validation_error_summary` avoids this (`server.py:137-147`). Nit: scope R2 refusal to discovery/proxy for app-only tools (`CONTRACT.md:243-246`, `test_contract.py:428-433`).

## 2. Simplicity
Nit: `authorization_error` published with no requirement/test; add scenario or drop.
Nit: D4 "Only invalid_arguments carries details" contradicts existing `output_validation_failed` details; qualify.

## 3. Placement
Nit: one-way dependency between errors.py and validation.py re-exports needs specifying.
Nit: `plan-tool.py` is external, not in repo.

## 4. Failure modes
Major: wrapped FastMCP actionable ToolErrors (429/timeout) classified internal_error, contradicts Risk mitigation (`server.py:1551-1558`, `function_tool.py:494-497`).
Major: ErrorNormalizationMiddleware needs fail-safe fallback if classification/envelope/logging raises, else JSON-RPC -32603 escapes (`mcp_operations.py:252-272`, validation.py:127-129).
Major: Risk #4 says kit log redaction mitigates raw FastMCP tracebacks but does not; make accepted residual risk or operational mitigation.
Major: R2 conflicts with app-only direct call success.
Nit: service-middleware raise needs transport-wide test.
Nit: retry safety for internal_error/tool_error unspecified; document side effects/do not retry blindly.
Nit: numeric caps for details missing.
Nit: get_instructions reserved but not synthetic.
Nit: notes D1 service middleware ordering wording backwards.

## 5. Rollout
Major: 0.5.0 additive conflicts with ADR-0004/CONTRACT "before 1.0 a minor bump marks a breaking change"; either update policy/ADR or use allowed scheme.
Major: Rollout missing deploy order (kit release -> provider upgrade -> client adoption) and clients must tolerate absent code during rollout.
Nit: ADR-0005 audited internals list needs new exception classes/utilities.
Nit: R6 parity omits `_meta` although CONTRACT promises proxied equals direct on `_meta`.
