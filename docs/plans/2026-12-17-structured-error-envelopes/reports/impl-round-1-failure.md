# Impl review round 1 · failure
Diff: working tree including untracked files, `git diff HEAD -- . ':(exclude)docs/plans'`.
Reviewer status: completed.
No persistent state, workflows or batch units: middleware/per-call, app wiring, one-shot client script.
Findings:
1. Major — synthetic preemption (same as contract M1).
2. Major — logging failure swallowed returns original code, contradicts R5/D3 (same as M2).
3. Nit — fail-safe fallback itself calls unguarded `bounded_message`, `ToolResult`, tool_name extraction; bounded_message failure escapes.
4. Nit — synthetic details type `synthetic_tool` undocumented vs CONTRACT "Pydantic code or custom_error".
5. Nit — safe-wrapper and unchained ToolError checks use immediate `__cause__`, while `_walk_causes` follows `__context__`; implicit context edge.
6. Nit — cross-transport R8 parity not asserted (same as M3).
7. Nit — recipe failure tests not all transports/modes, unknown_tool fabricated (same as M4).
8. Nit — middleware-order test absent.
9. Nit — no cancellation-propagation test and no >500-char ToolError/AuthorizationError cap test (same as M5).
10. Nit — protocol MCPError test does not assert raw error code/-32021 or MCPError identity.
