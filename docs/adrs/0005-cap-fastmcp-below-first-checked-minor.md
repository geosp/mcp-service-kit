---
status: accepted
date: 2026-12-11
supersedes: null
plan: docs/plans/2026-12-10-discoverable-tool-contracts
---

# ADR-0005: Cap FastMCP below the first unchecked minor; test the highest versions in CI

## Context

The kit's contract features deliberately lean on FastMCP internals:
`BM25SearchTransform._search` and its result types (ADR-0001), `_requested_version` and the
result classes the validator resolves (ADR-0002). Without a bound, providers would resolve
FastMCP versions no kit test ever ran, and a breaking FastMCP patch would surface first in
a provider's production server. Rejected alternatives: `<4.2` (holds 4.2.x users behind);
no cap at all (untested versions ship silently); an exact pin (blocks legitimate patch
fixes and freezes security updates).

## Decision

The kit depends on `fastmcp>=4.1.3,<4.3`: the cap marks the first minor release no kit test
has checked. 4.1.3 is the audited floor and 4.2.8 passed the full contract suite, so the
cap may rise to `<4.3`; CI runs the whole suite at the highest allowed versions on every kit
change and weekly, and a separate `min-deps` job pins the floor. Each new FastMCP minor
requires the same check — the contract tests plus a diff of the internals above — and a kit
release before the cap rises.

## Consequences

A breaking FastMCP release fails on the kit's CI ("fails here first") instead of inside a
provider. The price is a standing obligation: someone must run the check for each new minor
and cut a kit release to lift the cap, or the ecosystem's FastMCP upgrades stall at the
bound. Weekly CI keeps the check honest even when FastMCP releases without us noticing;
GitHub pauses the schedule after 60 days of repository inactivity.
