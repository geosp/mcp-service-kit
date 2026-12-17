Contract-lens review of phase 01: structured error envelopes, diff a90a076..be87373, excluding docs/plans

I read the code and tests and checked them against plan.md and the phase-01 file. I did not run the gates (ruff, pytest, wheel) because this lens is read-only. I ran small read-only `.venv/bin/python -B -c` probes against the committed code to confirm five behaviours below; nothing was written to the repository.

## Promise map (where it is enforced → the test that would fail if it were reverted)

**R1 · invalid arguments**
- Missing argument: `errors.py:300-302` and `176-202` → `test_errors.py:110`, `test_contract.py` `test_framework_errors_match_across_modes_and_paths` [missing_argument].
- Wrong type: same code → `test_errors.py:127` and the [wrong_argument_type] case.
- Custom validator: `errors.py:146-157` → `test_errors.py:137` and [custom_validator] (the `validated_tool` fixture).
- Malformed proxy arguments: → `test_proxy_invalid_arguments_and_synthetic_targets`.
- Synthetic target: `errors.py:320-341` → `test_errors.py:221` and the same wire test.
- Gap: unexpected top-level argument keys leak (Major 1).

**R2 · unknown tool**
- Missing tool: `errors.py:303-305` → `test_errors.py:192` and [unknown_tool].
- Disabled, auth-hidden or app-only tool: → `test_discovery_refusals_return_unknown_tool` and the restricted-tool tests (`test_contract.py:459-470`, `:505-518`).
- Under `AuthMiddleware`: `errors.py:266-312` → `test_auth_middleware_refusals_follow_visibility_and_scope`.
- Gaps: Majors 2 and 4.

**R3 · provider failures**
- Pass-through of a provider error result: `errors.py:391-392` → `test_errors.py:462` and `test_proxied_result_equals_direct_result` (now including `_meta`).
- Unchained `ToolError`: `errors.py:343-346` → `test_errors.py:287` and [tool_error].
- FastMCP's 429/timeout wrapper: `errors.py:259-263, 347-348` → `test_errors.py:331`. This one is unit-only (Nit).

**R4 · output validation and success unchanged**
- `validation.py` now calls the shared `error_result`, with an identical shape. Covered by the existing suite.
- The output-validation docs were dropped from CONTRACT (Major 5).

**R5 · internal_error without leaks**
- Unexpected exception: `errors.py:350` → `test_errors.py:358` and [crash].
- Fail-safe fallback: `errors.py:403-429` → `test_errors.py:397`.
- Redacted log line: `errors.py:353-368` → `test_errors.py:431`.
- Service middleware raising: → `test_service_middleware_failures_are_normalized`.

**R6 · authorization_error**
- `errors.py:306-314` → `test_errors.py:376` and the middleware test on the `tree` tool.

**R7 · protocol errors stay protocol errors**
- `MCPError` re-raise: `errors.py:393-394` → `test_errors.py:390` and `test_tool_mcp_error_stays_a_protocol_error`.
- Malformed JSON-RPC and params: → `test_raw_protocol_failures_remain_jsonrpc_errors`.
- HTTP auth: → `test_http_auth_rejection_keeps_http_status`.

**R8 · parity across transports, modes and paths**
- → `test_framework_error_wire_envelopes_match_across_transports`.
- Parity breaks for failures raised on the outer `call_tool` chain (Majors 2 and 3).

**R9 · docs, recipe, ADR**
- CONTRACT, README, CHANGELOG, ARCHITECTURE and ADR-0006 are present. Recipe tests are at `test_contract_client.py:279-325`.
- Doc mismatches: Majors 3 and 5, plus Nits.

**Decisions**
- D1: `server.py:245-261` → `test_server.py` `test_error_normalizer_is_outermost_and_validator_is_innermost`.
- D2: `errors.py:101-116`.
- D3: `errors.py:291-350`.
- D4: `errors.py:47-50, 176-202, 361-368`. Gap: Major 1.
- D5: `errors.py:391-392` → `test_errors.py:462-496`.
- D6: CHANGELOG 0.4.1.

## Findings

**Major 1. An unexpected argument key is echoed back to the client.**
- Location: `src/mcp_service_kit/errors.py:187-194` (field comes from `loc[0]`) and `:212-214` (field copied into the message).
- Concerns: R1 ("no raw input value appears in message or details"; details list "each top-level parameter") and D4 (input values and nested keys are excluded).
- Failure scenario: a client calls `add({"a":1,"b":2,"secret-extra-key-sk_live_123":5})`. FastMCP raises `unexpected_keyword_argument` with `loc=("secret-extra-key-sk_live_123",)`.
- Evidence (from a probe): the result was `message: "Invalid arguments for tool 'add': secret-extra-key-sk_live_123: Invalid unexpected keyword argument"` and `details.errors[0].field: "secret-extra-key-sk_live_123"`.
  - The client-supplied key is not a parameter, yet it reaches both `message` and `details`.
  - The plan treats nested mapping keys as input (`test_errors.py:157`), but this top-level key slips through.
  - Separately, `_SAFE_VALIDATION_MESSAGES` maps `extra_forbidden`, but FastMCP actually emits `unexpected_keyword_argument`, which falls to the generic "Invalid unexpected keyword argument" label.
- Test that would expose it: add a case to `FRAMEWORK_FAILURE_CASES` calling `get_person` with `{"name":"ann","sk-secret":1}` and assert `"sk-secret"` is absent from the dump.
- Proposed action: emit `field` only when `loc[0]` is a declared parameter of the tool. Otherwise omit it or use a fixed label.

**Major 2. Proxied failures raised on the outer `call_tool` chain do not match direct calls.**
- Location: `errors.py:245-248` (`_internal_message(tool_name)`), `:296` and `:313`. The tests that miss it are `tests/contract_service.py:419-428` (failing middleware keyed by tool name) and `tests/test_contract.py:1047-1051` (compares only `code`, not the dump).
- Concerns: R8 (identical `structuredContent` across direct and proxied paths), R2 scenario 1 ("all paths return the same envelope and message") and R6.
- Mechanism: FastMCP's proxy body calls `ctx.fastmcp.call_tool(name, arguments)`, which reruns the middleware chain. So the normalizer is nested.
  - A failure inside the inner chain is labelled with the target's name.
  - A failure in the outer chain is labelled `call_tool`. This covers any name-independent service middleware: a global rate limiter, a global `AuthMiddleware` scope check, a middleware that raises.
- Evidence (from probes):
  - A service middleware that always raises `RuntimeError`: direct gives `"Tool 'get_person' failed with an internal error"`; proxied gives `"Tool 'call_tool' failed with an internal error"`.
  - `AuthMiddleware(require_scopes("admin"))` with a caller lacking the scope:
    - direct `nope` → `unknown_tool "Unknown tool: 'nope'"`;
    - proxied `nope` → `authorization_error "Authorization failed for tool 'call_tool': insufficient permissions"`;
    - `get_person`: direct names `'get_person'`, proxied names `'call_tool'`.
  - The `proxy_target` branches at `errors.py:304` and `:311` are effectively unreachable on the wire, because the inner normalizer handles those exceptions first. `test_errors.py:199` exercises a cause chain that the real proxy never produces.
- Test that would expose it: in `test_auth_middleware_refusals_follow_visibility_and_scope`, assert `dump(through_proxy) == dump(direct)` for the reader, including for `no_such_tool`. Also add a global raising middleware to `MiddlewareFailureServer`.
- Proposed action: either label outer-chain proxy failures by the proxy target, or narrow R2/R8 and CONTRACT so that failures of `call_tool` itself are reported against `call_tool`.

**Major 3. The CONTRACT and ADR-0006 claim that framework errors bypass response limiting is false for proxied calls (new evidence against round-1 #28's sibling #25).**
- Location: `docs/CONTRACT.md:333-336` and the Consequences section of `docs/adrs/0006-framework-failures-use-structured-error-codes.md`.
- Concerns: R8, D1 and R9.
- Failure scenario: a service configures `ResponseLimitingMiddleware(max_size=120)` with no tool filter.
  - A direct `get_person({})` returns the full `invalid_arguments` envelope.
  - The proxied call returns `structuredContent: None` and the text `"Invalid arguments for tool 'ge\n\n[Response truncated due to size limit]"` (from a probe), so `error.code` is lost.
  - The cause: the inner normalizer's result is returned by the proxy and passes back through the outer chain's limiter.
- Why the tests miss it: the fixture `tests/contract_service.py:438` limits only `["get_pair","tree"]`, so `call_tool` is never limited.
- Proposed action: correct the CONTRACT and ADR wording, or add a test that limits all tools and asserts the actual proxied behaviour.

**Major 4. Ignoring the requested tool version turns a missing version into `authorization_error`.**
- Location: `errors.py:286`, which calls `fastmcp.get_tool(tool_name)` without a version. The kit already resolves with `_requested_version` at `src/mcp_service_kit/validation.py:132-133`, and `AuthMiddleware` uses it at FastMCP's `authorization.py:228-229`.
- Concerns: R2 and the reuse check.
- Failure scenario: a tool `add` is registered with `version='1.0'`, and a client sends `_meta.fastmcp.version="9.9"`.
  - Without `AuthMiddleware` (probe): `unknown_tool`.
  - With `AuthMiddleware` (probe): `authorization_error "Authorization failed for tool 'add': not found or not authorized"`. `AuthMiddleware` found no tool at version 9.9, but the normalizer's version-less lookup resolves 1.0, so the ambiguous refusal becomes `authorization_error`.
- The two copies of "resolve this call's tool" have already drifted.
- Test that would expose it: a versioned tool under `AuthMiddleware`, called with a nonexistent version, and an assertion of `unknown_tool`.
- Proposed action: pass `version=_requested_version(context.message.meta)`, or share one resolver with `validation.py`.

**Major 5. CONTRACT dropped the existing `output_validation_failed` guidance.**
- Location: the Errors rewrite in `docs/CONTRACT.md`. The old text at `a90a076:docs/CONTRACT.md:211-219` was removed and not moved anywhere.
- Concerns: R4 ("unchanged"), R9 ("every code, envelope field … retry caveat … documented") and D2.
- What is gone:
  - `details.structured_content` may be `null`;
  - "The tool already ran … do not retry blindly — reconcile with the saved payload";
  - `_meta.fastmcp.wrap_result` is dropped from the error result;
  - the message names the failing JSON path, and that prefix survives the 500-character cap.
- The new "Retry caveat" paragraph lists every other code but not `output_validation_failed`. The example envelope was replaced with `invalid_arguments`, so the one documented example of the validator's envelope is gone.
- Failure scenario: a client author reads the 0.4.1 CONTRACT, retries `output_validation_failed` as if it were transient, and duplicates side effects.
- Proposed action: restore those bullets under the `output_validation_failed` row, or in a subsection.

## Nits
- `examples/contract_client.py:55-56` and `:139-140`: they still say the text "differs between discovery modes", which is stale for kit 0.4.1 framework errors. The docstring also says `invalid_arguments` lists "field paths", but they are top-level names only.
- `docs/adrs/0006-…md` frontmatter: `supersedes: ADR-0003` marks the whole ADR superseded, while the body and R9 say only the text-only clause is. Tooling reading the frontmatter will treat ADR-0003's isError-first rule as retired.
- `README.md:28-41`: the install pins move to `v0.4.1` before that tag exists (the owner tags after merge per Rollout). Installs copied from main will fail until then.
- `errors.py:350`: a FastMCP per-tool `timeout=` failure (FastMCP wraps an `MCPError(-32000, "...timed out...")` in a `ToolError`) becomes `internal_error`, losing the retry hint. That fits R3's "upstream" wording but is not documented in CONTRACT.
- FastMCP `Tool.from_tool` (TransformedTool): from a probe, a missing argument returns `internal_error`, not `invalid_arguments`. A wrong type reports the hidden parent parameter name (`a`) rather than the advertised one (`x`). The kit doesn't use transforms, but R1 says "a call whose arguments fail validation".
- R3 scenario 3 is only observable in units built from hand-made cause chains (`test_errors.py:331`). No wire test has a tool raise `httpx2.HTTPStatusError(429)` or `ReadTimeout`, so a FastMCP change to its wrapping would not be caught.
- R7 `MCPError` re-raise is tested only in-memory on direct calls (`test_contract.py` `test_tool_mcp_error_stays_a_protocol_error`), not proxied, not over HTTP and not over stdio.
- R7 HTTP auth is tested only on `initialize` with no token (`test_http_auth_rejection_keeps_http_status`), not on `tools/call` or with an invalid token.
- R2 auth-hidden tools under `AuthMiddleware`: `test_auth_middleware_refusals_follow_visibility_and_scope` covers missing and disabled tools for the admin token only, not an `auth=`-hidden tool for the reader.
- The unknown-tool message (`errors.py:228-229`) echoes the client-supplied tool name (up to 64 characters). The plan's "Safe message" term says it names no raw input value. This is likely intended, but it is a mismatch.
- Task 2.3 duplication: raw HTTP initialize/SSE boilerplate at `tests/test_contract.py:856-905` and `:927-946` repeats `tests/test_server.py:90-112` and `tests/test_discovery.py:565-600`. There is no shared helper, so protocol-version bumps must be made in four places.
- Task 2.2 placement: `AuthMiddlewareServer` sits at `tests/test_contract.py:1030`, while every other server variant lives in `tests/contract_service.py`. It therefore cannot be loaded by name by the stdio probe. That is harmless today because `AuthMiddleware` skips stdio.
- Background (task-augmented) tool failures never pass through `on_call_tool` normalization. CONTRACT only mentions task acknowledgements passing through. I did not verify this further.

## Relevant files
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/errors.py
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/validation.py
- /home/geo/develop/projects/mcp-service-kit/src/mcp_service_kit/server.py
- /home/geo/develop/projects/mcp-service-kit/tests/test_errors.py
- /home/geo/develop/projects/mcp-service-kit/tests/test_contract.py
- /home/geo/develop/projects/mcp-service-kit/tests/contract_service.py
- /home/geo/develop/projects/mcp-service-kit/docs/CONTRACT.md
- /home/geo/develop/projects/mcp-service-kit/docs/adrs/0006-framework-failures-use-structured-error-codes.md
- /home/geo/develop/projects/mcp-service-kit/examples/contract_client.py
- /home/geo/develop/projects/mcp-service-kit/README.md
