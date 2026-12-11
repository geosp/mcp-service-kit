---
phase: 2
title: Validate output, rank exact names first, cap FastMCP
status: done
branch: feat/3-discoverable-tool-contracts
base: 8f92a190e7735e81c306fa2b593c77c388e34913
delivers: [R2, R4, R5, R6, R10, R12]
design_review: { status: waived, rounds: 1, last: 2026-12-10 }
approved: 2026-12-10
impl_review: { status: passed, rounds: 1, last: 2026-12-11 }
---

# Phase 02 · Validate output, rank exact names first, cap FastMCP

## Goal

Close the two gaps the audit found. Malformed structured output becomes an error result in both
modes (R4–R6, R12), and an exact-name search finds its tool first (R2). FastMCP is capped below the
first minor no kit test covers (D8). Everything phase 01 pinned still passes (R10).

## Tasks

### 1. Dependencies and CI

- [x] 1.1 In `pyproject.toml`:
  - cap `fastmcp>=4.1.3,<4.3` (D8);
  - add `jsonschema>=4.20` and `referencing>=0.28.4` (D3).

  Refresh `uv.lock`. Verify: `uv lock --check` passes. CI's existing `min-deps` job covers the
  lowest versions.
- [x] 1.2 Add a CI job to `.github/workflows/ci.yml` that mirrors `min-deps` with
  `uv sync --all-extras --upgrade` and `uv run --no-sync pytest`, on the oldest and newest
  supported Python (D8). Verify: the job's commands pass locally in a scratch environment that
  resolves `fastmcp` 4.2.x; CI confirms on the final PR.

### 2. Output validation

- [x] 2.1 Add `src/mcp_service_kit/validation.py` with an `OutputValidationMiddleware`
  (`on_call_tool`) that follows notes.md#validation-mechanics-d3 (D3, D4):
  - **pass through unchanged:** reserved tools (skipped before any lookup), names `get_tool()`
    can't resolve, input requests, any result that isn't a `ToolResult`, error results, and
    tools without an `outputSchema` (R5);
  - **validate** in a worker thread, with one compiled validator per schema, cached by canonical
    schema JSON in a bounded cache;
  - **check the schema** the way the MCP SDK does, with no remote `$ref` retrieval;
  - **on any failure**, an invalid schema included, return `ToolResult(is_error=True)` in the R6
    shape, with the R12 message (R4, R6, R12).

  Keep the module import-light, as `discovery.py` is: no `mcp_service_kit.cache`. Verify: unit
  tests for each of these, all passing:
  - a conforming result, a non-conforming one, and missing `structuredContent`;
  - a legacy tool, an error result, an input request, and a stubbed task acknowledgement;
  - a `$defs`/`$ref` schema, an invalid schema, and a remote `$ref` (no network access);
  - a 10k-item payload, and a 10 kB string at the failing path.
- [x] 2.2 In `create_mcp_app()`, add the middleware after `register_mcp_tools()`, so that it is
  last in the list and so innermost, in both modes (D3). Verify: the existing middleware tests
  pass unmodified (R10).
- [x] 2.3 Contract tests, on the phase 01 transport fixture with new tools in
  `tests/contract_service.py`. Verify: the tests pass on all three transports.
  - a malformed result gives `output_validation_failed`, with `details.structured_content` and
    the bounded message, called directly in eager mode and through `call_tool` in dynamic mode
    (R4, R6, R12);
  - legacy tools and error results reach the client unchanged (R5);
  - a typed tool's input request reaches the client both ways (R5);
  - with `ResponseLimitingMiddleware` from `create_middleware()`, a truncated typed result
    produces no `output_validation_failed`, in either mode (D3).

### 3. Exact-name search

- [x] 3.1 In `discovery.py`, subclass `BM25SearchTransform` and override `_search` per D2. Have
  `build_search_transform()` return the subclass. Verify: `test_build_search_transform_type`
  still passes.
- [x] 3.2 Contract tests for R2:
  - ` q ` (with spaces) finds `q`;
  - `get_person` beats `get_person_history` on a server with `tool_search_max_results=1`;
  - `Get_Person` returns FastMCP's own BM25 order;
  - a hidden tool's exact name returns nothing (R8 still holds).

  Verify: the tests pass on all three transports.

### 4. Close the phase

- [x] 4.1 Run the whole suite and lint. Verify: `uv run pytest` passes with every test from
  `main` and phase 01 unmodified (R10), and `uv run ruff check` is clean.
