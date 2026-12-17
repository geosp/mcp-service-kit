# Impl review round 1 · contract
Diff: working tree including untracked files, `git diff HEAD -- . ':(exclude)docs/plans'`.
Reviewer status: completed (git command blocked in sandbox; reviewed working-tree files directly).
No Blockers.

Major findings:
- M1 `errors.py:254-272`: synthetic-target preemption before type/cause classification misclassifies AuthorizationError/RuntimeError/ToolError raised by service middleware on `call_tool` targeting `search_tools`/`call_tool`.
- M2 `errors.py:356-359`: logging failure is swallowed, returning original `tool_error` instead of R5 generic `internal_error` fallback; unit test asserts opposite.
- M3 `tests/test_contract.py:737-821`: R8 transport-wide parity not asserted across transports or all R1-R2/R5-R6 cases; only within-fixture path comparisons.
- M4 `tests/test_contract_client.py:286-320`: recipe tests for internal_error/tool_error/unknown_tool are in-memory only; unknown_tool is monkeypatched rather than wire failure; only invalid_arguments over all transports/modes.
- M5 `errors.py:132-136,280-289`: `_bounded_text` 500-character cap untested for ToolError/AuthorizationError.

Nits N1-N21: README "two guarantees" stale; ARCH/README overstate never copying provider ToolError messages; pyproject/README internals names; task 3.4 verification report absent; ADR-0006 pending; wire_dump duplicates dump; _bounded_text duplicates bounded_message; dead unknown-tool 100-char cap; synthetic details literal duplicates builder; no URL assertion; no non-invalid details absence test; real AuthMiddleware not exercised; provider `_meta` pass-through not exercised; middleware order not asserted; safe wrapper only direct cause; safe wrappers not through real core; MCPError/raw tests memory/HTTP only; proxy invalid raw input absence not asserted; implicit __context__ classification edge; no-pydantic fallback shape; external verification transcript absent.
