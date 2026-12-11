---
phase: 1
title: Pin the native contract with protocol tests
status: done
branch: feat/3-discoverable-tool-contracts
base: 8db0ecbf8064edce11dcaa78dc2407a6336a9d78
delivers: [R1, R3, R7, R8, R11]
design_review: { status: passed, rounds: 1, last: 2026-12-10 }
approved: 2026-12-10
impl_review: { status: passed, rounds: 1, last: 2026-12-10 }
---

# Phase 01 · Pin the native contract with protocol tests

## Goal

Every capability the audit found working (notes.md#audit-summary) is asserted on the wire:
in-memory, over Streamable HTTP and over stdio. This phase changes no library code. The gaps
(R2, R4) get their tests in phase 02, alongside the fix.

## Tasks

### 1. Test harness

- [x] 1.1 Add `tests/contract_service.py` (D5). It holds:
  - a `ContractService` with one tool for each audited behavior in notes.md#audit-method;
  - a `ContractServer` named `contract`, with `service_version` `1.4.0` and an optional
    `StaticTokenVerifier` from `create_auth_provider()`.

  The stdio script must be able to import the module by path, so it must not import
  `conftest`. Create `tests/test_contract.py` with a first test that lists every tool in eager
  mode, in-memory. Verify: `uv run pytest tests/test_contract.py` passes.
- [x] 1.2 Add a transport fixture to `tests/test_contract.py`. It yields a connected `Client` for
  each mode (eager, dynamic) and transport:
  - in-memory;
  - Streamable HTTP, over the ASGI app, using the pattern in
    `test_asgi_initialize_carries_bootstrap_not_detailed`;
  - stdio: extend `tests/discovery_stdio_server.py` with `PROBE_KIND=contract`, and start one
    subprocess per module and mode.

  Clients use FastMCP's default protocol era. Verify: a smoke test lists tools on all six
  combinations.

### 2. Contract assertions

- [x] 2.1 Schema parity: for every searchable tool, the eager `tools/list` entry equals the
  dynamic `search_tools` entry, compared as whole dicts (R1, D1). Verify: the test passes on all
  three transports.
- [x] 2.2 Result parity: for every probe tool that doesn't fail, and for the structured-error
  tool, the raw `call_tool_mcp` results of the direct and the proxied call are equal, compared as
  dumped dicts (R3). Verify: the test passes on all three transports.
- [x] 2.3 Failure parity: `ToolError`, a crash, invalid arguments and an unknown name each give
  `isError: true` both ways (R7). Assert only the flag, because the text differs by design
  (notes.md#a4). Verify: the test passes on all three transports.
- [x] 2.4 Visibility (R8): each case below gives no search result for the exact name, and an
  error result from `call_tool`. Verify: the tests pass.
  - anonymous `auth=`-restricted tool: in-memory and HTTP;
  - disabled and app-only tools: all three transports;
  - mounted restricted tool: HTTP;
  - eager mode, anonymous, HTTP: the restricted and disabled tools are not listed, and direct
    calls to them are error results.

  Separately, on stdio, assert that the restricted tools *are* found and run. This pins
  FastMCP's stdio trust model (notes.md#a5), so a change upstream gets noticed.
- [x] 2.5 Authorized caller: over HTTP with `StaticTokenVerifier`, a token with the `admin` scope
  finds the restricted tool by exact name and runs it through `call_tool`. A token without that
  scope doesn't find it (R8). Verify: the test passes.
- [x] 2.6 Provider identity: `client.server_info` has name `contract` and version `1.4.0`, in the
  default and the legacy protocol era (R11). Verify: the test passes on all three transports.

### 3. Close the phase

- [x] 3.1 Run the whole suite and lint. Verify: `uv run pytest` passes with every existing test
  unmodified and the suite under ~30 s, and `uv run ruff check` is clean.
