Found one Major and two Nits. Review was read-only; I did not run tests, builds, mutations, or inspect prior reviewer reports.

**Major — Client-side validation remains unobservable (R9, task 1.2).**  
Location: `tests/test_contract_client.py:120`, `tests/test_contract_client.py:153`; enforcing code: `examples/contract_client.py:126`.

The six transport/mode runs check an advertised schema and receive a conforming payload. The malformed-output test receives `isError: true` from the server and exits at `run_contract()`’s error branch, before its `jsonschema.validate()` call. Consequently, omitting just the client-side validation call leaves all existing assertions satisfied by inspection. This is new evidence beyond K1’s fixed annotation regression: the schema-presence assertions establish that a schema exists, but do not establish that the client validates against it.

Failure scenario: a dynamic server sends `isError: false` with `confidence: 2`, for example from an older server or a documented cache pass-through. A recipe regression that skips validation returns that invalid payload successfully. No existing recipe test exposes this. Add a test that supplies a malformed successful raw call result and expects `jsonschema.ValidationError`, or observes the validator receiving the advertised schema and returned payload. The setup must bypass server-side rejection so execution reaches client validation.

- **Nit — `docs/CONTRACT.md:137` (D4, task 2.1):** The documentation sample indexes `search.structured_content["result"]` without checking `search.is_error`, unlike `examples/contract_client.py:81`; if dynamic discovery returns a text-only error result, such as when search middleware raises, the copied sample raises `TypeError` instead of branching on `isError` and its optional code. Exercise the documented sample with that discovery error to expose the divergence; low severity because the linked executable recipe handles it correctly.
- **Nit — `README.md:239` (R2, task 2.2):** “a client that knows a name always finds it” omits R2’s searchable-tool condition; an anonymous HTTP caller knowing an auth-restricted tool’s exact name receives no entry, as `docs/CONTRACT.md:226` and `tests/test_contract.py:436` correctly require. Scope the guarantee to searchable tools; existing visibility tests already demonstrate the counterexample.

Promise inventory:

| Promise | Enforcement or documentation | Observing test |
|---|---|---|
| R9, dynamic stdio: exact-name discovery, proxy call, typed result | `examples/contract_client.py:81`, `:118`; typed tool at `examples/translation/features/translate/tool.py:26` | `tests/test_contract_client.py:120`, stdio/dynamic parameters; client validation gap above |
| R9, dynamic HTTP: same recipe succeeds | Same recipe; HTTP wiring at `tests/test_contract_client.py:86` | `tests/test_contract_client.py:120`, HTTP/dynamic parameters; same validation gap |
| R9, eager: obtain schema from list and call directly | `examples/contract_client.py:74`, `:120` | `tests/test_contract_client.py:120`, eager parameters |
| R9: read structured fields without parsing prose | `examples/contract_client.py:123`, `:128`, `:135` | `tests/test_contract_client.py:166` |
| D1: retain native discovery serialization | `src/mcp_service_kit/discovery.py:69` | `tests/test_contract.py:329` |
| D2: trimmed, case-sensitive exact match first; remaining BM25 order preserved and capped | `src/mcp_service_kit/discovery.py:54` | `tests/test_contract.py:653`, `:658`, `:663`, `:670`, `:677` |
| D3: validation installed innermost in both modes | `src/mcp_service_kit/server.py:263`, `:273` | `tests/test_contract.py:555`, `:598`, `:611` |
| D3: validate in a worker; return validation failures as errors | `src/mcp_service_kit/validation.py:162`, `:178` | `tests/test_validation.py:133`, `:155`, `:184` |
| D4: use `isError` and optional error code; retain original payload for reconciliation | `examples/contract_client.py:123`, `:135`; `docs/CONTRACT.md:175`, `:205` | `tests/test_contract_client.py:153`; documentation sample divergence above |
| D5: common contract service across memory, HTTP, stdio | `tests/test_contract.py:138`, `:239` | Shared parametrized contract tests; phase 03 reuses ASGI support |
| D6: existing translation example returns `TranslateResponse` | `examples/translation/features/translate/tool.py:26`, `:100` | `tests/test_contract_client.py:124` |
| D7: provider identity and schema/version compatibility policy; kit 0.4.0 breaking release | `docs/CONTRACT.md:243`; `CHANGELOG.md:3`; identity supplied at `src/mcp_service_kit/server.py:249` | Identity: `tests/test_contract.py:500`; release policy is documented owner procedure |
| D8: FastMCP floor/cap and highest-version CI | `pyproject.toml:18`; `.github/workflows/ci.yml` jobs `min-deps` and `max-deps`; `docs/CONTRACT.md:261` | CI runs the suite at dependency bounds; not executed during this review |

Task coverage:

- **1.1:** Existing model reused; return annotation and conversion implemented, advertised fields and confidence maximum asserted.
- **1.2:** Connected-client interface, eager/dynamic routing, schema discovery, structured error handling, and validation implemented. Validation observability remains the Major finding.
- **2.1:** Required authoring, errors, visibility, versioning, compatibility, migration, limits, and upstream/kit table are present. The discovery-error branch in the abbreviated client sample diverges from the tested recipe.
- **2.2:** Required README sections and links are present. The positive exact-name guarantee needs the visibility qualification identified above.
- **2.3:** Architecture order matches constructor middleware → instructions tool → service registration → validation middleware → dynamic search transform in `server.py:245`.
- **3.1:** CHANGELOG covers output validation, eager client behavior, dependency cap, exact-name discovery, documentation, typed example, and recipe.
- **3.2:** Not independently verified because the review explicitly prohibits running state-changing checks.

Universal-claim audit:

- The recipe’s external tool calls occur at `examples/contract_client.py:81` and `:122`; both executable paths check `is_error`. The documentation’s separate search call lacks that check.
- Both discovery branches converge on client validation at `examples/contract_client.py:126`; its execution is the unobserved promise above.
- All new transport branches are exercised through `tests/test_contract_client.py:118`; stdio uses the shared launch arguments and `keep_alive=False`, HTTP uses the existing ASGI transport helper.
- No executable recipe path reads `content` or parses error text.
- Exact-name discovery’s visibility, trimming, case, ordering, and maximum-result rules remain enforced by the existing transform and contract tests. The README overstates their visibility scope.
- Documented validation pass-throughs and accepted limits remain stated; I found no new evidence warranting reopening the listed acceptances.

Reuse and placement audit:

- New client module: `ContractError`, its initializer, `fetch_contract`, `run_contract`, `_raise_call_error`, `_transport`, `_amain`, and `main`. No existing equivalent client recipe or client exception abstraction exists. Discovery names match the wire API; transport construction uses FastMCP’s existing classes.
- New test module: `make_server`, `connect`, `record_calls` and nested `spy`, the six test functions, nested `broken_search` and `failing`, plus `_RefusingClient` and its context-manager methods. Translation-specific construction reuses `AppConfig`, `TranslationMCPServer`, and `create_translation_service`; common timeout, environment predicate, ASGI wiring, proxy helper, and contract-server construction are imported from existing test support.
- Shared stdio launch arguments are defined once in `examples/contract_client.py:38` and reused by tests.
- The existing translation tool reuses `TranslateResponse`; no replacement model or sample service was introduced.
- The additional app-only dispatch assertions extend the existing visibility test rather than introducing another transport suite.
- No further actionable reuse or placement mismatch found.
