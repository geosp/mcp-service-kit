---
phase: 3
title: Document the contract and prepare 0.4.0
status: done
branch: feat/3-discoverable-tool-contracts
base: f016b68e98ea2bbbd953ed46536d2ea895f14dc7
delivers: [R9]
design_review: { status: passed, rounds: 1, last: 2026-12-10 }
approved: 2026-12-10
impl_review: { status: passed, rounds: 2, last: 2026-12-11 }
---

# Phase 03 · Document the contract and prepare 0.4.0

## Goal

A provider author can declare a typed tool, and a client author can discover, call and validate
it with no LLM, both by following `docs/CONTRACT.md`. A test runs the client recipe on both
transports (R9). The CHANGELOG is ready for the owner to tag `v0.4.0-rc1`.

## Tasks

### 1. Sample tool and client

- [x] 1.1 Make `translate_text` in `examples/translation/features/translate/tool.py` return the
  existing `TranslateResponse` instead of `Dict[str, Any]` (D6). Verify: in eager mode,
  `tools/list` shows an `outputSchema` with the model's fields.
- [x] 1.2 Add `examples/contract_client.py`. It takes a connected `Client` as an argument, so a
  test can pass one for in-process HTTP. It then:
  - in dynamic mode, searches for a tool by exact name, reads its `outputSchema`, calls it
    through `call_tool`, and validates `structuredContent` with `jsonschema`;
  - in eager mode, reads the schema from `tools/list` and calls the tool directly;
  - branches on `isError` and `structuredContent.error.code` only, never on text (R9, D4).

  Verify: a test runs it against the translation example over stdio and over Streamable HTTP in
  dynamic mode, and in eager mode. Every run passes.

### 2. Documentation

- [x] 2.1 Write `docs/CONTRACT.md`. Verify: every code sample in it runs, or matches the tested
  example. It covers:
  - the contract (Terms in plan.md);
  - provider authoring: a Pydantic return, an explicit `output_schema=`, legacy tools, and
    structured error results (D4);
  - the client recipe from 1.2;
  - error semantics: `isError` versus JSON-RPC errors, FastMCP's text-only errors, and that
    `output_validation_failed` means the tool ran (D4);
  - visibility, including app-only tools and the stdio trust model (notes.md#a5);
  - the versioning policy (D7) and the supported FastMCP range (D8);
  - limits:
    - task results, and calls by a name `get_tool()` can't resolve (such as a hashed one), are
      not validated;
    - validation time is outside the tool timeout;
    - `mask_error_details`;
    - the mounted-server limit the README already documents, and that a mounted child's own
      middleware runs inside the validator, so result-reshaping middleware belongs on the kit
      server;
    - middleware that reshapes results must reshape the schema (D3), and a response limiter
      reshapes validation error results too, dropping `error.code`;
    - middleware added to the app after `create_mcp_app()` returns runs inside the validator;
  - migration from 0.3: the eager-mode pre-check from Rollout & rollback, fixing schemas
    rather than removing them, and clearing response caches filled under 0.3;
  - a "what FastMCP provides / what the kit adds" table from notes.md#audit-summary.
- [x] 2.2 README: add a "Tool contracts" section linking CONTRACT.md, and an "Upgrading from 0.3"
  note. Correct the discovery section's "returns exactly what a direct call returns" to mention
  validation. Verify: links resolve, and nothing contradicts CONTRACT.md.
- [x] 2.3 ARCHITECTURE: add the validation middleware, its innermost position and the exact-name
  search to "Building the FastMCP app". Verify: the described order matches `create_mcp_app()`.

### 3. Release preparation

- [x] 3.1 Add a CHANGELOG `0.4.0` entry. Verify: every behavior change from phases 01–02 has a
  line.
  - **Breaking:** output validation (R4), including eager-mode SDK clients now receiving
    `isError: true`, and the `fastmcp<4.3` cap (D8).
  - **Added:** exact-name search (R2), CONTRACT.md, the typed example, and the client recipe.
- [x] 3.2 Run the whole suite and lint, and build the wheel. Verify: `uv run pytest`,
  `uv run ruff check` and `uv build` pass. After merge, the owner follows Rollout & rollback:
  `v0.4.0-rc1` first, then `v0.4.0`.
