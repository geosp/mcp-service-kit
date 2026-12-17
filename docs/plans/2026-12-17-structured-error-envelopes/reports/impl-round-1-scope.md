# Impl review round 1 · scope and composition
Diff: working tree including untracked files, `git diff HEAD -- . ':(exclude)docs/plans'`.
Reviewer status: completed.

Major findings:
1. Synthetic-target shortcut preempted exception classification (same as contract M1).
2. AuthMiddleware ambiguous AuthorizationError for missing/disabled/auth-hidden tools conflicted with R2 unknown_tool (see resolution in reviews.md).
3. Recipe internal/tool/unknown tests not all transports/modes and unknown fabricated (same as contract M4).

Nits:
- synthetic details type `synthetic_tool` undocumented; custom validator wire coverage; URL assertion; item message cap; dead unknown 100-char branch; log cause-chain cap undocumented; implicit context inconsistency; safe-wrapper cause trust; response limiter bypass/unbounded framework error size; auth-hidden dynamic-direct coverage; protocol MCPError code; provider `_meta`; cross-transport parity; middleware-order test; retry caveat type-based; tool-name truncation; ADR pending.
All substantive items resolved or accepted in reviews.md; full verification rerun recorded in reports/verification.md.
