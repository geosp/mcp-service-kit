# Verification · phase 01

Base commit before changes: `a90a076` (branch `feat/5-structured-error-envelopes`).
Baseline before changes: `uv run ruff check` clean; `uv run pytest -q` 200 passed, 1 skipped.
Reproduction before implementation: `/tmp/repro_issue5.py` over in-memory eager/dynamic showed
text-only `isError` results for missing/wrong arguments, unknown direct/proxy targets, and a
tool crash that echoed `secret-token=abc123 upstream body raw` to the client.

Final verification on 2026-12-17:

| Check | Result |
| --- | --- |
| `uv run ruff check` | All checks passed |
| `uv run pytest -q` (locked FastMCP 4.1.3, pydantic 2.14.1) | 283 passed, 1 skipped in 26.89s |
| `uv lock --check` | Resolved 84 packages |
| `uv build` | Built sdist and wheel `mcp_service_kit-0.4.1.dev0+ga90a076f8.d20261217` |
| Fresh venv wheel install without `[redis]`, `import mcp_service_kit` and `mcp_service_kit.errors` | clean import ok, FastMCP 4.2.10, `invalid_arguments` |
| Fresh venv + `[redis]` + pytest, full suite on FastMCP 4.2.10 / pydantic 2.14.4 | 283 passed, 1 skipped in 26.11s |

Notes: the one skip is the pre-existing Redis test skip when Redis is not available in the
locked dev environment; the max-deps fresh venv installed `py-key-value-aio[redis]` and still
reported the environment-dependent skip. Focused review tests also cover the review findings:
`tests/test_errors.py` (classification, redaction, caps, fail-safe, cancellation, pass-through),
`tests/test_contract.py` (R1-R8 across memory/HTTP/stdio, modes, direct/proxy, raw protocol
errors, HTTP auth, real AuthMiddleware, cross-transport wire equality, response-limiter
composition), `tests/test_contract_client.py` (recipe codes over all transports/modes), and
`tests/test_server.py` (middleware order). No source or test changes after the final runs.
