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

from mcp_service_kit import BaseServerConfig
from mcp_service_kit.discovery import CALL_TOOL_NAME, SEARCH_TOOL_NAME

from .contract_service import (
    APP_ONLY_TOOL,
    DISABLED_TOOL,
    FAILING_TOOLS,
    LEGACY_TOOLS,
    MOUNTED_RESTRICTED_TOOL,
    MOUNTED_TYPED_TOOL,
    RESTRICTED_TOOL,
    SERVICE_NAME,
    SERVICE_VERSION,
    STRUCTURED_ERROR_TOOL,
    TYPED_TOOLS,
    ContractServer,
    ContractService,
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
    return server_class(settings, ContractService())


def stdio_env(tool_discovery: str) -> dict[str, str]:
    """The test process's environment without the kit's MCP_* settings."""
    env = {k: v for k, v in os.environ.items() if not is_kit_variable(k)}
    env.update(
        PROBE_KIND="contract", MCP_TRANSPORT="stdio", MCP_TOOL_DISCOVERY=tool_discovery
    )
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
async def connect(transport: str, tool_discovery: str, **client_kwargs):
    """Yield a connected Client for one transport and discovery mode.

    Args:
        transport: "memory", "http" or "stdio"
        tool_discovery: "eager" or "dynamic"
        client_kwargs: Passed to Client, e.g. mode="legacy"
    """
    async with AsyncExitStack() as stack:
        if transport == "memory":
            target = make_server(tool_discovery).create_mcp_app()
        elif transport == "http":
            server = make_server(tool_discovery, transport="http", auth_enabled=False)
            app = server.create_asgi_app()
            await stack.enter_async_context(app.router.lifespan_context(app))
            target = asgi_transport(server, app)
        else:
            target = StdioTransport(
                sys.executable,
                [str(STDIO_SERVER_SCRIPT)],
                env=stdio_env(tool_discovery),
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


@pytest_asyncio.fixture(scope="module", loop_scope="module", params=TRANSPORTS)
async def clients(request):
    """{"transport": name, "eager": Client, "dynamic": Client}, connected once per module."""

    @asynccontextmanager
    async def open_clients():
        async with AsyncExitStack() as stack:
            connected = {"transport": request.param}
            for mode in MODES:
                connected[mode] = await stack.enter_async_context(connect(request.param, mode))
            yield connected

    async with held_in_own_task(open_clients) as connected:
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
        assert found is trusted, name
        assert (name in eager_names) is trusted, name
        assert through_proxy.is_error is not trusted, name
        assert direct.is_error is not trusted, name
        if trusted:
            assert dump(through_proxy) == dump(direct), name
            assert direct.structured_content == {"result": payload}, name


class TokenServer(ContractServer):
    tokens = {
        "admin-token": {"client_id": "operator", "scopes": ["admin"]},
        "reader-token": {"client_id": "reader", "scopes": []},
    }


@asynccontextmanager
async def token_clients(tool_discovery: str):
    """One TokenServer over HTTP, and a connected client for each of its tokens."""
    server = make_server(tool_discovery, TokenServer, transport="http", auth_enabled=True)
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
                assert found is allowed, (token, name)
                assert through_proxy.is_error is not allowed, (token, name)
                assert direct.is_error is not allowed, (token, name)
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
