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
