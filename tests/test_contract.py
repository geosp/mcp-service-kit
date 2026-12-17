"""Protocol-level tests for the tool contract (issue #3).

They pin what FastMCP already provides across eager and dynamic discovery,
on the wire, so an upgrade that changes it fails here. See
docs/plans/2026-12-10-discoverable-tool-contracts/ for the requirements
(R1, R3, R7, R8, R11) and the audit behind them.

Most tests run against the `clients` fixture: one connected client per
discovery mode, for each transport (in-memory, Streamable HTTP over the ASGI
app, and a stdio subprocess). The fixture is module-scoped so each transport
starts once, which is why every test here shares the module's event loop.
"""

import asyncio
import contextlib
import json
import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
import pytest
import pytest_asyncio
from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport
from fastmcp.exceptions import NotFoundError, ToolError
from fastmcp.exceptions import ValidationError as FastMCPValidationError
from fastmcp.server.middleware.rate_limiting import RateLimitingMiddleware
from fastmcp.server.transforms.search import BM25SearchTransform
from mcp.shared.exceptions import MCPError
from mcp.types import ElicitResult
from mcp_types.jsonrpc import MISSING_REQUIRED_CLIENT_CAPABILITY

from mcp_service_kit import BaseServerConfig
from mcp_service_kit.discovery import CALL_TOOL_NAME, SEARCH_TOOL_NAME
from mcp_service_kit.errors import (
    AUTHORIZATION_ERROR,
    INTERNAL_ERROR,
    INVALID_ARGUMENTS,
    MAX_MESSAGE_LENGTH,
    TOOL_ERROR,
    UNKNOWN_TOOL,
)

from .contract_service import (
    APP_ONLY_TOOL,
    DATE_DEFAULT_TOOL,
    DISABLED_TOOL,
    FAILING_TOOLS,
    HUGE_VALUE_TOOL,
    INPUT_REQUEST_TOOL,
    INVALID_SCHEMA_TOOL,
    LEGACY_TOOLS,
    LIMITED_TOOL,
    MALFORMED_TOOL,
    MOUNTED_RESTRICTED_TOOL,
    MOUNTED_TYPED_TOOL,
    RESTRICTED_TOOL,
    SEARCH_DISABLED_TOOL,
    SEARCH_TOOLS,
    SELF_REF_TOOL,
    SERVICE_NAME,
    SERVICE_VERSION,
    SHORT_NAME_TOOL,
    STRUCTURED_ERROR_TOOL,
    TYPED_ERROR_TOOL,
    TYPED_TOOLS,
    UNSTRUCTURED_TOOL,
    AuthMiddlewareServer,
    CompositionServer,
    ContractServer,
    ErrorHandlingMiddlewareServer,
    GlobalMiddlewareFailureServer,
    MiddlewareFailureServer,
    ProtocolServer,
    RateLimitedServer,
    ReservedNameServer,
    SearchServer,
    TokenServer,
    ValidationServer,
    VersionedAuthMiddlewareServer,
    VersionedServer,
)

pytestmark = pytest.mark.asyncio(loop_scope="module")

TRANSPORTS = ["memory", "http", "stdio"]
MODES = ["eager", "dynamic"]
STDIO_SERVER_SCRIPT = Path(__file__).parent / "discovery_stdio_server.py"
# The protocol version each Client mode should settle on (notes.md#a7).
# "auto" falls back to the legacy handshake when server/discover fails, so the
# tests assert the version instead of trusting the mode.
NEGOTIATED_VERSION = {"auto": "2026-07-28", "legacy": "2025-11-25"}
# Seconds; a server that stops answering fails the test instead of hanging it.
CLIENT_TIMEOUTS = {"timeout": 30, "init_timeout": 30}

# What an anonymous client sees in eager mode: restricted and disabled tools
# are filtered out; app-only tools are listed for the host to filter.
ANONYMOUS_EAGER_TOOLS = {
    *TYPED_TOOLS,
    *LEGACY_TOOLS,
    *FAILING_TOOLS,
    STRUCTURED_ERROR_TOOL,
    MOUNTED_TYPED_TOOL,
    APP_ONLY_TOOL,
}
# FastMCP applies no auth= checks on stdio (notes.md#a5), so restricted
# tools are visible there.
STDIO_EAGER_TOOLS = ANONYMOUS_EAGER_TOOLS | {RESTRICTED_TOOL, MOUNTED_RESTRICTED_TOOL}


def is_kit_variable(name: str) -> bool:
    return name.startswith("MCP_")


def make_server(tool_discovery: str, server_class=ContractServer, **config) -> ContractServer:
    """A contract server configured by its arguments alone.

    The module-scoped `clients` fixture runs before conftest's function-scoped
    clean_env, so the kit's MCP_* variables are hidden here while the config
    reads the environment.
    """
    with pytest.MonkeyPatch.context() as patch:
        for name in [name for name in os.environ if is_kit_variable(name)]:
            patch.delenv(name)
        settings = BaseServerConfig(tool_discovery=tool_discovery, **config)
    return server_class(settings, server_class.service_class())


def stdio_env(tool_discovery: str, server_class=ContractServer, **config) -> dict[str, str]:
    """The test process's environment without the kit's MCP_* settings.

    The stdio script builds `server_class` from contract_service.py, and
    `config` reaches it as the matching MCP_* variables.
    """
    env = {k: v for k, v in os.environ.items() if not is_kit_variable(k)}
    env.update(
        PROBE_KIND="contract",
        CONTRACT_SERVER=server_class.__name__,
        MCP_TRANSPORT="stdio",
        MCP_TOOL_DISCOVERY=tool_discovery,
    )
    env.update({f"MCP_{key.upper()}": str(value) for key, value in config.items()})
    return env


def asgi_transport(server: ContractServer, app, token: str | None = None):
    """Streamable HTTP to the server's ASGI app in-process, with no socket."""
    path = urlsplit(server.http_endpoint_url()).path

    def asgi_client(**kwargs):
        return httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), **kwargs)

    return StreamableHttpTransport(
        f"http://test{path}", auth=token, httpx_client_factory=asgi_client
    )


@asynccontextmanager
async def connect(
    transport: str,
    tool_discovery: str,
    *,
    server_class=ContractServer,
    config: dict | None = None,
    **client_kwargs,
):
    """Yield a connected Client for one transport and discovery mode.

    Args:
        transport: "memory", "http" or "stdio"
        tool_discovery: "eager" or "dynamic"
        server_class: A server class from contract_service.py
        config: More BaseServerConfig settings, e.g. tool_search_max_results
        client_kwargs: Passed to Client, e.g. mode="legacy"
    """
    config = config or {}
    async with AsyncExitStack() as stack:
        if transport == "memory":
            target = make_server(tool_discovery, server_class, **config).create_mcp_app()
        elif transport == "http":
            server = make_server(
                tool_discovery, server_class, transport="http", auth_enabled=False, **config
            )
            app = server.create_asgi_app()
            await stack.enter_async_context(app.router.lifespan_context(app))
            target = asgi_transport(server, app)
        else:
            target = StdioTransport(
                sys.executable,
                [str(STDIO_SERVER_SCRIPT)],
                env=stdio_env(tool_discovery, server_class, **config),
                keep_alive=False,
            )
        client = await stack.enter_async_context(
            Client(target, **{**CLIENT_TIMEOUTS, **client_kwargs})
        )
        yield client


@asynccontextmanager
async def held_in_own_task(open_clients):
    """Enter and exit `open_clients()` in one dedicated task.

    pytest-asyncio may finalize a module-scoped async fixture in a different
    task from the one that set it up, and anyio cancel scopes refuse to exit
    in another task. The HTTP app's lifespan holds one (the Streamable HTTP
    session manager's task group), so a task that owns the connections for
    their whole life closes them where they were opened.
    """
    ready = asyncio.Event()
    stop = asyncio.Event()
    box = {}

    async def hold():
        async with open_clients() as value:
            box["value"] = value
            ready.set()
            await stop.wait()

    task = asyncio.create_task(hold())
    ready_wait = asyncio.create_task(ready.wait())
    try:
        await asyncio.wait({task, ready_wait}, return_when=asyncio.FIRST_COMPLETED)
        if task.done():
            task.result()  # re-raise the connection failure
        yield box["value"]
    finally:
        ready_wait.cancel()
        if ready.is_set():
            stop.set()
        else:
            task.cancel()  # setup failed or was cancelled while connecting
        with contextlib.suppress(asyncio.CancelledError):
            await task


@asynccontextmanager
async def transport_clients(transport: str, connections: dict[str, dict]):
    """{"transport": name, <key>: Client, ...}: one client per entry in
    `connections`, each connected with that entry's `connect()` arguments, all
    held in one task (see held_in_own_task)."""

    @asynccontextmanager
    async def open_clients():
        async with AsyncExitStack() as stack:
            connected = {"transport": transport}
            for key, arguments in connections.items():
                connected[key] = await stack.enter_async_context(connect(transport, **arguments))
            yield connected

    async with held_in_own_task(open_clients) as connected:
        yield connected


def both_modes(**arguments) -> dict[str, dict]:
    return {mode: {"tool_discovery": mode, **arguments} for mode in MODES}


@pytest_asyncio.fixture(scope="module", loop_scope="module", params=TRANSPORTS)
async def clients(request):
    """{"transport": name, "eager": Client, "dynamic": Client}, connected once per module."""
    async with transport_clients(request.param, both_modes()) as connected:
        yield connected


def expected_eager_tools(transport: str) -> set[str]:
    return STDIO_EAGER_TOOLS if transport == "stdio" else ANONYMOUS_EAGER_TOOLS


# --------------------------------------------------------------------- harness


async def test_contract_service_lists_every_tool_in_eager_mode():
    async with connect("memory", "eager") as client:
        names = {tool.name for tool in await client.list_tools()}
    assert names == ANONYMOUS_EAGER_TOOLS


async def test_test_servers_ignore_the_kits_environment(monkeypatch):
    # `clients` is module-scoped, so it is built before conftest's clean_env
    # runs: the servers must not take MCP_* from the shell or an earlier test.
    monkeypatch.setenv("MCP_TRANSPORT", "http")
    monkeypatch.setenv("MCP_AUTH_ENABLED", "true")
    monkeypatch.setenv("MCP_TOOL_SEARCH_MAX_RESULTS", "1")
    for transport in ("memory", "http"):
        async with connect(transport, "dynamic") as client:
            assert len(await search(client, "person")) > 1, transport


async def test_cancelled_setup_closes_the_held_connections():
    closed = asyncio.Event()

    @asynccontextmanager
    async def never_ready():
        try:
            await asyncio.Event().wait()
            yield
        finally:
            closed.set()

    async def enter():
        async with held_in_own_task(never_ready):
            pass

    setup = asyncio.create_task(enter())
    for _ in range(3):
        await asyncio.sleep(0)
    setup.cancel()
    with pytest.raises(asyncio.CancelledError):
        await setup
    assert closed.is_set()


async def test_every_transport_and_mode_connects(clients):
    eager = {tool.name for tool in await clients["eager"].list_tools()}
    dynamic = [tool.name for tool in await clients["dynamic"].list_tools()]
    assert eager == expected_eager_tools(clients["transport"])
    assert dynamic == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]
    for mode in MODES:
        assert clients[mode].protocol_version == NEGOTIATED_VERSION["auto"], mode


# --------------------------------------------------------------------- helpers


def dump(model) -> dict:
    """A protocol model as it travels on the wire."""
    return model.model_dump(mode="json", by_alias=True, exclude_none=True)


async def search(client: Client, query: str) -> list[dict]:
    """search_tools' entries as sent, before any client-side parsing."""
    result = await client.call_tool_mcp(SEARCH_TOOL_NAME, {"query": query})
    assert result.is_error is False, result
    return result.structured_content["result"]


async def search_entry(client: Client, name: str) -> dict | None:
    """The search_tools entry for an exact tool name, or None if search omits it."""
    return next((entry for entry in await search(client, name) if entry["name"] == name), None)


async def proxied(client: Client, name: str, arguments: dict):
    return await client.call_tool_mcp(CALL_TOOL_NAME, {"name": name, "arguments": arguments})


# --------------------------------------------------------------------- R1 · schema parity


async def test_search_entry_equals_eager_list_entry(clients):
    eager = {tool.name: dump(tool) for tool in await clients["eager"].list_tools()}
    # App-only tools are listed for the host in eager mode but never searchable.
    searchable = sorted(set(eager) - {APP_ONLY_TOOL})
    assert {*TYPED_TOOLS, *LEGACY_TOOLS, MOUNTED_TYPED_TOOL} <= set(searchable)

    for name in searchable:
        entry = await search_entry(clients["dynamic"], name)
        assert entry == eager[name], name

    person = eager["get_person"]["outputSchema"]
    assert person["required"] == ["name"]
    assert "nickname" in person["properties"]
    tree = eager["tree"]["outputSchema"]
    assert "$defs" in tree and tree["properties"]["children"]["items"]["$ref"] == "#/$defs/Node"
    pair = eager["get_pair"]["outputSchema"]
    assert "$defs" not in pair and pair["properties"]["left"] == pair["properties"]["right"]
    assert eager["count_things"]["outputSchema"]["x-fastmcp-wrap-result"] is True
    assert "outputSchema" in eager[MOUNTED_TYPED_TOOL]
    for name in LEGACY_TOOLS:
        assert "outputSchema" not in eager[name], name


# --------------------------------------------------------------------- R3 · result parity

RESULT_CASES = {
    "get_person": {"name": "ann", "with_addresses": True},
    "list_people": {},
    "tree": {},
    "get_pair": {},
    "count_things": {},
    "maybe_person": {"name": "nobody"},
    "legacy_text": {"x": 1},
    "legacy_untyped": {"x": 1},
    "with_resource": {},
    MOUNTED_TYPED_TOOL: {"query": "zed"},
    STRUCTURED_ERROR_TOOL: {},
}


async def test_proxied_result_equals_direct_result(clients):
    # Every tool that succeeds for an anonymous caller is compared; the
    # restricted ones are compared where they run (see the R8 tests).
    assert set(RESULT_CASES) == {
        *TYPED_TOOLS, *LEGACY_TOOLS, MOUNTED_TYPED_TOOL, STRUCTURED_ERROR_TOOL
    }
    results = {}
    for name, arguments in RESULT_CASES.items():
        direct = dump(await clients["eager"].call_tool_mcp(name, arguments))
        through_proxy = dump(await proxied(clients["dynamic"], name, arguments))
        assert through_proxy == direct, name
        results[name] = direct

    assert results["get_person"]["structuredContent"]["addresses"] == [
        {"street": "1 Main", "city": None}
    ]
    assert results["list_people"]["structuredContent"] == {"items": [], "next_cursor": None}
    assert results["maybe_person"]["structuredContent"] == {"result": None}
    assert results["count_things"]["structuredContent"] == {"result": 3}
    assert results["get_pair"]["structuredContent"] == {"left": {"value": 1}, "right": {"value": 2}}
    assert [block["type"] for block in results["with_resource"]["content"]] == ["text", "resource"]
    error = results[STRUCTURED_ERROR_TOOL]
    assert error["isError"] is True
    assert error["structuredContent"]["error"]["code"] == "quota_exceeded"
    assert error["_meta"]["provider"] == {"trace_id": "abc123"}


# --------------------------------------------------------------------- R7 · failure parity

FAILURE_CASES = {
    "tool_error": ("tool_error", {}),
    "crash": ("crash", {}),
    "invalid_arguments": ("get_person", {"name": 5}),
    "unknown_name": ("no_such_tool", {}),
}


@pytest.mark.parametrize("case", sorted(FAILURE_CASES))
async def test_failures_are_error_results_both_ways(clients, case):
    # Only the flag is part of the contract: the proxied text differs (notes.md#a4).
    name, arguments = FAILURE_CASES[case]
    direct = await clients["eager"].call_tool_mcp(name, arguments)
    through_proxy = await proxied(clients["dynamic"], name, arguments)
    assert direct.is_error is True
    assert through_proxy.is_error is True


# --------------------------------------------------------------------- R8 · visibility

RESTRICTED_ARGUMENTS = {"target": "db"}
RESTRICTED_RESULTS = {RESTRICTED_TOOL: "rebooted db", MOUNTED_RESTRICTED_TOOL: "purged db"}


async def test_disabled_and_app_only_tools_are_unreachable_through_discovery(clients):
    for name in (DISABLED_TOOL, APP_ONLY_TOOL):
        assert await search_entry(clients["dynamic"], name) is None, name
        assert (await proxied(clients["dynamic"], name, {"x": 1})).is_error is True, name
    eager_names = {tool.name for tool in await clients["eager"].list_tools()}
    assert DISABLED_TOOL not in eager_names
    assert (await clients["eager"].call_tool_mcp(DISABLED_TOOL, {"x": 1})).is_error is True
    # The host-app path (CONTRACT.md, notes.md#a5): a *direct* tools/call of an
    # app-only tool runs in both modes — that is how the host's own UI calls it.
    for mode in ("eager", "dynamic"):
        direct = await clients[mode].call_tool_mcp(APP_ONLY_TOOL, {"x": 1})
        assert direct.is_error is False, mode
        assert direct.structured_content == {"x": 1}, mode


async def test_restricted_tools_follow_the_transports_auth_model(clients):
    # In-memory and over HTTP, an anonymous caller can't reach auth= tools.
    # On stdio FastMCP runs no auth= checks (notes.md#a5); pinning that here
    # means an upstream change to the trust model gets noticed.
    trusted = clients["transport"] == "stdio"
    eager_names = {tool.name for tool in await clients["eager"].list_tools()}
    for name, payload in RESTRICTED_RESULTS.items():
        found = await search_entry(clients["dynamic"], name) is not None
        through_proxy = await proxied(clients["dynamic"], name, RESTRICTED_ARGUMENTS)
        direct = await clients["eager"].call_tool_mcp(name, RESTRICTED_ARGUMENTS)
        direct_dynamic = await clients["dynamic"].call_tool_mcp(name, RESTRICTED_ARGUMENTS)
        assert found is trusted, name
        assert (name in eager_names) is trusted, name
        assert through_proxy.is_error is not trusted, name
        assert direct.is_error is not trusted, name
        assert direct_dynamic.is_error is not trusted, name
        if not trusted:
            for refused in (through_proxy, direct, direct_dynamic):
                assert refused.structured_content["error"]["code"] == UNKNOWN_TOOL, name
        if trusted:
            assert dump(through_proxy) == dump(direct), name
            assert direct.structured_content == {"result": payload}, name


@asynccontextmanager
async def token_clients(tool_discovery: str, server_class=TokenServer):
    """One TokenServer over HTTP, and a connected client for each of its tokens."""
    server = make_server(tool_discovery, server_class, transport="http", auth_enabled=True)
    app = server.create_asgi_app()
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(app.router.lifespan_context(app))
        yield {
            token: await stack.enter_async_context(
                Client(asgi_transport(server, app, token), **CLIENT_TIMEOUTS)
            )
            for token in TokenServer.tokens
        }


async def test_restricted_tools_follow_each_callers_token_over_http():
    # One server serves callers with different scopes, and FastMCP keeps one
    # search index per server, so the callers take turns on the same servers.
    turns = [("admin-token", True), ("reader-token", False), ("admin-token", True)]
    async with token_clients("dynamic") as dynamic, token_clients("eager") as eager:
        for token, allowed in turns:
            for name, payload in RESTRICTED_RESULTS.items():
                found = await search_entry(dynamic[token], name) is not None
                through_proxy = await proxied(dynamic[token], name, RESTRICTED_ARGUMENTS)
                direct = await eager[token].call_tool_mcp(name, RESTRICTED_ARGUMENTS)
                direct_dynamic = await dynamic[token].call_tool_mcp(name, RESTRICTED_ARGUMENTS)
                assert found is allowed, (token, name)
                assert through_proxy.is_error is not allowed, (token, name)
                assert direct.is_error is not allowed, (token, name)
                assert direct_dynamic.is_error is not allowed, (token, name)
                if not allowed:
                    for refused in (through_proxy, direct, direct_dynamic):
                        assert refused.structured_content["error"]["code"] == UNKNOWN_TOOL, (
                            token,
                            name,
                        )
                if allowed:
                    assert dump(through_proxy) == dump(direct), name
                    assert direct.structured_content == {"result": payload}, name


# --------------------------------------------------------------------- R11 · identity


@pytest.mark.parametrize("era", sorted(NEGOTIATED_VERSION))
@pytest.mark.parametrize("transport", TRANSPORTS)
async def test_server_info_identifies_the_provider_release(transport, era):
    async with connect(transport, "dynamic", mode=era) as client:
        assert client.protocol_version == NEGOTIATED_VERSION[era]
        assert client.server_info.name == SERVICE_NAME
        assert client.server_info.version == SERVICE_VERSION


# --------------------------------------------------------------------- R4–R6, R12 · output validation

ASKED: list[str] = []


async def confirm(message, response_type, params, context):
    """Answer every input request with yes, and record that it reached the client."""
    ASKED.append(message)
    return ElicitResult(action="accept", content={"ok": True})


@pytest_asyncio.fixture(scope="module", loop_scope="module", params=TRANSPORTS)
async def validation_clients(request):
    """Like `clients`, on ValidationServer, with clients that answer input requests."""
    arguments = both_modes(server_class=ValidationServer, elicitation_handler=confirm)
    async with transport_clients(request.param, arguments) as connected:
        yield connected


async def both_ways(clients, name: str, arguments: dict | None = None) -> dict:
    """The tool's result called by name in each mode, and proxied through call_tool.

    A dynamic server hides its tools from tools/list but still runs them when
    called by name, so that call is checked too.
    """
    arguments = arguments or {}
    return {
        "direct": await clients["eager"].call_tool_mcp(name, arguments),
        "dynamic direct": await clients["dynamic"].call_tool_mcp(name, arguments),
        "proxied": await proxied(clients["dynamic"], name, arguments),
    }


# Tool -> (the structured content it returns, the JSON path its message names)
MALFORMED_CASES = {
    MALFORMED_TOOL: ({"nickname": 5}, "$"),
    UNSTRUCTURED_TOOL: (None, None),
    INVALID_SCHEMA_TOOL: ({"x": 1}, None),
    HUGE_VALUE_TOOL: ({"count": "x" * 10_000}, "$.count"),
    SELF_REF_TOOL: ({"a": 1}, None),
    DATE_DEFAULT_TOOL: ({"d": "x"}, None),
}


# The malformed probes return dicts that don't match their declared models on
# purpose, and Pydantic warns while serializing them.
@pytest.mark.filterwarnings("ignore:Pydantic serializer warnings:UserWarning")
@pytest.mark.parametrize("name", sorted(MALFORMED_CASES))
async def test_output_that_breaks_its_schema_is_an_error_result(validation_clients, name):
    returned, path = MALFORMED_CASES[name]
    for way, result in (await both_ways(validation_clients, name)).items():
        assert result.is_error is True, way
        error = result.structured_content["error"]
        assert error["code"] == "output_validation_failed", way
        assert error["details"] == {"structured_content": returned}, way
        message = error["message"]
        assert len(message) <= 500 and f"'{name}'" in message, way
        if path is not None:
            assert f" at {path}:" in message, way
        assert [block.text for block in result.content] == [message], way


async def test_error_results_and_legacy_tools_pass_unchanged(validation_clients):
    error = await both_ways(validation_clients, TYPED_ERROR_TOOL)
    for way, result in error.items():
        assert result.is_error is True, way
        assert result.structured_content == {"error": {"code": "quota_exceeded"}}, way
    legacy = {  # tool -> (text, structured content), as the tool produced them
        "legacy_text": ("x=1", None),
        "legacy_untyped": ('{"x":1}', {"x": 1}),
    }
    for name, (text, structured) in legacy.items():
        for way, result in (await both_ways(validation_clients, name, {"x": 1})).items():
            assert result.is_error is False, (name, way)
            assert [block.text for block in result.content] == [text], (name, way)
            assert result.structured_content == structured, (name, way)


async def test_an_input_request_reaches_the_client_both_ways(validation_clients):
    # The tool declares a schema, so the validator sees its input request and
    # must pass it through rather than check it.
    listed = {tool.name: tool for tool in await validation_clients["eager"].list_tools()}
    assert listed[INPUT_REQUEST_TOOL].output_schema is not None
    ASKED.clear()
    results = await both_ways(validation_clients, INPUT_REQUEST_TOOL, {"name": "ann"})
    assert ASKED == ["Look up ann?"] * len(results)
    for way, result in results.items():
        assert result.is_error is False, way
        assert result.structured_content["name"] == "ann", way


async def test_a_truncated_result_is_not_a_validation_failure(validation_clients):
    # ResponseLimitingMiddleware hides the schema it can't keep, and the kit's
    # validator runs inside it, on the tool's own output (D3).
    listed = {tool.name: tool for tool in await validation_clients["eager"].list_tools()}
    assert listed[LIMITED_TOOL].output_schema is None
    for way, result in (await both_ways(validation_clients, LIMITED_TOOL)).items():
        assert result.is_error is False, way
        assert result.structured_content is None, way
        (block,) = result.content
        assert block.text.endswith("[Response truncated due to size limit]"), way


@pytest.mark.filterwarnings("ignore:Pydantic serializer warnings:UserWarning")
async def test_a_tool_named_like_a_discovery_tool_is_checked_in_eager_mode():
    # Eager mode has no search_tools or call_tool of its own, so a service
    # tool may take either name, and its output is checked like any other's.
    app = make_server("eager", ReservedNameServer).create_mcp_app()
    async with Client(app) as client:
        result = await client.call_tool_mcp(CALL_TOOL_NAME, {"x": 1})
    assert result.is_error is True
    error = result.structured_content["error"]
    assert error["code"] == "output_validation_failed"
    assert error["details"] == {"structured_content": {"result": "oops"}}


# --------------------------------------------------------------------- R2 · exact-name search


@pytest_asyncio.fixture(scope="module", loop_scope="module", params=TRANSPORTS)
async def search_clients(request):
    """Dynamic clients on SearchServer: "default" (5 results) and "top1" (1 result)."""
    connections = {
        "default": {"tool_discovery": "dynamic", "server_class": SearchServer},
        "top1": {
            "tool_discovery": "dynamic",
            "server_class": SearchServer,
            "config": {"tool_search_max_results": 1},
        },
    }
    async with transport_clients(request.param, connections) as connected:
        yield connected


async def names(client: Client, query: str) -> list[str]:
    return [entry["name"] for entry in await search(client, query)]


async def native_bm25_names(query: str, max_results: int) -> list[str]:
    """What FastMCP's own BM25 search returns for SearchServer's tools."""
    tools = await make_server("eager", SearchServer).create_mcp_app().list_tools()
    assert sorted(tool.name for tool in tools) == sorted(SEARCH_TOOLS)
    ranked = await BM25SearchTransform(max_results=max_results)._search(tools, query)
    return [tool.name for tool in ranked]


async def test_a_short_name_is_found_by_exact_search(search_clients):
    assert await native_bm25_names(SHORT_NAME_TOOL, 5) == []
    assert (await names(search_clients["default"], f" {SHORT_NAME_TOOL} "))[0] == SHORT_NAME_TOOL


async def test_an_exact_name_takes_the_only_result_slot(search_clients):
    assert await native_bm25_names("get_person", 1) != ["get_person"]
    assert await names(search_clients["top1"], "get_person") == ["get_person"]


async def test_an_exact_name_moves_to_the_front_of_the_bm25_order(search_clients):
    native = await native_bm25_names("get_person", 5)
    expected = ["get_person", *(name for name in native if name != "get_person")]
    assert len(expected) > 2
    assert await names(search_clients["default"], "get_person") == expected


async def test_a_query_that_is_no_tool_name_keeps_the_bm25_order(search_clients):
    # Names are case-sensitive, so Get_Person matches no tool exactly.
    expected = await native_bm25_names("Get_Person", 5)
    assert len(expected) > 1
    assert await names(search_clients["default"], "Get_Person") == expected


async def test_a_hidden_tools_exact_name_stays_hidden(search_clients):
    assert SEARCH_DISABLED_TOOL not in await names(search_clients["default"], SEARCH_DISABLED_TOOL)


async def test_every_visible_contract_tool_is_found_first_by_its_name(clients):
    # The positive control for R8's exact-name searches: on the contract
    # service, a visible tool's exact name ranks it first, so a hidden tool
    # missing from its own name's results is really hidden, not outranked.
    eager = {tool.name for tool in await clients["eager"].list_tools()}
    for name in sorted(eager - {APP_ONLY_TOOL}):
        assert (await names(clients["dynamic"], name))[0] == name, name


# --------------------------------------------------------------------- issue #5 · framework errors


@pytest_asyncio.fixture(scope="module", loop_scope="module", params=TRANSPORTS)
async def middleware_clients(request):
    arguments = both_modes(server_class=MiddlewareFailureServer)
    async with transport_clients(request.param, arguments) as connected:
        yield connected


FRAMEWORK_FAILURE_CASES = {
    "missing_argument": ("get_person", {}, INVALID_ARGUMENTS),
    "wrong_argument_type": (
        "get_person",
        {"name": {"secret-input": True}},
        INVALID_ARGUMENTS,
    ),
    "unknown_tool": ("no_such_tool", {}, UNKNOWN_TOOL),
    "tool_error": ("tool_error", {}, TOOL_ERROR),
    "custom_validator": ("validated_tool", {"value": "wire-secret-xyz"}, INVALID_ARGUMENTS),
    "unexpected_argument": (
        "get_person",
        {"name": "ann", "sk_live_SECRETKEY": 5},
        INVALID_ARGUMENTS,
    ),
    "rate_limited": ("rate_limited", {}, TOOL_ERROR),
    "upstream_timeout": ("upstream_timeout", {}, TOOL_ERROR),
    "crash": ("crash", {}, INTERNAL_ERROR),
}


@pytest.mark.parametrize("case", sorted(FRAMEWORK_FAILURE_CASES))
async def test_framework_errors_match_across_modes_and_paths(clients, case):
    name, arguments, code = FRAMEWORK_FAILURE_CASES[case]
    results = await both_ways(clients, name, arguments)
    for way, result in results.items():
        assert result.is_error is True, way
        error = result.structured_content["error"]
        assert error["code"] == code, (case, way, error)
        assert [block.text for block in result.content] == [error["message"]], way
        assert len(error["message"]) <= MAX_MESSAGE_LENGTH, way
        if code != INVALID_ARGUMENTS:
            assert "details" not in error, (case, way, error)

    assert dump(results["direct"]) == dump(results["dynamic direct"])
    assert dump(results["direct"]) == dump(results["proxied"])

    result = results["direct"]
    error = result.structured_content["error"]
    dumped = dump(result)
    if case == "missing_argument":
        assert error["details"]["tool"] == "get_person"
        missing = error["details"]["errors"][0]
        assert missing["field"] == "name"
        assert missing["message"] == "Missing required argument"
        assert "missing" in error["message"].lower()
    if case == "wrong_argument_type":
        assert "secret-input" not in str(dumped)
        assert error["details"]["errors"][0]["field"] == "name"
    if case == "custom_validator":
        assert "wire-secret-xyz" not in str(dumped)
        assert "secret-wire" not in str(dumped)
        assert error["details"]["errors"][0]["field"] == "value"
    if case == "unexpected_argument":
        assert "sk_live_SECRETKEY" not in str(dumped)
        assert "field" not in error["details"]["errors"][0]
        assert error["details"]["errors"][0]["type"] == "unexpected_keyword_argument"
        assert error["message"] == "Invalid arguments for tool 'get_person': Unexpected argument"
    if case == "rate_limited":
        assert error["message"] == "Rate limited by upstream API, please retry later"
        assert "secret-429" not in str(dumped)
    if case == "upstream_timeout":
        assert error["message"] == "Upstream request timed out, please retry"
        assert "secret-timeout" not in str(dumped)
    if case == "tool_error":
        assert error["message"] == "domain failure: quota exceeded"
    if case == "crash":
        assert "secret" not in str(dumped).lower()
        assert "unexpected internal failure" not in str(dumped)
        assert "Traceback" not in str(dumped)


async def test_discovery_refusals_return_unknown_tool(clients):
    for mode in ("eager", "dynamic"):
        direct_disabled = await clients[mode].call_tool_mcp(DISABLED_TOOL, {"x": 1})
        assert direct_disabled.structured_content["error"]["code"] == UNKNOWN_TOOL, mode
    proxied_disabled = await proxied(clients["dynamic"], DISABLED_TOOL, {"x": 1})
    assert proxied_disabled.structured_content["error"]["code"] == UNKNOWN_TOOL
    proxied_app_only = await proxied(clients["dynamic"], APP_ONLY_TOOL, {"x": 1})
    assert proxied_app_only.structured_content["error"]["code"] == UNKNOWN_TOOL
    # Existing contract: app-only tools still run on a direct tools/call.
    for mode in ("eager", "dynamic"):
        direct = await clients[mode].call_tool_mcp(APP_ONLY_TOOL, {"x": 1})
        assert direct.is_error is False, mode
        assert direct.structured_content == {"x": 1}, mode


async def test_proxy_invalid_arguments_and_synthetic_targets(clients):
    missing = await clients["dynamic"].call_tool_mcp(CALL_TOOL_NAME, {})
    assert missing.is_error is True
    assert missing.structured_content["error"]["code"] == INVALID_ARGUMENTS

    wrong_type = await clients["dynamic"].call_tool_mcp(CALL_TOOL_NAME, {"name": 5})
    assert wrong_type.structured_content["error"]["code"] == INVALID_ARGUMENTS
    assert wrong_type.structured_content["error"]["details"]["errors"][0]["field"] == "name"
    assert "input_value" not in str(dump(wrong_type))
    assert "input_type" not in str(dump(wrong_type))

    malformed_fields = await clients["dynamic"].call_tool_mcp(
        CALL_TOOL_NAME, {"name": SEARCH_TOOL_NAME, "arguments": "bad"}
    )
    assert malformed_fields.structured_content["error"]["code"] == INVALID_ARGUMENTS
    assert (
        malformed_fields.structured_content["error"]["details"]["errors"][0]["field"]
        == "arguments"
    )
    assert "synthetic" not in malformed_fields.structured_content["error"]["message"]

    for target in (SEARCH_TOOL_NAME, CALL_TOOL_NAME):
        refused = await proxied(clients["dynamic"], target, {})
        assert refused.is_error is True, target
        error = refused.structured_content["error"]
        assert error["code"] == INVALID_ARGUMENTS, (target, error)
        assert "synthetic" in error["message"], target
        assert error["details"]["errors"][0]["type"] == "custom_error", target


@pytest.mark.parametrize(
    ("name", "code", "secret"),
    [
        ("get_pair", INTERNAL_ERROR, "middleware-secret"),
        ("tree", AUTHORIZATION_ERROR, None),
    ],
)
async def test_service_middleware_failures_are_normalized(
    middleware_clients, name, code, secret
):
    results = await both_ways(middleware_clients, name, {})
    for way, result in results.items():
        assert result.is_error is True, way
        error = result.structured_content["error"]
        assert error["code"] == code, (way, error)
        assert len(error["message"]) > 10, way
        if secret:
            assert secret not in str(dump(result)), way
    assert dump(results["direct"]) == dump(results["dynamic direct"])
    assert dump(results["direct"]) == dump(results["proxied"])


async def test_framework_errors_bypass_all_tool_response_limiter(middleware_clients):
    results = await both_ways(middleware_clients, "get_person", {})
    for way, result in results.items():
        assert result.is_error is True, way
        error = result.structured_content["error"]
        assert error["code"] == INVALID_ARGUMENTS, (way, error)
        assert len(error["message"]) > 10, way
    assert dump(results["direct"]) == dump(results["dynamic direct"])
    assert dump(results["direct"]) == dump(results["proxied"])


async def test_raw_protocol_failures_remain_jsonrpc_errors():
    server = make_server(
        "dynamic", ContractServer, transport="http", auth_enabled=False
    )
    app = server.create_asgi_app()
    path = urlsplit(server.http_endpoint_url()).path
    headers = {"accept": "application/json, text/event-stream"}
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            init_response = await client.post(path, json=initialize, headers=headers)
            session_headers = dict(headers)
            session_headers["mcp-session-id"] = init_response.headers["mcp-session-id"]
            await client.post(
                path,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                headers=session_headers,
            )
            missing_name = await client.post(
                path,
                json={
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"arguments": {}},
                },
                headers=session_headers,
            )
            wrong_name = await client.post(
                path,
                json={
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {"name": 5},
                },
                headers=session_headers,
            )
            bad_json = await client.post(
                path,
                content="{",
                headers={**session_headers, "content-type": "application/json"},
            )

    def sse_json(response):
        return next(
            json.loads(line[5:].strip())
            for line in response.text.splitlines()
            if line.startswith("data:")
        )

    for response in (missing_name, wrong_name):
        payload = sse_json(response)
        assert response.status_code == 200
        assert "result" not in payload
        assert payload["error"]["code"] == -32602
    parse_payload = bad_json.json()
    assert bad_json.status_code == 400
    assert "result" not in parse_payload
    assert parse_payload["error"]["code"] == -32700


async def test_http_auth_rejection_keeps_http_status():
    server = make_server(
        "dynamic", TokenServer, transport="http", auth_enabled=True
    )
    app = server.create_asgi_app()
    path = urlsplit(server.http_endpoint_url()).path
    headers = {"accept": "application/json, text/event-stream"}
    initialize = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    tools_call = {
        "jsonrpc": "2.0",
        "id": 2,
        "method": "tools/call",
        "params": {"name": "get_person", "arguments": {"name": "ann"}},
    }
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            responses = [
                await client.post(path, json=initialize, headers=headers),
                await client.post(path, json=tools_call, headers=headers),
                await client.post(
                    path,
                    json=tools_call,
                    headers={**headers, "authorization": "Bearer wrong-token"},
                ),
            ]
    for response in responses:
        assert response.status_code == 401
        assert "structuredContent" not in response.text
        assert "isError" not in response.text


@pytest.mark.parametrize("transport", TRANSPORTS)
@pytest.mark.parametrize("mode", MODES)
async def test_tool_mcp_error_stays_a_protocol_error(transport, mode):
    async with connect(
        transport, mode, server_class=ProtocolServer, **CLIENT_TIMEOUTS
    ) as client:
        with pytest.raises(MCPError) as direct_raised:
            await client.call_tool_mcp("missing_capability", {})
        if mode == "dynamic":
            with pytest.raises(MCPError) as proxied_raised:
                await proxied(client, "missing_capability", {})
            assert (
                proxied_raised.value.error.code
                == direct_raised.value.error.code
                == MISSING_REQUIRED_CLIENT_CAPABILITY
            )
    assert direct_raised.value.error.code == MISSING_REQUIRED_CLIENT_CAPABILITY
    assert "required capability" in str(direct_raised.value)
    assert "structuredContent" not in str(direct_raised.value)


async def test_framework_error_wire_envelopes_match_across_transports():
    seen: dict[str, dict[str, dict]] = {}

    def record(label: str, transport: str, result) -> None:
        seen.setdefault(label, {})[transport] = dump(result)

    for transport in TRANSPORTS:
        async with transport_clients(transport, both_modes()) as connected:
            for case, (name, arguments, _code) in FRAMEWORK_FAILURE_CASES.items():
                results = await both_ways(connected, name, arguments)
                for way, result in results.items():
                    record(f"{case}:{way}", transport, result)
            for mode in MODES:
                record(
                    f"disabled:{mode}:direct",
                    transport,
                    await connected[mode].call_tool_mcp(DISABLED_TOOL, {"x": 1}),
                )
            record(
                "disabled:dynamic:proxied",
                transport,
                await proxied(connected["dynamic"], DISABLED_TOOL, {"x": 1}),
            )
            record(
                "app_only:proxied",
                transport,
                await proxied(connected["dynamic"], APP_ONLY_TOOL, {"x": 1}),
            )
            for label, arguments in (
                ("proxy_missing", {}),
                ("proxy_wrong_type", {"name": 5}),
                (
                    "proxy_target_fields",
                    {"name": SEARCH_TOOL_NAME, "arguments": "bad"},
                ),
            ):
                record(
                    label,
                    transport,
                    await connected["dynamic"].call_tool_mcp(CALL_TOOL_NAME, arguments),
                )
            for target in (SEARCH_TOOL_NAME, CALL_TOOL_NAME):
                record(
                    f"synthetic:{target}",
                    transport,
                    await proxied(connected["dynamic"], target, {}),
                )

    for transport in TRANSPORTS:
        async with transport_clients(
            transport, both_modes(server_class=MiddlewareFailureServer)
        ) as connected:
            for name in ("get_pair", "tree"):
                results = await both_ways(connected, name, {})
                for way, result in results.items():
                    record(f"middleware:{name}:{way}", transport, result)
        async with transport_clients(
            transport, both_modes(server_class=GlobalMiddlewareFailureServer)
        ) as connected:
            results = await both_ways(connected, "get_person", {"name": "ann"})
            for way, result in results.items():
                record(f"global-middleware:{way}", transport, result)

    for label, per_transport in seen.items():
        assert set(per_transport) == set(TRANSPORTS), label
        baseline = per_transport["memory"]
        for transport in ("http", "stdio"):
            assert per_transport[transport] == baseline, (
                label,
                transport,
                baseline,
                per_transport[transport],
            )


async def test_auth_middleware_refusals_follow_visibility_and_scope():
    async with token_clients("dynamic", AuthMiddlewareServer) as dynamic:
        admin = dynamic["admin-token"]
        reader = dynamic["reader-token"]
        # Missing and disabled tools stay ambiguous unknown_tool through both paths.
        for name in ("no_such_tool", DISABLED_TOOL):
            direct = await admin.call_tool_mcp(name, {})
            through_proxy = await proxied(admin, name, {})
            assert direct.structured_content["error"]["code"] == UNKNOWN_TOOL, name
            assert through_proxy.structured_content["error"]["code"] == UNKNOWN_TOOL, name
            assert dump(through_proxy) == dump(direct), name

        # A resolvable tool denied by the global scope check is authorization_error,
        # with the same tool-independent safe message direct and proxied.
        direct = await reader.call_tool_mcp("get_person", {"name": "ann"})
        through_proxy = await proxied(reader, "get_person", {"name": "ann"})
        assert direct.structured_content["error"]["code"] == AUTHORIZATION_ERROR
        assert through_proxy.structured_content["error"]["code"] == AUTHORIZATION_ERROR
        assert dump(through_proxy) == dump(direct)

        # An auth=-hidden tool stays unknown_tool under the reader token both paths.
        hidden_direct = await reader.call_tool_mcp("admin_only", RESTRICTED_ARGUMENTS)
        hidden_proxied = await proxied(reader, "admin_only", RESTRICTED_ARGUMENTS)
        assert hidden_direct.structured_content["error"]["code"] == UNKNOWN_TOOL
        assert hidden_proxied.structured_content["error"]["code"] == UNKNOWN_TOOL
        assert dump(hidden_proxied) == dump(hidden_direct)



async def test_in_process_call_tool_keeps_exception_behavior():
    for mode in MODES:
        app = make_server(mode, ContractServer).create_mcp_app()
        success = await app.call_tool("get_person", {"name": "ann"})
        assert success.is_error is False
        with pytest.raises(FastMCPValidationError):
            await app.call_tool("get_person", {})
        with pytest.raises(NotFoundError):
            await app.call_tool("no_such_tool", {})
        with pytest.raises(ToolError):
            await app.call_tool("crash", {})


@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize(
    "server_class", [VersionedServer, VersionedAuthMiddlewareServer]
)
async def test_versioned_tool_visibility_uses_requested_version(mode, server_class):
    app = make_server(mode, server_class).create_mcp_app()
    async with Client(app) as client:
        missing_version = await client.call_tool_mcp(
            "versioned_add",
            {"a": 1, "b": 2},
            meta={"fastmcp": {"version": "9.9"}},
        )
        assert missing_version.is_error is True
        assert (
            missing_version.structured_content["error"]["code"] == UNKNOWN_TOOL
        )
        matched = await client.call_tool_mcp(
            "versioned_add",
            {"a": 1, "b": 2},
            meta={"fastmcp": {"version": "1.0"}},
        )
        assert matched.is_error is False
        assert matched.structured_content == {"result": 3}


async def test_rate_limiting_middleware_mcp_error_stays_protocol_direct_and_proxied():
    server = make_server("dynamic", RateLimitedServer)
    mcp = server.create_mcp_app()
    limiter = next(
        m for m in mcp.middleware if isinstance(m, RateLimitingMiddleware)
    )
    async with Client(mcp) as client:
        limiter.global_limiter.tokens = 0
        with pytest.raises(MCPError) as direct_raised:
            await client.call_tool_mcp("get_person", {"name": "ann"})
        limiter.global_limiter.tokens = 1
        with pytest.raises(MCPError) as proxied_raised:
            await proxied(client, "get_person", {"name": "ann"})
    assert direct_raised.value.error.code == -32000
    assert proxied_raised.value.error.code == direct_raised.value.error.code
    assert proxied_raised.value.error.message == direct_raised.value.error.message


async def test_error_handling_middleware_unwraps_to_error_envelopes():
    for mode in MODES:
        app = make_server(mode, ErrorHandlingMiddlewareServer).create_mcp_app()
        async with Client(app) as client:
            crash = await client.call_tool_mcp("crash", {})
            assert crash.is_error is True
            assert crash.structured_content["error"]["code"] == INTERNAL_ERROR
            assert "secret" not in str(dump(crash)).lower()
            missing = await client.call_tool_mcp("get_person", {})
            assert missing.structured_content["error"]["code"] == INVALID_ARGUMENTS
            if mode == "dynamic":
                proxied_crash = await proxied(client, "crash", {})
                assert dump(proxied_crash) == dump(crash)
                proxied_missing = await proxied(client, "get_person", {})
                assert dump(proxied_missing) == dump(missing)


async def test_in_process_error_handling_middleware_preserves_mcp_error():
    for mode in MODES:
        app = make_server(mode, ErrorHandlingMiddlewareServer).create_mcp_app()
        with pytest.raises(MCPError) as crash:
            await app.call_tool("crash", {})
        assert crash.value.error.code == -32603
        assert isinstance(crash.value.__cause__, ToolError)
        with pytest.raises(MCPError) as missing:
            await app.call_tool("get_person", {})
        assert missing.value.error.code in {-32602, -32603}
        assert isinstance(missing.value.__cause__, FastMCPValidationError)
        with pytest.raises(MCPError) as unknown:
            await app.call_tool("no_such_tool", {})
        assert unknown.value.error.code == -32001
        assert isinstance(unknown.value.__cause__, NotFoundError)

async def test_auth_middleware_refusals_in_eager_mode():
    async with token_clients("eager", AuthMiddlewareServer) as eager:
        admin = eager["admin-token"]
        reader = eager["reader-token"]
        missing = await admin.call_tool_mcp("no_such_tool", {})
        assert missing.structured_content["error"]["code"] == UNKNOWN_TOOL
        hidden = await reader.call_tool_mcp("admin_only", RESTRICTED_ARGUMENTS)
        assert hidden.structured_content["error"]["code"] == UNKNOWN_TOOL
        denied = await reader.call_tool_mcp("get_person", {"name": "ann"})
        assert denied.structured_content["error"]["code"] == AUTHORIZATION_ERROR


@pytest.mark.parametrize("mode", MODES)
async def test_nested_provider_composition_keeps_exception_behavior(mode):
    app = make_server(mode, CompositionServer).create_mcp_app()
    async with Client(app) as client:
        success = await client.call_tool_mcp("compose", {})
        assert success.is_error is False
        assert "ann" in str(success.content[0].text)
        caught = await client.call_tool_mcp("compose_catches_failure", {})
        assert caught.is_error is False
        assert caught.content[0].text == "ToolError"
