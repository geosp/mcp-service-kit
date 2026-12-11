---
status: accepted
date: 2026-12-11
supersedes: null
plan: docs/plans/2026-12-10-discoverable-tool-contracts
---

# ADR-0004: Schema-comparison versioning — exact-name fetch, compare against built-against schemas

## Context

Dynamic mode hides the catalog, so a client cannot diff a whole `tools/list` against its
expectations cheaply, and the kit must decide how a programmatic client detects that a
provider's contract changed underneath it. Options: a kit-computed catalog hash (forces
serializing and reading the whole catalog — against the point of discovery), a version
field inside a kit result envelope (issue #3 forbids a kit envelope), or per-tool schema
comparison. Provider releases are already identifiable: `serverInfo` carries the server
name and the server's own `service_version` in both protocol eras.

## Decision

Versioning is schema comparison, not catalog hashing: a client identifies the provider by
`serverInfo`, fetches by exact name only the tools it calls, and compares their advertised
schemas with the copies it was built against. For providers the line is fixed: new tools
and new optional output fields are additive; removing or renaming tools or output fields,
tightening types, and adding required inputs are breaking and need a major `service_version`
bump. For the kit, before 1.0 a minor version bump marks a breaking change (0.4.0 is one).

## Consequences

Compatibility checking costs a handful of exact-name lookups at connect time instead of
reading a whole catalog, and it works identically in eager and dynamic mode. Providers own
their version numbers and must honour the additive/breaking line; the kit will not
enforce it. Clients keep schema copies — stale copies fail loudly at connect time rather
than silently misreading payloads. "New optional field" means the client may still not
*use* it until it widens its own schema copy deliberately.
