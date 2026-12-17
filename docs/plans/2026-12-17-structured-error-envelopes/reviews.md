# Reviews · Structured error envelopes for framework tool failures

## 2026-12-17 · design-review · plan and phase 01 · round 1 · passed
Reviewers: fresh reader ✅ · codebase fit ✅ · zoom out ✅
Reports: [fresh reader](reports/design-round-1-fresh-reader.md), [codebase fit](reports/design-round-1-codebase-fit.md), [zoom out](reports/design-round-1-zoom-out.md).
Mechanical check: 0 errors, 0 warnings. Lenses run: fresh-reader, codebase-fit, zoom-out (rigorous policy, full lenses).

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| F1 | Major | fresh reader | Summary omitted protocol carve-out, all five codes, `0.4.1`/docs/ADR scope and actual risk mitigations | fixed: Summary rewritten |
| F2 | Major | fresh reader | Terms omitted project terms (discovery modes, service middleware, provider, reserved tools, app-only, output_validation_failed, ContractError, mx-knowledge/MixSearch) | fixed: Terms expanded; Assumptions/Links define remaining |
| F3 | Major | fresh reader, codebase fit, zoom out | `authorization_error` published with no requirement/test | fixed: R6 added; tasks 2.1/2.2 cover it |
| F4 | Major | fresh reader, codebase fit, zoom out | `invalid_arguments` details could echo raw input via Pydantic `msg`/nested `loc` keys | fixed: D4/notes copy only top-level field and kit-owned safe labels; custom msg/input excluded; task 2.1 tests custom validator and nested mapping |
| F5 | Major | codebase fit | Pydantic example claimed `missing_argument`/`Missing required argument` while Pydantic emits `missing`/`Field required`; existing test needs "missing" | fixed: notes D4 uses type `missing`, kit-safe message "Missing required argument" and keeps "missing" assertion |
| F6 | Major | codebase fit, zoom out | Chained `ToolError`s for FastMCP 429/upstream timeout were masked as `internal_error`, against Risk mitigation | fixed: D3/notes preserve safe 429/timeout wrappers via FastMCP utilities; task 2.1 tests both |
| F7 | Major | fresh reader, codebase fit | Wrapped `ToolError` with `AuthorizationError` cause not handled; R2/R3 main statements held multiple rules | fixed: D3 cause chain includes AuthorizationError; requirements split into R1-R9 (one rule each) |
| F8 | Major | codebase fit, zoom out | R2 "when called" made app-only direct calls return `unknown_tool`, contradicting CONTRACT.md direct-call success | fixed: R2 scopes app-only refusal to discovery/proxy; R4 keeps direct success |
| F9 | Major | fresh reader | D4 "Only invalid_arguments carries details" contradicted existing `output_validation_failed` details | fixed: D4 says among new normalized codes |
| F10 | Major | zoom out | Normalizer needed a fail-safe fallback if classification/details/envelope/logging raise | fixed: R5 scenario and notes D3 require generic `internal_error` fallback; task 2.1 tests it |
| F11 | Major | zoom out | Risk #4 claimed kit log redaction mitigates FastMCP raw traceback logs | fixed: Risks records accepted residual risk and CONTRACT limit documents log filtering |
| F12 | Major | zoom out | `0.5.0` additive release contradicted ADR-0004/CONTRACT minor-means-breaking rule | fixed: D6/notes/CHANGELOG target patch `0.4.1` |
| F13 | Major | zoom out | Rollout lacked kit → provider → client order and absent-code tolerance | fixed: Rollout & rollback and notes D6 state order and tolerance |
| F14 | Nit | codebase fit, zoom out | `get_instructions` listed with synthetic reserved names though only `search_tools`/`call_tool` raise proxy ValueError | fixed: Terms/notes distinguish; guard uses `RESERVED_TOOL_NAMES` |
| F15 | Nit | codebase fit, zoom out | Notes D1 said service middleware sits outside normalizer (backwards) | fixed: notes D1 states outermost-first ordering |
| F16 | Nit | codebase fit | Notes D1 said core raises `DisabledError` for disabled tools; 4.1.3 raises `NotFoundError` via filtered `get_tool()` | fixed: notes D1 corrected; middleware still handles `DisabledError` |
| F17 | Nit | codebase fit, zoom out | Task 1.1 wording ambiguous on which module owns shared helper/re-exports | fixed: task 1.1 makes `errors.py` single source; `validation.py` imports/re-exports |
| F18 | Nit | codebase fit | Dynamic-proxy guard could misclassify eager real `call_tool` tool | fixed: task 1.2 sets `proxy_name=None` in eager mode; notes D3 |
| F19 | Nit | codebase fit, zoom out | Service-middleware exception scenario lacked transport-wide test | fixed: task 2.2 adds raising service middleware across transports/modes |
| F20 | Nit | codebase fit | Client recipe against example cannot reach unknown_tool (LookupError) and only has translate_text | fixed: R9/task 2.4 specify codes reachable against example vs contract_service |
| F21 | Nit | codebase fit | Phase table omitted Delivers/Tasks convention | fixed: phase table includes Delivers and Tasks |
| F22 | Nit | codebase fit | Notes D3 `MCPError` row needed to distinguish direct re-raise from core-wrapped `ToolError` | fixed: notes D3 explains tool-raised MCPError becomes internal_error |
| F23 | Nit | codebase fit, zoom out | Verification named `plan-tool.py` without saying it is external | fixed: Assumptions state external skill path; task 3.3 says installed impl-plan tool |
| F24 | Nit | zoom out | Retry safety for internal_error/tool_error unspecified | fixed: R9 requires CONTRACT retry caveat |
| F25 | Nit | fresh reader, zoom out | Detail caps lacked numbers; tool name/loc bounds unspecified | fixed: D4/notes specify 20 errors, 64-char field, 200-char item message, 500-char result; only top-level field |
| F26 | Nit | zoom out | ADR-0005 internals audit list not updated; cannot edit existing ADR | fixed: notes D6/task 1.3 record new internals in ADR-0006 and pyproject comment, never edit ADR-0005 |
| F27 | Nit | zoom out | R6 parity omitted `_meta` though CONTRACT promises proxied equals direct | fixed: R8 includes wire `_meta` |
| F28 | Nit | fresh reader | Readability: repeated facts in R4/D5/Non-goals, R5/D3, board/cache mentions, long sentences | fixed: duplicate statements removed or pointed to IDs; cache mention scoped to Rollout; split requirements; D3/D4 reworded |
| F29 | Nit | fresh reader | `output_validation_failed`, ContractError, discovery modes, provider, mx-knowledge/MixSearch undefined | fixed: Terms and Links define each |
| F30 | Nit | zoom out | R1 second scenario bundling wrong type/custom validator/proxy args | accepted: one scenario covers invalid-argument categories under one rule; tests separate each case |

Design review passed: every Blocker and Major fixed; no open Blocker/Major. One optional second round not needed (fresh-reader found only Major plan-readability gaps, all fixed; nits recorded).

## 2026-12-17 · approved · plan
Approved with phase 01, whose design review passed in round 1. Every round-1 Blocker and Major was fixed; F30 is accepted. The approving request asked to implement issue #5 end-to-end with planning, review, verification and PR creation.

## 2026-12-17 · approved · phase 01
Approved as the only phase, delivering R1-R9. Branch: `feat/5-structured-error-envelopes`.

## 2026-12-17 · impl-review · phase 01 · round 1 · passed
Diff base: uncommitted working tree against HEAD including untracked files, excluding docs/plans.
Reviewers: contract ✅ · failure and retry ✅ · scope and composition ✅
Reports: [contract](reports/impl-round-1-contract.md), [failure](reports/impl-round-1-failure.md), [scope](reports/impl-round-1-scope.md).
Mechanical check: 0 errors, 0 warnings; tasks 1.1-3.2, 3.4 ticked; 3.3 (ADR at close) and 3.5 (PR) pending by plan. Lenses run: contract, failure and retry, scope and composition (rigorous policy, full lenses).

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| 1 | Major | contract, failure, scope | Synthetic-target shortcut preempted validation/auth/internal classification for reserved proxy targets | fixed: classification checks known exceptions first and requires ToolError wrapping ValueError for synthetic; unit/contract tests including malformed proxy args and reserved-target auth/runtime |
| 2 | Major | contract, failure, scope | Logging failure was swallowed and returned original `tool_error` instead of R5 generic `internal_error` fallback | fixed: `_normalize` resets code/message/details to static internal fallback on logging failure; unit test asserts it |
| 3 | Major | contract, failure, scope | `AuthMiddleware` ambiguous `AuthorizationError` for missing/disabled/hidden tools conflicted with R2 `unknown_tool` | fixed: `_is_missing_or_hidden` asks server `get_tool` on authorization-error paths; missing/hidden stays `unknown_tool`, resolvable denial is `authorization_error`; real AuthMiddleware test across tokens; plan R2/R6 and CONTRACT clarified |
| 4 | Major | contract, failure, scope | R8 cross-transport parity was asserted only within each fixture, not across memory/HTTP/stdio | fixed: new cross-transport test compares full wire envelopes for R1-R2/R5-R6 cases across all transports, modes and paths |
| 5 | Major | contract, failure, scope | Recipe failure tests were in-memory only for internal/tool errors and fabricated unknown_tool via monkeypatch | fixed: recipe tests parameterized over all transports/modes; unknown_tool redirects the real call target so the server produces the wire envelope; assertions on code/details |
| 6 | Major | contract, failure | `_bounded_text` 500-character cap for ToolError/AuthorizationError untested | fixed: unit tests with >500-char messages assert length 500 and ellipsis; AuthorizationError too |
| 7 | Nit | failure | Fail-safe fallback itself called unguarded helpers | fixed: static fallback constant and guarded tool-name extraction; monkeypatch failure tests for classify/log/bounded_message/error_result |
| 8 | Nit | failure, scope | Synthetic details type `synthetic_tool` was undocumented versus Pydantic/custom_error | fixed: uses `custom_error`; tests assert it; notes updated |
| 9 | Nit | failure, scope | Classification followed `__context__` while unchained/safe-wrapper checks looked only at `__cause__` | fixed: `_walk_causes` follows explicit `__cause__` only; implicit-context unit test; notes explain direct cause safe-wrapper rule |
| 10 | Nit | failure, scope | Middleware outermost/validator innermost position not asserted directly | fixed: test_server asserts normalizer first, validator last, TimingMiddleware present, proxy_name eager/dynamic |
| 11 | Nit | failure | Cancellation propagation untested | fixed: CancelledError unit test asserts propagation |
| 12 | Nit | contract, scope | Protocol MCPError test did not assert exact MCPError/code | fixed: asserts MCPError instance, `MISSING_REQUIRED_CLIENT_CAPABILITY`, message, no structuredContent |
| 13 | Nit | scope | No URL or input-type assertions in invalid-arguments tests | fixed: tests assert no `errors.pydantic.dev`, `input_value`/`input_type`, and raw secrets absent |
| 14 | Nit | contract, scope | Non-invalid codes not asserted to lack details | fixed: parity test asserts no `details` for every non-invalid code; unknown unit test too |
| 15 | Nit | scope | Real FastMCP AuthMiddleware was not exercised | fixed: AuthMiddlewareServer test covers missing, disabled and scope-denied tools with real tokens |
| 16 | Nit | scope | Provider `_meta` pass-through untested on wire | fixed: structured_error returns provider `_meta` and test asserts it survives direct/proxied |
| 17 | Nit | scope | Custom validator wire test-only unit, no wire tool | fixed: `validated_tool` added to FAILING_TOOLS; framework and cross-transport tests assert secret absent |
| 18 | Nit | contract, scope | Item message 200-character cap never exercised | fixed: monkeypatch test pins truncation to MAX_ITEM_MESSAGE_LENGTH |
| 19 | Nit | contract, scope | Dead 100-character branch in unknown-tool message | fixed: removed; single 64-character tool label bound |
| 20 | Nit | failure, scope | Log exception-name cap and safe-wrapper direct-cause rule undocumented | fixed: notes D3/D4 document up to five class names and immediate explicit cause |
| 21 | Nit | contract | Synthetic details duplicate construction and test helper `wire_dump` duplicated `dump` | fixed: shared `_invalid_details`; tests reuse `dump` |
| 22 | Nit | contract, failure | `_bounded_text` duplicated bounded-message truncation | fixed: shared `_truncate` |
| 23 | Nit | contract | README stale "two guarantees"; docs overclaimed exception text never copied | fixed: "guarantees"; docs distinguish safe bounded provider ToolError/AuthorizationError text from masked internal exception text |
| 24 | Nit | contract, failure, scope | pyproject/README internals list incomplete; task 3.4 verification report missing | fixed: pyproject/README list error classes and utilities; `reports/verification.md` records commands/results |
| 25 | Nit | scope | Normalizer outermost bypasses ResponseLimitingMiddleware for framework error results | fixed: CONTRACT Limits documents bypass and ~5 KB bounded details; MiddlewareFailureServer includes a 10-byte response limiter and tests assert untruncated framework error messages |
| 26 | Nit | scope | Retry caveat ignored type-based classification after side effects | fixed: CONTRACT retry caveat explains type-based labels and side effects |
| 27 | Nit | scope | Tool-name truncation inconsistent in messages vs labels | fixed: all normalized messages use the 64-character `_tool_label` |
| 28 | Nit | scope | Provider ToolError from an HTTP 429 with custom message is forwarded bounded | accepted: explicit provider `ToolError` messages are provider-authored client-facing text by contract; the kit masks wrapped/unexpected exceptions while preserving explicit intentional messages |
| 29 | Nit | scope | Auth-hidden dynamic-direct path not tested | fixed: restricted tests call dynamic direct as well as eager direct and proxy and assert unknown_tool |
| 30 | Nit | scope | ADR-0006 deferred to close | fixed at close: ADR-0006 created and ADR review recorded (task 3.3); ADR-0003 not edited |
| 31 | Nit | contract, scope | Plan/notes needed to record explicit cause and AuthMiddleware resolution | fixed: notes D3/D4 and plan R2/R3/R6 updated; Decision log records clarification |

After the fixes every Blocker and Major from round 1 is fixed or accepted with a documented reason. The optional second round was skipped because each finding has a regression test or an explicit accepted rationale, and the full suite plus max-deps suite stayed green.

## 2026-12-17 · done · phase 01
Verification recorded in `reports/verification.md`: ruff clean; 283 passed, 1 skipped on FastMCP 4.1.3; wheel build, clean wheel import without `[redis]`, `uv lock --check`, and 283 passed/1 skipped on the FastMCP 4.2.10 max-deps environment. Pull request: https://github.com/geosp/mcp-service-kit/pull/6.

## 2026-12-17 · ADR review
Reviewed the implemented decisions D1–D6 against in-force ADRs:
- ADR-0006 created (`docs/adrs/0006-framework-failures-use-structured-error-codes.md`), superseding ADR-0003's text-only-failure clause while preserving its `isError`-first rule and provider-code ownership. ADR-0003 was not edited.
- ADR-0001 (exact-name search), ADR-0002 (output validation innermost), ADR-0004 (minor-means-breaking versioning; 0.4.1 remains an additive patch), and ADR-0005 (FastMCP cap) remain in force unchanged; ADR-0006 records the additional audited FastMCP exception classes and `get_http_status_code`/`is_timeout_error` utilities.
- Not promoted: D1/D2/D3/D4/D5 details are implementation rules under the existing CONTRACT/ARCHITECTURE and ADR-0006.

## 2026-12-17 · impl-review · phase 01 · round 2 · changes-requested
Diff base: `a90a076f83bff1ff1390afca984d27df0310e3fb..be873733e86c09d4d6e2fc2e275a93c298342bcd` (frozen committed range, excluding docs/plans); independent review after the phase was closed and PR #6 opened.
Reviewers: contract ✅ · failure and retry ✅ · scope and composition ✅
Reports: [contract](reports/impl-round-2-contract.md), [failure](reports/impl-round-2-failure.md), [scope](reports/impl-round-2-scope.md).
Mechanical check: 0 errors, 0 warnings; tasks 1.1-3.5 ticked; R1-R9 defined with scenarios; plan.md Phases table still shows `draft` and `0/0`. Lenses run: contract, failure and retry, scope and composition (rigorous policy, later rounds run every lens). Closed findings passed to reviewers: round-1 #28 and design F30 (accepted); neither was raised again.
Verification at `be87373`: `uv run ruff check` clean; `uv lock --check` ok; `uv run pytest` 283 passed, 1 skipped; wheel build and clean import without `[redis]` ok; min-deps (Python 3.11, FastMCP 4.1.3, pydantic 2.14.0) and max-deps (Python 3.14, FastMCP 4.2.10, pydantic 2.14.4) each 283 passed, 1 skipped. Every Major was reproduced with in-memory/ASGI probes against the committed code.

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| 1 | Major | contract | R1/D4: an unexpected top-level argument key (`sk_live_SECRETKEY`) is echoed in `message` and `details.errors[].field`; `extra_forbidden` label mapped but FastMCP emits `unexpected_keyword_argument` | fixed: unexpected top-level keys are omitted from field/message; safe label `Unexpected argument`; [unexpected_argument] wire case and contract test |
| 2 | Major | contract, scope | R8/R2/R5/R6: failures on the proxy's outer `call_tool` pass name `call_tool` instead of the target; under `AuthMiddleware` the reader's proxied missing tool is `authorization_error` while direct is `unknown_tool`; tests only fail the inner pass | fixed: effective proxy target name used for envelopes/logs; missing/hidden target re-checked under reader scope; canonical tool-independent authorization messages; global middleware + reader full-dump tests |
| 3 | Major | contract, scope, failure | R8/R9/D1: proxied framework envelopes return through outer service middleware; `ResponseLimitingMiddleware` on all tools drops `structuredContent` on the proxied path only, so CONTRACT/ADR-0006 "bypass" claim is false (reopens round-1 #25) | fixed: nested inner passes no longer normalize; framework exceptions are normalized at outer wire pass outside service middleware; all-tool response-limiter test proves bypass; CONTRACT/ADR clarify `output_validation_failed` still passes through middleware |
| 4 | Major | contract, failure, scope | R2: `_is_missing_or_hidden` calls `get_tool` without the requested version; a missing version under `AuthMiddleware` becomes `authorization_error` instead of `unknown_tool` | fixed: `_is_missing_or_hidden` passes `_requested_version(context.message.meta)`; versioned direct/`AuthMiddleware` tests |
| 5 | Major | contract | R4/R9/D2: CONTRACT rewrite dropped `output_validation_failed` guidance (tool already ran/do not retry blindly, `null` payload, JSON path survives cap, `wrap_result` dropped); retry caveat omits the code | fixed: CONTRACT restores `output_validation_failed` subsection (null payload, already ran/do not retry blindly, wrap_result dropped, JSON path survives cap) and adds it to retry caveat |
| 6 | Major | scope, failure | R7/R8: service-middleware `MCPError` (e.g. `RateLimitError`) is a JSON-RPC error direct but `internal_error` naming `call_tool` proxied, losing the rate-limit signal | fixed: service-middleware `MCPError` on proxy inner/catalog passes is recorded in a ContextVar and the original `MCPError` is re-raised at the outer pass; real `RateLimitingMiddleware` direct/proxied test |
| 7 | Major | scope, failure | R5/R9: middleware that converts exceptions to `MCPError` (FastMCP `ErrorHandlingMiddleware`) bypasses envelopes and forwards exception text; pre-existing, but CONTRACT redaction claim is unconditional and Limits omit it | fixed: plain `MCPError` with non-`MCPError` cause from FastMCP `ErrorHandlingMiddleware` is unwrapped and normalized/redacted; direct protocol `MCPError` stays unchanged; CONTRACT/README/CHANGELOG/ADR updated and tested |
| 8 | Major | scope | D6/R4/R9: in-process `FastMCP.call_tool` now returns an error `ToolResult` instead of raising `ToolError`; undocumented in CHANGELOG/Upgrading/CONTRACT | fixed: normalization applies only to wire `tools/call` outer passes; direct in-process `FastMCP.call_tool` and nested composition keep FastMCP exceptions; tests and docs updated |
| 9 | Nit | contract, failure | R3/R9: tool `timeout=` expiry becomes `internal_error`; CONTRACT lists "a timeout" under JSON-RPC errors | fixed: CONTRACT distinguishes transport timeouts from tool `timeout=` expiry (`internal_error`, may have applied); retry caveat updated |
| 10 | Nit | contract, scope | R3: safe 429/timeout wrappers tested only with hand-built cause chains, not through the FastMCP core | fixed: `rate_limited`/`upstream_timeout` tools added to contract service and tested across transports/modes/paths |
| 11 | Nit | contract, scope | R7: `MCPError` re-raise tested only in-memory direct; HTTP auth tested only on `initialize` without a token | fixed: protocol `MCPError` test parameterized over HTTP/stdio/memory direct and dynamic proxy; raw HTTP auth covers `tools/call` with no and invalid token |
| 12 | Nit | contract, scope | R2: AuthMiddleware test is dynamic-only, admin-only for missing/disabled, no reader `auth=`-hidden case, reader compares only `code` | fixed: AuthMiddleware test covers admin/reader, missing/disabled/auth-hidden, full dump parity; eager-mode test added; `AuthMiddlewareServer` moved to `tests/contract_service.py` |
| 13 | Nit | contract, failure | R5/R9: task-augmented background failures bypass the normalizer and are undocumented (unverified: docket not installed) | fixed: CONTRACT task bullet states task acknowledgements and background task failures bypass the normalizer/envelope |
| 14 | Nit | failure | R2: a tool body raising `NotFoundError` after side effects is `unknown_tool` for an existing tool; retry caveat already covers it | accepted: retry caveat already documents exception-type classification after side effects; no code change needed |
| 15 | Nit | failure | R2/R6: time-of-check gap between AuthMiddleware's lookup and the kit's re-check can flip the code; nothing leaks | accepted: inherent race between auth lookup and re-check; message remains vague and CONTRACT Limits documents the lookup-at-error-time behavior |
| 16 | Nit | contract | R1: FastMCP `Tool.from_tool` transforms turn a missing argument into `internal_error`; kit does not use transforms | fixed: CONTRACT Limits documents transformed-tool adapter exceptions; kit does not create transforms |
| 17 | Nit | contract | D4: `unknown_tool` message echoes the client-supplied name (64 chars), unlike the plan's "Safe message" term | fixed: `unknown_tool` content text is fixed `Unknown tool` (no tool-name echo); tests/docs/example updated |
| 18 | Nit | contract | R9: `examples/contract_client.py` docstrings still say text "differs between discovery modes" and "field paths" | fixed: `examples/contract_client.py` docstrings updated for bounded safe text, declared field names and tool-independent unknown/auth messages |
| 19 | Nit | contract | R9: ADR-0006 frontmatter `supersedes: ADR-0003` while only one clause is superseded | fixed: ADR-0006 now states it supersedes ADR-0003 in full while carrying forward the isError-first and provider-code rules |
| 20 | Nit | contract | D6: README install pins `v0.4.1` before the tag exists | fixed: README install pins restored to released v0.4.0 until owner tags v0.4.1 |
| 21 | Nit | contract | 2.3: raw HTTP initialize/SSE test boilerplate repeated in four places | accepted: test-only HTTP setup duplication mirrors pre-existing tests in `test_server.py`/`test_discovery.py`; extracting a cross-file helper is outside the issue behavior scope |
| 22 | Nit | contract | 2.2: `AuthMiddlewareServer` lives in `test_contract.py` instead of `contract_service.py` | fixed: TokenServer/AuthMiddlewareServer/ErrorHandling/Versioned/Composition servers live in `tests/contract_service.py` |
| 23 | Nit | scope | R5: outer-pass failure log line names `call_tool` rather than the target (logging side of #2) | fixed: effective proxy target name used in kit log line; unit test asserts target name and not `call_tool` |

Round 2 is the last round allowed by the policy. All eight Majors were fixed and verified with regression tests; nits were fixed or accepted with reasons above. The engineer chose to fix rather than waive or run a third round. Implementation review status: passed. Additional verification is recorded in `reports/verification.md` (310 passed, 1 skipped on locked, min-deps Python 3.11/FastMCP 4.1.3/pydantic 2.14.0 and max-deps Python 3.14/FastMCP 4.2.10/pydantic 2.14.4).

Follow-up observation after round 2 (static review): in-process calls using `ErrorHandlingMiddleware` must keep the `MCPError` exception type rather than the unwrapped FastMCP cause. Fixed in `errors.py` by applying unwrapping only to normalized wire paths and recording transformed inner-proxy errors separately; added in-process and proxy-parity tests; locked/max-deps/min-deps all 311 passed, 1 skipped. Details in `reports/verification.md`.
