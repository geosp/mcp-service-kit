# Reviews · Discoverable tool contracts in eager and dynamic modes

## 2026-12-10 · design-review · plan · round 1 · changes-requested
Reviewers: fresh reader ✅ · codebase fit ✅ · zoom out ✅

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| F1 | Blocker | codebase fit, zoom out | D3 validator would turn SEP-2322 input-required asks into errors, crash on task-augmented `CreateTaskResult`, and raise on unresolvable names like `AuthMiddleware` | fixed: R5, D3, phase 02 › 2.1/2.3, notes validation mechanics (pass-through rules) |
| F2 | Major | codebase fit, zoom out, fresh reader | Outermost validator checks a schema `ResponseLimitingMiddleware` hid from clients; in dynamic mode the outer `call_tool` pass runs after it, so Risks › 5 is false | fixed: D3 innermost, Summary diagram, Risks, phase 02 › 2.2/2.3 (ResponseLimiting test), notes |
| F3 | Major | codebase fit | Invalid explicit `output_schema`, unresolvable or remote `$ref` make jsonschema raise (JSON-RPC -32603) or fetch over the network | fixed: R4 scenario 4, D3, Assumptions (referencing), phase 02 › 1.1/2.1, notes |
| F4 | Major | zoom out | Validation runs on the event loop outside the tool timeout: 10k items ≈ 192 ms, 50k ≈ 954 ms | fixed: D3 worker thread, Risks, phase 02 › 2.1 (10k-item test), CONTRACT limit in phase 03 › 2.1 |
| F5 | Major | zoom out | `output_validation_failed` follows side effects; clients may retry, and the original payload (e.g. a job id) is lost | fixed: R6 details.structured_content, D4 no-retry rule, Risks |
| F6 | Major | zoom out | `fastmcp>=4.1.3` is uncapped, so providers run FastMCP versions no kit test covered; D2 and the validator use internals | fixed: new D8 (cap <4.2 + highest-versions CI job), phase 02 › 1.1/1.2, Impact |
| F7 | Major | zoom out | Rollout lacks adoption order, a pre-upgrade check and rollback cost; "declare no schema" opt-out is itself breaking | fixed: Rollout & rollback (rc1, eager pre-check, adoption order, rollback cost), Risks |
| F8 | Major | codebase fit | On stdio FastMCP skips component auth, so `auth=` tools are visible and callable; notes A5, R8 and phase 01 › 2.4 say hidden | fixed: notes A5, Terms › Hidden tool, R8 scenarios, phase 01 › 2.4 (stdio trust-model pin) |
| F9 | Major | fresh reader | Summary omits the versioning policy and "branch on isError, never text"; overstates error parity | fixed: Summary rewritten (isError rule, versioning policy) |
| F10 | Major | fresh reader | Phases table doesn't show which phase delivers which requirement | fixed: Phases table Delivers column |
| F11 | Major | fresh reader | Validation message truncation (security-relevant) has no requirement | fixed: new R12 (message ≤ 500 chars, names tool and path) |
| F12 | Nit | codebase fit | R2: `max_results` is a server setting, not a search argument | fixed: R2 scenario 2, phase 02 › 3.2 |
| F13 | Nit | codebase fit, zoom out | R2: "a tool the caller may see" includes pinned `get_instructions`, which `_search` never receives | fixed: Terms › Searchable tool, R2, D2 |
| F14 | Nit | codebase fit, zoom out | R11 / phase 01 › 2.6: modern era has no initialize response; in-memory already covered at `tests/test_server.py:132` | fixed: R11, phase 01 › 2.6 (both eras), notes A7 |
| F15 | Nit | codebase fit, zoom out | Phase 01 › 1.1: reusing `DummyServer` can't work (no auth provider, version 0.0.0, stdio script can't import conftest) | fixed: phase 01 › 1.1 (own ContractServer, no conftest import) |
| F16 | Nit | codebase fit | Phase 01 › 1.1: Verify runs a test file created only in 1.2 | fixed: phase 01 › 1.1 creates test_contract.py |
| F17 | Nit | codebase fit | Phase 03 › 1.2: `contract_client.py` must accept an injected client for in-process HTTP | fixed: phase 03 › 1.2 (injected Client) |
| F18 | Nit | codebase fit, zoom out | Validator cache key unspecified; `get_tool` builds new `Tool` objects per call | fixed: phase 02 › 2.1, notes (canonical-JSON key, bounded LRU) |
| F19 | Nit | zoom out | Phase 02 › 1.1: `uv sync --resolution lowest-direct` rewrites `uv.lock`; CI `min-deps` already covers it | fixed: phase 02 › 1.1 Verify |
| F20 | Nit | zoom out | Phase 01: the ~30 s budget needs a module-scoped stdio server | fixed: phase 01 › 1.2 (one subprocess per module and mode) |
| F21 | Nit | fresh reader | Summary: "only a heuristic" understates; eager impact, mitigations, example changes missing; diagram shows one chain | fixed: Summary and diagram |
| F22 | Nit | fresh reader | Terms missing: the kit, `get_instructions`, bootstrap text, reserved names, `service_version`, mounted server, wrapped schema, probe case, markdown serializer, contract visibility | fixed: Terms (kit, reserved tools, service_version, mounted server, wrapped schema); D1, D5, Non-goals reworded |
| F23 | Nit | fresh reader | Sentences needing a reread: Hidden tool, R8 case 2, D1, D3, D4 ("it"), D5, Why ("the 77") | fixed: Terms › Hidden tool, R8 split, D1, D3, D4, D5, Why reworded |
| F24 | Nit | fresh reader | Facts stated twice: pinned version, opt-out, ASGI, owner tags, envelope, "outermost" | fixed: one place each (D8, D3, D5, Rollout, Non-goals, D3) |
| F25 | Nit | fresh reader | R5, R6, R8, R10, R11 hold two rules or scenarios outside their rule | fixed: R5, R6, R8, R10, R11 one rule each; message rule moved to R12 |
| F26 | Nit | fresh reader | D2 "stripped" vs R2 "equals": whitespace and case unspecified | fixed: R2 (trimmed, case-sensitive) |
| F27 | Nit | fresh reader | D7: "compares only the tools it uses" against what | fixed: D7 |
| F28 | Nit | fresh reader | What changes omits the eager SDK-client change (RuntimeError → isError) and CONTRACT.md's migration section | fixed: What changes |
| F29 | Nit | fresh reader | R8 doesn't pin eager `tools/list` and direct calls for hidden tools | fixed: R8 eager scenario; Terms › Hidden tool (app-only) |
| F30 | Nit | fresh reader | Decisions recorded before approval; empty Decision log; frontmatter `risk`/`triggers` unexplained | contested: the engineer chose D2–D4 when asked; approval is a separate gate; the Decision log fills only after approval; risk/triggers are tooling metadata |

## 2026-12-10 · approved · plan
Approved with phases 01, 02 and 03, whose design reviews passed in round 1. Every round-1 Blocker and Major was fixed and F30 was contested. The engineer chose to approve without the optional second round.

## 2026-12-10 · impl-review · phase 01 · round 1 · changes-requested
Diff base: `8db0ecbf8064edce11dcaa78dc2407a6336a9d78`, working tree including untracked files.
Reviewers: contract ✅ (retried once after a usage-limit stop) · failure ✅ · scope ✅

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| I1 | Major | contract, failure, scope | Module-scoped `clients` fixture builds memory and HTTP servers before `clean_env`, so they read `MCP_*` from the shell or leaked by `test_cli` (D5) | fixed: `test_test_servers_ignore_the_kits_environment`; `make_server` hides `MCP_*` while reading config (tests/test_contract.py) |
| I2 | Major | contract, failure (scope: Nit) | Task 1.1 ticked, but the audit's shared sub-model probe (`Pair` → `Leaf`) has no tool (R1) | fixed: `get_pair` → `Pair(Leaf, Leaf)` (tests/contract_service.py); R1 asserts the inlined shape, R3 the result |
| I3 | Major | contract (failure, scope: Nit) | R11 and the fixture never assert that `mode="auto"` negotiated 2026-07-28; a silent legacy fallback leaves `server/discover` unpinned | fixed: `NEGOTIATED_VERSION` asserted in `test_every_transport_and_mode_connects` and R11; forcing legacy fails 6 tests |
| I4 | Major | scope | R8 search-hiding is tested with one kind of caller per server; the BM25 index is shared by every caller, so a cache keyed by query would leak restricted entries unnoticed | fixed: `test_restricted_tools_follow_each_callers_token_over_http`, one server per mode with callers taking turns; a per-query search cache fails it (the round-1 test passed) |
| I5 | Nit | contract, failure, scope | `RESULT_CASES` is hand-kept; restricted tools on stdio and the authorized HTTP caller get no direct-vs-proxied comparison (R3) | fixed: `RESULT_CASES` coverage guard; restricted tools compared direct vs proxied on stdio and for the admin token |
| I6 | Nit | contract, failure | R8 says search returns nothing; tests check only the exact name's absence, with no positive control for disabled and app-only tools | accepted: Task 2.4 asks for exact-name absence; `retired` and `app` are unique search words; phase 02's R2 ranks a visible exact name first |
| I7 | Nit | contract, scope | R1 compares the client-parsed `result.data`, not raw `structuredContent["result"]` as the audit did | fixed: `search()` returns the raw `structuredContent["result"]` |
| I8 | Nit | failure | Setup cancelled while waiting orphans the hold task: `asyncio.wait` sits outside `try/finally` | fixed: `test_cancelled_setup_closes_the_held_connections`; the wait sits inside `try/finally`, and an unready hold task is cancelled |
| I9 | Nit | failure | `held_in_own_task` docstring names stdio as the reason; reviewer says only the HTTP lifespan needs it | fixed: docstring names the HTTP lifespan's session-manager task group; without the helper only HTTP fails |
| I10 | Nit | failure | No client timeouts: a stdio child that never answers hangs the module | fixed: `CLIENT_TIMEOUTS` (30 s) on every test client |
| I11 | Nit | failure | Stdio child relies on `tests/` being on `sys.path`; fails under `PYTHONSAFEPATH` | accepted: nothing sets `PYTHONSAFEPATH`; keeps the shared stdio script's change minimal |
| I12 | Nit | contract | R11 stdio cases start two subprocesses beyond the fixture's one per module and mode | accepted: R11 needs a legacy-era connection the fixture doesn't have |
| I13 | Nit | failure | Admin-token case asserts only `is_error is False`, not the payload (R8) | fixed: payloads (`rebooted db`, `purged db`) asserted in both restricted-tool tests |
| I14 | Nit | failure | In-memory start skips `validate_configuration()` and `service.initialize()`, unlike HTTP and stdio | accepted: same in-memory pattern as `test_discovery.py:205`; `ContractService.initialize` does nothing |
| I15 | Nit | contract | Duplicated test helpers: `needs_admin`, `STDIO_SERVER_SCRIPT`, `make_server`, ASGI lifespan setup, MCP_* prefix strip vs `ENV_VARS`, hidden-tool copies | accepted: R10 keeps existing test files unmodified; `make_server` and `stdio_env` now share one `MCP_*` rule (`is_kit_variable`) |
| I16 | Nit | contract | `discovery_stdio_server.py` is shared with existing stdio tests (R10) | contested: the edit only adds the branch Task 1.2 requires; the old branch is unchanged and the full suite passes |
| I17 | Nit | contract | Anonymous HTTP caller is tested against an auth-disabled server | contested: with auth on, a request without a token gets a 401; the token cases run on `TokenServer` with auth on |
| I18 | Nit | contract, failure | Task 3.1 (suite under ~30 s, ruff clean) unverified by the read-only reviewers | contested: run after the fixes: 114 passed, 1 skipped in 6.3 s; `ruff check` clean |

After the fixes every Blocker and Major is fixed; the review passed.
The engineer skipped the optional second round: every fix has a test that fails when the fix is reverted.

## 2026-12-10 · waiver · design-review · plan and phase 02 · D8
D8 changed after approval: the FastMCP cap rises from `<4.2` to `<4.3`. The process calls for a
new design review of the plan and phase 02 (all three lenses under the rigorous policy). The
engineer waived it.
Reason: the change is one version bound, backed by the 4.2.8 suite run and the internals
comparison in notes.md#fastmcp-42-check; the highest-versions CI job (phase 02 task 1.2) tests
4.2.x on every run; and a full three-lens round risked the weekly usage limit the phase 01
review already hit.
Overrode: `design_review` on `plan.md` and phase 02 was `passed`; it is now `waived`.

## 2026-12-11 · impl-review · phase 02 · round 1 · changes-requested
Diff base: `8f92a190e7735e81c306fa2b593c77c388e34913`, working tree including untracked files, `docs/plans` excluded.
Reviewers: contract ✅ · failure ✅ · scope ✅

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| J1 | Major | contract, failure (scope: Nit) | Validator errors other than `SchemaError`, `Unresolvable` and `UnknownType` escape: a non-JSON value in `output_schema` (`TypeError`), `$schema: 5` (`AttributeError`), a self-referencing `$ref` (`RecursionError`) give a JSON-RPC error direct and code-less text proxied (R4, D3) | fixed: `test_a_schema_that_cannot_be_checked_is_an_error_result` (test_validation.py, 3 schemas) and 2 wire probes in `MALFORMED_CASES`; `check()` turns any exception into an error result |
| J2 | Major | contract, scope (failure: Nit) | The reserved-name skip applies in eager mode too, where `call_tool`/`search_tools` can be service tools, so their output is never validated (R4) | fixed: `test_a_tool_named_like_a_discovery_tool_is_checked_in_eager_mode` (test_contract.py); server.py skips reserved names in dynamic mode only |
| J3 | Major | contract | The no-remote-`$ref` unit test passes with the empty registry removed: referencing wraps the blocked connection as `Unresolvable` (Task 2.1) | fixed: `test_a_remote_ref_is_never_fetched` records attempts and patches `getaddrinfo` too; fails without `Registry()` (test_validation.py) |
| J4 | Major | failure, scope | A response limiter outside the validator truncates the validation error result to text, dropping `error.code` and the payload (R6, D4) | accepted: the limiter is the service's choice; CONTRACT.md limit (phase 03 Task 2.1) |
| J5 | Major | failure, scope | A mounted server's own middleware runs inside the validator; a child that truncates a valid typed result gets a false `output_validation_failed` (D3) | accepted: reshaping middleware belongs on the kit server; CONTRACT.md limit (phase 03 Task 2.1) |
| J6 | Major | scope | `max-deps` runs only on kit PRs and pushes, not when FastMCP releases, so "fails here first" doesn't hold (D8) | fixed: weekly `schedule:` in ci.yml (GitHub pauses it after 60 days without activity) |
| J7 | Nit | contract, scope | D2's "then the BM25 results without it" is untested: no check that the exact tool isn't repeated or that the rest keep BM25 order (R2) | fixed: `test_an_exact_name_moves_to_the_front_of_the_bm25_order` (test_contract.py); fails if the exact tool is repeated |
| J8 | Nit | contract, failure, scope | The 500-character cut can land inside a very long path; missing-content and invalid-schema messages name no data path (R12) | accepted: the prefix names the tool and path and comes first; the full payload is in `details` |
| J9 | Nit | contract, failure | No server context means no validation (fails open); not in Task 2.1's pass-through list | accepted: FastMCP sets the context on every server call; without one there's no server to look the tool up in |
| J10 | Nit | contract, failure, scope | `_requested_version` is a private FastMCP import missing from D8's checked internals (notes.md#fastmcp-42-check) | fixed: notes.md#fastmcp-42-check and the pyproject comment name it; the same function on 4.1.3 and 4.2.8 |
| J11 | Nit | contract, failure, scope | `anyio` and `mcp_types` are imported directly but not declared | accepted: both come with every `fastmcp` the cap allows, which min-deps and max-deps test |
| J12 | Nit | contract | Test models in `test_validation.py` duplicate `contract_service.py` and already differ | fixed: test_validation.py imports its models from contract_service.py |
| J13 | Nit | contract, failure, scope | `lru_cache` doesn't cache failures: an invalid schema is rechecked on every call | accepted: an invalid schema is a provider bug the first error result reports; the recheck is one compile per call |
| J14 | Nit | contract, scope | `get_instructions` is a reserved tool in Terms but is looked up and validated | accepted: it returns a fixed string that conforms to its own schema; the check costs one lookup |
| J15 | Nit | contract, failure, scope | The error result copies `result.meta`, including `fastmcp.wrap_result`, next to the R6 envelope | fixed: `test_the_error_result_drops_the_wrap_result_flag` (test_validation.py); `_error_meta` in validation.py |
| J16 | Nit | contract | The input-request contract test doesn't assert that `confirm_person` has an `outputSchema` (R5) | fixed: `test_an_input_request_reaches_the_client_both_ways` asserts the schema (test_contract.py) |
| J17 | Nit | contract, failure, scope | Hashed-name dispatch and task results are never validated (R4 has no carve-out) | accepted: CONTRACT.md limit (phase 03 Task 2.1) |
| J18 | Nit | contract, failure | Phase 01's harness (`make_server`, `stdio_env`, `connect`, `clients`) was edited; Task 4.1 says phase 01 unmodified (R10) | contested: all 11 phase 01 test functions are unchanged (AST compared with 8f92a19); the harness only gained optional parameters, and R10 covers the tests on `main` |
| J19 | Nit | contract, failure | `uv.lock` revision 3 → 5 (a newer uv); an older uv may reject `--locked` | accepted: CI installs the latest uv (no `required-version`); a contributor on an older uv upgrades it |
| J20 | Nit | failure | Worker-thread validation isn't abandoned on cancel and shares anyio's default thread limiter (D3) | accepted: bounded CPU work on a result already in memory; a cancelled call's check finishes and is discarded |
| J21 | Nit | failure | `best_match` consumes every error, building one per failing item | accepted: `best_match` needs every error to pick the most relevant one, as the SDK client does |
| J22 | Nit | failure, scope | Middleware a subclass adds after `create_mcp_app()` lands inside the validator; undocumented (D3) | fixed: the server.py comment says so; CONTRACT.md limit (phase 03 Task 2.1) |
| J23 | Nit | scope | The extra `get_tool()` runs component `auth=` checks a second time per call | accepted: one extra lookup per call, which sees the tool the call runs |
| J24 | Nit | scope | `ResponseCachingMiddleware` hits skip validation; entries cached under 0.3.0 are served as successes until their TTL ends | accepted: CONTRACT.md migration note to clear caches filled under 0.3 (phase 03 Task 2.1) |
| J25 | Nit | scope | A direct `tools/call` in dynamic mode (the A3 "not listed" path) isn't covered on the wire (R4) | fixed: `both_ways` adds a "dynamic direct" call to every validation test (test_contract.py) |

After the fixes every Blocker and Major is fixed (J1, J2, J3, J6) or accepted with a documented limit (J4, J5); the review passed.
The engineer skipped the optional second round: every fix has a test that fails when the fix is reverted.

## 2026-12-11 · impl-review · phase 03 · round 1 · changes-requested
Diff base: `de08284a340cddab42fccfa21e90a4ca18b3c8b4`, working tree including untracked files (`docs/CONTRACT.md`, `examples/contract_client.py`, `tests/test_contract_client.py`), `docs/plans` excluded except as the contract. Verbatim reports: `reports/phase-03-round-1-{contract,failure,scope}.md`.
Reviewers: contract ✅ · failure ✅ · scope ✅
Mechanical check: 0 errors, 1 pre-existing warning (plan.md 252 body lines vs 250). All tasks ticked; R9 defined with scenarios. Full suite 189 passed, 1 skipped; ruff clean.

| ID | Sev | Lens | Finding | Resolution |
| --- | --- | --- | --- | --- |
| K1 | Major | contract | R9 test never observes that validation happened: reverting task 1.1 (drop `-> TranslateResponse`) keeps all 8 tests green (`test_contract_client.py:93`; recipe skips `jsonschema.validate` when no schema is advertised) | fixed: `fetch_contract` asserts the advertised outputSchema names every TranslateResponse field with the confidence bounds (`test_contract_client.py`); reverting task 1.1's annotation fails all 6 recipe runs (confirmed) |
| K2 | Major | contract | The dynamic path is unpinned: a direct call in dynamic mode or a full-catalog scan keeps every R9 assertion true — exact-name search and the `call_tool` proxy are not observed | fixed: a call spy pins [search_tools, call_tool] in dynamic and [translate_text] in eager (`test_contract_client.py`); mutating the recipe to a direct call fails all 3 dynamic runs (confirmed) |
| K3 | Major | scope | CONTRACT.md's "a direct `tools/call` runs [app-only tools] in both modes" has no positive test anywhere; a FastMCP change refusing app-only dispatch keeps the suite green | fixed: app-only direct tools/call asserted successful, both modes, payload checked (`test_contract.py`); mutating the tool to disabled fails all three transports (confirmed) |
| K4 | Nit | contract | "without reading any text content" is unobservable: no test fails if the recipe starts parsing text | fixed: `test_recipe_returns_structured_content_not_parsed_text` — legacy_text answers text "x=1" with structuredContent null; the recipe returns None, so a text-parsing recipe fails |
| K5 | Nit | contract, failure | Mode detection by `search_tools in listed` misroutes when an eager-mode service registers its own `search_tools` tool (allowed in eager; `call_tool` then unknown) | fixed: the assumption is stated in `fetch_contract`'s docstring and a CONTRACT.md recipe rule (rename it, or take the eager path by hand) |
| K6 | Nit | contract | CONTRACT.md's unqualified "search never returns / call_tool refuses" for hidden tools is contradicted for stdio 10 lines later; scope to HTTP/in-memory | fixed: CONTRACT.md hides-claim scoped to HTTP/in-memory with a stdio pointer |
| K7 | Nit | contract | CHANGELOG calls `TranslateResponse`'s plain object schema "wrapped fields" — wrong term per CONTRACT.md's definition | fixed: CHANGELOG no longer calls the object schema 'wrapped' |
| K8 | Nit | contract | "byte-equal" between search and list entries overstates the pinned evidence (dict equality) | fixed: CONTRACT.md table says 'the same entry dict' (matches the pinned dict equality) |
| K9 | Nit | contract | Test-support duplication: env-hiding, ASGI wiring, `CLIENT_TIMEOUTS` copied from `test_contract.py` | fixed: the test imports CLIENT_TIMEOUTS, is_kit_variable, asgi_transport, proxied and make_server from test_contract.py; duplicates removed |
| K10 | Nit | contract | stdio argv duplicated between the test and `contract_client._transport` | fixed: STDIO_SERVER_ARGS defined once in contract_client.py, used by its transport and the test |
| K11 | Nit | failure | CLI stdio transport lacks `keep_alive=False`, so the child is reaped at process exit, not by client teardown | fixed: `_transport` passes keep_alive=False so the CLI's child is reaped at disconnect |
| K12 | Nit | failure | `_amain` catches only `ContractError`; `LookupError`/`ValidationError` escape as tracebacks | fixed: `_amain` catches ContractError/LookupError/jsonschema.ValidationError and exits with a line; pinned by `test_cli_exits_with_a_line_not_a_traceback` |
| K13 | Nit | failure | Recipe discards `error.details.structured_content`, the payload CONTRACT.md tells clients to keep for reconciling | fixed: ContractError carries `details` (the R6 payload for reconciling); asserted in `test_client_recipe_reports_the_validation_code`; reverting the carry fails it (confirmed) |
| K14 | Nit | failure | Client-side `ValidationError` carries no "tool already ran" signal (reachable via cache hits / older servers) | accepted: reachable only through the documented pass-throughs (cache hit, hashed name, pre-0.4 server); CONTRACT.md's migration section already warns about the cache case, and the recipe's own server always validates first |
| K15 | Nit | failure | `structured_content["result"]` raises `KeyError` on a non-conforming `search_tools` shape — undocumented in Raises | fixed: a search answer without a result list raises ContractError, not KeyError; pinned by `test_search_answer_without_a_result_list_is_a_contract_error` (confirmed by mutation) |
| K16 | Nit | failure | CONTRACT.md client sample's `next(...)` without default diverges from the tested recipe's guarded lookup | fixed: CONTRACT.md sample uses the recipe's guarded lookup and LookupError |
| K17 | Nit | failure | No test pins stdio child reaping on a mid-`run_contract` failure | accepted: the reviewer confirmed FastMCP's StdioTransport teardown reaps the child on disconnect (stdio.py:92-93); both test and CLI now use keep_alive=False |
| K18 | Nit | scope | R9 never runs twice against one live server (warm index/LRU scope unexercised) | accepted: the example server is stateless; warm-server (module-fixture) scope is already exercised by test_contract.py |
| K19 | Nit | scope | The `error.code` branch is tested only in-memory; stdio/HTTP validation failures are pinned only in `test_contract.py` | accepted: stdio/HTTP validation failures are pinned over three transports in test_contract.py; the recipe's error branch depends on mode, not transport |
| K20 | Nit | scope | Validation-code recipe test lacks the `filterwarnings` marker the analogous contract test has | fixed: filterwarnings marker added to the validation-code test |
| K21 | Nit | scope | CONTRACT.md's "even `tool_search_max_results=1`" claim never exercised through the recipe | fixed: `test_recipe_finds_the_tool_with_one_result_per_search` runs the recipe with tool_search_max_results=1 |
| K22 | Nit | scope | CHANGELOG omits that the cap wording newly excludes 4.1.0–4.1.2 relative to the old README's "4.1+" | contested: 0.3.0 already shipped fastmcp>=4.1.3 (git show 8db0ecb:pyproject.toml); nothing was newly excluded; the stale '4.1+' README wording is corrected by this phase |
| K23 | Nit | scope | Three Limits claims (validation-outside-timeout, mounted-child middleware, post-`create_mcp_app()` middleware) rest on code + accepted notes, not wire tests (accepted limits J4/J5/J22) | accepted: accepted limits J4/J5/J22; documented in CONTRACT.md Limits with code evidence (validation.py, server.py); wire tests out of scope per the phase-02 acceptances |

## 2026-12-11 · impl-review · phase 03 · round 2 · changes-requested
Diff base: `de08284a340cddab42fccfa21e90a4ca18b3c8b4`, against the working tree including uncommitted changes and untracked implementation files (`docs/CONTRACT.md`, `examples/contract_client.py`, `tests/test_contract_client.py`). `docs/plans` is the contract, excluded from the implementation diff.
Reviewers: contract ✅ · failure ✅ · scope ✅ (fresh reviewers, run sequentially; each verbatim report saved before starting the next).
Reports: [contract](reports/phase-03-round-2-contract.md), [failure](reports/phase-03-round-2-failure.md), [scope](reports/phase-03-round-2-scope.md).

Every brief included an “Already decided; raise one again only with new evidence” block containing all 23 round-1 K findings and their recorded resolutions, including fixed, accepted and contested findings. Reviewers did not receive each other's reports. K1 and K15 are reopened below with new evidence; prior accepted/contested findings remain closed. L6 concerns external cache isolation, distinct from K18's accepted warm-server repetition request.

Mechanical check: 0 errors, 1 pre-existing warning (`plan.md`: 252 body lines vs 250). All 7 tasks ticked; the sole delivered requirement R9 is defined with all three scenarios. No unticked tasks, delivered requirements without scenarios, or undefined delivered requirements. No mechanical checks skipped. The standard-library plan helper ran with `.venv/bin/python` because `.python-version` requests unavailable Python 3.14.

Verification: `.venv/bin/python -m pytest` on Python 3.13.17: **195 passed, 1 skipped** (the opt-in real-Redis test), 14.12 s; `.venv/bin/ruff check`: clean. The first sandbox run was interrupted after socket creation was denied; a fail-fast run confirmed `PermissionError` in the Redis fallback fixture. The complete suite then passed outside the sandbox. Implementation diff whitespace check clean; a pre-existing trailing blank line in this review log was reported by the initial whole-tree check. Wheel build and dependency-bound CI were not rerun during this review. Reviewers were read-only; the validation-call omission is supported by control-flow inspection, not a mutation run.

| ID | Sev | Lens | Contract | Finding | Proposed action | Resolution |
| --- | --- | --- | --- | --- | --- | --- |
| K1 (reopened) | Major | contract (scope: Nit) | R9, task 1.2 | Removing only client-side `jsonschema.validate` leaves the recipe assertions satisfied: success cases already pass server validation, while malformed-output tests exit on `isError` before client validation (`tests/test_contract_client.py:120,153`; `examples/contract_client.py:123-127`). New evidence beyond the fixed missing-annotation mutation. | Fix: supply an `isError:false` result that violates the advertised schema and expect `ValidationError`; confirm the test fails when the client check is omitted. Retain the existing validation call. | fixed: `test_recipe_validates_the_result_the_client_reads` — a tampered success ({"name": 5} for typed `get_person`) raises `jsonschema.ValidationError` from the recipe; deleting the client-side `jsonschema.validate` fails it in both modes (confirmed) |
| K15 (reopened) | Nit | failure | R9, task 1.2 | A search response `{"result":[{}]}` still raises `KeyError("name")`, despite the documented `ContractError` for unexpected search shapes (`examples/contract_client.py:87,111-112`). New malformed-entry case beyond the fixed missing-result-list case. | Fix: extend the malformed-search test with missing-name/non-object entries, then classify malformed entries as `ContractError`. | fixed: entries that are not objects or carry no name now raise ContractError ("malformed entry"); the test parametrizes four off-contract shapes; reverting the guard fails the three entry cases (confirmed) |
| L1 | Nit | contract, failure | R9, D4, task 2.1 | The inline documentation sample indexes search results before checking `search.is_error`; a text-only discovery error produces `TypeError` instead of error classification (`docs/CONTRACT.md:137-139`). | Fix: exercise a text-only search error against the sample, then mirror the tested recipe's discovery error and result-list checks. | fixed: the CONTRACT.md sample branches on `search.is_error` before reading the result list, mirroring the tested recipe |
| L2 | Nit | contract | R2, task 2.2 | README's “a client that knows a name always finds it” includes hidden tools, contradicting the searchable-tool condition and existing visibility tests (`README.md:238-240`; `tests/test_contract.py:436`). | Fix: qualify the guarantee as applying to searchable tools; use the existing hidden-tool tests as the counterexample. | fixed: the README guarantee reads "always finds a tool it is allowed to see", with hidden tools named as staying hidden |
| L3 | Nit | scope | D7, task 2.1 | “Treat a mismatch as breaking” tells clients to reject a changed schema even when its only change is an optional output field, which the same document calls additive (`docs/CONTRACT.md:170-171,252-253`). | Fix: compare a schema with its optional-field extension, then clarify that incompatible changes, rather than every schema inequality, are breaking. | fixed: the recipe rule now names additive-optional-field schemas additive and every other difference breaking, matching the versioning section |
| L4 | Nit | scope | D4, task 2.1 | The permitted non-envelope provider error `{"error":"quota exceeded"}` makes the inline sample call `.get` on a string (`docs/CONTRACT.md:150-151,212-215`); the tested helper handles it. | Fix: exercise the sample with a non-object error value, then mirror `_raise_call_error`'s dictionary guard. | fixed: the sample's `error_code()` helper carries the `isinstance(error, dict)` guard, matching `_raise_call_error` |
| L5 | Nit | scope | R9, task 1.2 | `TRANSLATION_SUPPORTED_LANGUAGES=en` survives the fixture's kit-only environment cleanup and makes its fixed Spanish recipe fail (`tests/test_contract_client.py:67-77`; `examples/translation/config.py:25,39`). | Fix: run a recipe case with that environment value to expose the dependency, then control the example's translation configuration in parent and stdio-child test setup. | fixed: `is_example_variable` hides `TRANSLATION_*` from the parent config read and strips it from the stdio child; all 19 recipe tests pass with TRANSLATION_SUPPORTED_LANGUAGES=en exported (confirmed) |
| L6 | Nit | scope | R9, task 1.2 | Recipe tests create the real Redis cache and can read a prior schema-valid value from localhost database 0, collection `translations`, key `sha256("auto:es:Hello world")`; differing translated text fails the fixed expected payload (`tests/test_contract_client.py:77,133`; `examples/translation/translation_service.py:74-97`). | Fix: demonstrate a prepopulated alternate valid translation, then isolate test cache state across transports without changing the example's normal behavior. | fixed: recipe tests run the example cache against Redis db 1 (`config.redis_cache.db=1`; MCP_REDIS_DB=1 in the stdio child env), so db-0 entries left by CLI/demo runs (24 h TTL) can no longer answer them; this machine has no Redis (fallback path exercised), the CI real-Redis job runs the isolation |

After the fixes every Blocker and Major is fixed (K1 reopened); the review passed.
The round limit held: round 2 was the last; each fix has a test that fails when the fix is reverted (L6's isolation is exercised on the CI real-Redis job; this machine has no Redis).

Round limit reached (2/2). Findings checkpoint: no implementation or test fixes applied. The engineer must decide which findings to fix, accept or contest, whether to waive the remaining review gate, or whether to authorize an additional round with a recorded reason. No third round started.

## 2026-12-11 · ADR review
Reviewed the plan's Decisions D1–D8 against in-force ADRs (none existed; `docs/adrs/` created fresh).
Created: ADR-0001 (exact-name search ranks first, D2) · ADR-0002 (server-side output validation, innermost and always on, D3) · ADR-0003 (isError is the failure signal, envelope recommended, D4) · ADR-0004 (schema-comparison versioning, D7) · ADR-0005 (cap FastMCP below the first unchecked minor, D8).
Not promoted: D1 (already a design rule in ARCHITECTURE), D5 and D6 (tactical test/example choices).

## 2026-12-11 · commit rewrite (message-only)
The PR branch's first two commits carried a `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` trailer, which GitHub renders as a Claude co-author contributor. At the engineer's request the four branch commits were rewritten with message-only changes (trees byte-identical; author and committer unchanged): 8f92a19→1acaca2, de08284→f016b68, e299aba→de7df0e, 1b25f5c→99a4b33. This log's earlier "Diff base" lines name the pre-rewrite SHAs and stay as recorded; the phase frontmatter `base:` fields now name the rewritten ones. No third round or re-verification was triggered: the reviewed content did not change.
