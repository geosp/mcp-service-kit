---
phase: 1
title: Normalize framework tool failures and document them
status: impl-reviewed
branch: feat/5-structured-error-envelopes
base: a90a076f83bff1ff1390afca984d27df0310e3fb
delivers: [R1, R2, R3, R4, R5, R6, R7, R8, R9]
design_review: { status: passed, rounds: 1, last: 2026-12-17 }
impl_review: { status: passed, rounds: 1, last: 2026-12-17 }
approved: 2026-12-17
---

# Phase 01 · Normalize framework tool failures and document them

## Goal

Every framework-level tool failure reaches clients as `isError: true` with the documented
structured envelope and stable code in eager and dynamic modes, while provider errors, success
shapes and protocol errors remain compatible.

## Tasks

### 1. Implementation

- [x] 1.1 Add `src/mcp_service_kit/errors.py`: shared envelope/constants (single source of truth;
  `validation.py` imports and re-exports existing names so there is no circular import) and
  `ErrorNormalizationMiddleware` implementing D1-D4 (R1-R7, R8). Verify: unit tests in task 2.1
  pass and `python -c "import mcp_service_kit"` works without `[redis]`.
- [x] 1.2 Wire the middleware first in the `middleware` list passed to `FastMCP(...)` in
  `create_mcp_app()` in both modes, with `proxy_name=discovery.CALL_TOOL_NAME` in dynamic mode
  and `None` in eager mode; keep the output validator last/innermost (D1, R1, R2, R4, R8).
  Verify: middleware-order test and existing output-validation tests pass.
- [x] 1.3 Add `fastmcp.utilities.exceptions`/exception-class internals note to `pyproject.toml`'s
  FastMCP cap comment and the FastMCP-internals notes (R3, D3, D6). Verify: comment names the
  new dependencies and `uv lock --check` passes.

### 2. Tests

- [x] 2.1 Add `tests/test_errors.py` unit tests for classification, sanitized details (custom
  validator input, nested mapping keys, URL/raw input exclusion), numeric caps, 500-character
  message cap, redacted kit log line, fail-safe fallback, safe FastMCP 429/timeout wrappers,
  protocol `MCPError` re-raise, `AuthorizationError`/`InsufficientScopeError`, provider/error/
  success pass-throughs and non-ToolResult values (R1-R8, D2-D5). Verify: `uv run pytest
  tests/test_errors.py` passes; each test fails if its rule is reverted.
- [x] 2.2 Extend `tests/contract_service.py` and `tests/test_contract.py` on the module-scoped
  in-memory, Streamable HTTP and real stdio fixtures, in both modes and direct/proxied paths,
  for missing/wrong arguments, invalid proxy args/synthetic target, unknown/hidden/disabled/
  app-only targets, crash redaction, raised Provider ToolError, service middleware raising,
  authorization middleware failure, provider structured errors and output-validation parity
  (R1-R8). Verify: `uv run pytest tests/test_contract.py` passes on all transports.
- [x] 2.3 Add protocol-level tests: raw malformed JSON-RPC and malformed `tools/call` params
  return JSON-RPC errors, missing client capability `MCPError` re-raises unchanged, and HTTP
  auth rejection stays 401 without a tool-result envelope (R7). Verify: focused tests pass and
  assert raw response shapes.
- [x] 2.4 Add client-recipe tests for `ContractError` codes (`invalid_arguments`,
  `unknown_tool`, `internal_error`, `tool_error`) reachable against the example and
  `contract_service.py` over all transports and modes (R8, R9). Verify: `uv run pytest
  tests/test_contract_client.py` passes.
- [x] 2.5 Run the existing suite and confirm no success/schema/discovery regression; update
  existing tests only where old error text is intentionally superseded, keeping contract
  assertions (R4, R8). Verify: full `uv run pytest` passes.

### 3. Docs, release and verification

- [x] 3.1 Update `docs/CONTRACT.md` Errors/Limits/Migration sections (all codes, envelope,
  details caps, pass-throughs, retry caveat, protocol exceptions, redaction and residual server
  log risk) (R9, D2-D6). Verify: doc excerpts match tested behavior and links resolve.
- [x] 3.2 Update `docs/ARCHITECTURE.md`, `README.md` ("Upgrading from 0.4" and error-envelope
  summary), `CHANGELOG.md` (`0.4.1`), and `examples/contract_client.py` docstrings/behavior
  for the new codes (R9, D6). Verify: docs agree with CONTRACT and recipe tests.
- [x] 3.3 Create `docs/adrs/0006-framework-failures-use-structured-error-codes.md` at close,
  superseding ADR-0003's text-only clause while preserving its isError-first rule, and record
  the ADR review in `reviews.md` without editing earlier ADRs (R9, D6). Verify: ADR links resolve
  and the installed impl-plan `plan-tool.py check/status` passes.
- [x] 3.4 Run repository gates: `uv run ruff check`, `uv run pytest`, wheel build and clean-venv
  import without `[redis]`, and record exact counts/results in the plan reports (R1-R9).
  Verify: all commands exit 0.
- [ ] 3.5 Commit the branch, push it, and open a pull request referencing issue #5 (do not
  merge). Verify: PR body references #5, includes verification results and review status.

## Rollout

The owner tags `v0.4.1` after merge; no data migration, cache flush or feature flag is required.
