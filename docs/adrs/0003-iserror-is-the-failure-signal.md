---
status: accepted
date: 2026-12-11
supersedes: null
plan: docs/plans/2026-12-10-discoverable-tool-contracts
---

# ADR-0003: isError is the failure signal; the error envelope is recommended, not enforced

## Context

FastMCP reports tool failures as `isError: true` results whose text differs between call
paths (a proxied failure prefixes the message), and structured error `structuredContent` is
preserved unchanged. A programmatic client must therefore branch on the flag, never on
prose. For failures a provider defines, the kit could enforce one error JSON shape, rewrite
FastMCP's own failures into it, or leave the shape to convention. Rejected alternatives:
rewriting FastMCP's errors into the shape (mapping prose to codes is guesswork, and it
fights every FastMCP release); a text-only kit error (forces clients to parse prose).

## Decision

`isError: true` is the only required failure signal. `docs/CONTRACT.md` *recommends*
`{"error": {"code": …, "message": …, "details": {…}?}}` inside `structuredContent` of an
error result; providers may use any codes. The kit's own failure follows the recommendation
and fixes one code with contract meaning: `output_validation_failed`, which means the tool
already ran (its side effects happened), so clients must not retry blindly and should use
`error.details.structured_content` to reconcile.

## Consequences

Clients stay simple and honest: check the flag, optionally the code, never the text.
Error codes are a provider's namespace, so cross-provider tooling treats an absent code as
"no machine-readable reason" rather than guessing. The kit carries an obligation: its
`output_validation_failed` payload shape (capped message naming tool and JSON path,
original payload in `details`) is a durable field contract — changing it is breaking.
FastMCP's text-only failures remain outside the contract on purpose.
