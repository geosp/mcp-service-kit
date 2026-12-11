---
status: accepted
date: 2026-12-11
supersedes: null
plan: docs/plans/2026-12-10-discoverable-tool-contracts
---

# ADR-0001: Exact-name tool search ranks first, via a FastMCP search subclass

## Context

A programmatic client (mx-knowledge) that already knows a tool's name must be able to find
its contract. FastMCP's `search_tools` uses BM25 ranking: relevance is a heuristic, and
tokens shorter than two characters are dropped entirely, so a tool named `q` is never
found and a keyword-stuffed neighbour can outrank the named tool. Rejected alternatives: a
`describe_tool` reserved tool (a third reserved name and a second lookup path to keep in
sync); documenting the limit only (short names stay unreachable). The search transform's
`_search(tools, query)` hook receives only the tools the caller may see, which keeps a
subclass from widening visibility.

## Decision

The kit's dynamic mode uses `ExactNameSearchTransform`, a `BM25SearchTransform` subclass:
when a query trimmed of surrounding whitespace equals a searchable tool's name
(case-sensitive), that tool is returned first, followed by the BM25 results without it,
still capped at `max_results`. Any other query gets the unmodified BM25 results.

## Consequences

A client that knows a name always finds a tool it is allowed to see, and
`tool_search_max_results=1` is usable. The kit now depends on the private
`BM25SearchTransform._search` signature and its result types: every new FastMCP minor must
re-pass the contract tests before the cap in ADR-0005 rises. Hidden tools stay hidden —
the subclass sees only the caller's filtered catalog.
