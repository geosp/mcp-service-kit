"""Tests for progressive tool discovery (dynamic mode)."""

import asyncio
import json
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit

import httpx2
import pytest
from fastmcp import Client, Context, FastMCP
from fastmcp.client.transports import StdioTransport
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware
from fastmcp.tools import Tool

from mcp_service_kit import BaseServerConfig, BaseService
from mcp_service_kit.discovery import (
    CALL_TOOL_NAME,
    INSTRUCTIONS_TOOL_NAME,
    SEARCH_TOOL_NAME,
    bootstrap_instructions,
    build_search_transform,
    find_reserved_collisions,
)

from .conftest import DummyServer, DummyService

DETAILED = "Always verify results before saving. Secret recipe: salted double-check."


def make_server(server_class=DummyServer, service=None, **config):
    return server_class(BaseServerConfig(**config), service or DummyService())


def search_names(result):
    """Tool names from a search_tools result."""
    return [entry["name"] for entry in result.data]


class ManyService(BaseService):
    """A service with enough tools to make discovery meaningful."""

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "many"

    def register_mcp_tools(self, mcp) -> None:
        def needs_admin(ctx) -> bool:
            return bool(ctx.token and "admin" in ctx.token.scopes)

        @mcp.tool()
        def add(a: int, b: int) -> int:
            """Add two numbers"""
            return a + b

        @mcp.tool()
        async def multiply(a: float, b: float) -> float:
            """Multiply two numbers"""
            return a * b

        @mcp.tool()
        async def divide(a: float, b: float) -> float:
            """Divide one number by another"""
            return a / b

        @mcp.tool()
        async def need_confirm(ctx: Context) -> str:
            """Ask the user to confirm an operation before running it"""
            answer = await ctx.elicit("Proceed?", response_type=bool)
            return f"answer={answer.action}"

        @mcp.tool(auth=needs_admin)
        def admin_reboot(target: str) -> str:
            """Reboot a server, for administrators only"""
            return f"rebooted {target}"

        @mcp.tool()
        def retired_tool(x: int) -> int:
            """A retired tool that is disabled at startup"""
            return x

        mcp.add_tool(
            Tool.from_function(
                lambda x: x,
                name="app_only_tool",
                description="An app-only tool hidden from the model",
                meta={"ui": {"visibility": ["app"]}},
            )
        )

        mcp.disable(names={"retired_tool"})


class InstructionsServer(DummyServer):
    instructions = DETAILED


class OverrideServer(InstructionsServer):
    def bootstrap_instructions(self):
        return "OVERRIDDEN BOOTSTRAP GUIDANCE"


class EmptyBootstrapServer(InstructionsServer):
    def bootstrap_instructions(self):
        return ""


class CountingMiddleware(Middleware):
    def __init__(self):
        self.calls = []

    async def on_call_tool(self, context, call_next):
        self.calls.append(context.message.name)
        return await call_next(context)


class MiddlewareServer(DummyServer):
    def __init__(self, config, service):
        super().__init__(config, service)
        self.middleware = CountingMiddleware()

    def create_middleware(self):
        return [self.middleware]


def colliding_service(name):
    class CollidingService(BaseService):
        def initialize(self) -> None:
            pass

        def get_service_name(self) -> str:
            return "collider"

        def register_mcp_tools(self, mcp) -> None:
            @mcp.tool()
            def victim(x: int) -> int:
                """A harmless tool"""
                return x

            if name == "call_tool":
                @mcp.tool()
                def call_tool(x: int) -> int:  # noqa: F811
                    return x
            elif name == "search_tools":
                @mcp.tool()
                def search_tools(q: str = "") -> str:
                    return q
            else:
                @mcp.tool()
                def get_instructions() -> str:
                    """Shadow of the kit tool"""
                    return "service wins"

    return CollidingService()


class MountService(BaseService):
    def __init__(self, sub):
        self.sub = sub

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "mounting"

    def register_mcp_tools(self, mcp) -> None:
        mcp.mount(self.sub)


# --------------------------------------------------------------------- pure functions


def test_find_reserved_collisions_sorts_matches():
    assert find_reserved_collisions(["a", "call_tool", "search_tools"], ["call_tool", "search_tools"]) == ["call_tool", "search_tools"]
    assert find_reserved_collisions(["add", "multiply"], ["call_tool", "search_tools"]) == []
    assert find_reserved_collisions(["x", "x", "add"], ["add"]) == ["add"]


def test_bootstrap_instructions_advertises_only_existing_operations():
    text = bootstrap_instructions("A small service.", has_detailed=False)
    assert "A small service." in text
    assert SEARCH_TOOL_NAME in text
    assert CALL_TOOL_NAME in text
    assert INSTRUCTIONS_TOOL_NAME not in text

    detailed = bootstrap_instructions("A small service.", has_detailed=True)
    assert INSTRUCTIONS_TOOL_NAME in detailed
    assert "before your first tool call" in detailed


def test_bootstrap_instructions_empty_description():
    text = bootstrap_instructions("", has_detailed=False)
    assert SEARCH_TOOL_NAME in text


# --------------------------------------------------------------------- catalog shape


async def test_dynamic_mode_shows_only_discovery_tools():
    mcp = make_server().create_mcp_app()
    async with Client(mcp) as client:
        names = [t.name for t in await client.list_tools()]
        assert names == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]
        assert "Dummy server for tests" in client.instructions
        assert SEARCH_TOOL_NAME in client.instructions


async def test_dynamic_mode_pins_get_instructions():
    mcp = make_server(InstructionsServer).create_mcp_app()
    async with Client(mcp) as client:
        names = {t.name for t in await client.list_tools()}
        assert names == {INSTRUCTIONS_TOOL_NAME, SEARCH_TOOL_NAME, CALL_TOOL_NAME}


async def test_dynamic_mode_does_not_leak_detailed_instructions():
    mcp = make_server(InstructionsServer).create_mcp_app()
    async with Client(mcp) as client:
        assert "Secret recipe" not in client.instructions
        result = await client.call_tool(SEARCH_TOOL_NAME, {"query": "instructions"})
        assert "Secret recipe" not in json.dumps(result.data)


async def test_get_instructions_returns_detailed_instructions():
    mcp = make_server(InstructionsServer).create_mcp_app()
    async with Client(mcp) as client:
        result = await client.call_tool(INSTRUCTIONS_TOOL_NAME, {})
        assert result.data == DETAILED


async def test_bootstrap_instructions_hook_override():
    mcp = make_server(OverrideServer).create_mcp_app()
    async with Client(mcp) as client:
        assert client.instructions == "OVERRIDDEN BOOTSTRAP GUIDANCE"
        assert "Secret recipe" not in client.instructions


async def test_bootstrap_hook_empty_string_sends_no_text():
    mcp = make_server(EmptyBootstrapServer).create_mcp_app()
    async with Client(mcp) as client:
        assert not client.instructions


async def test_kit_instructions_tool_is_annotated_read_only():
    mcp = make_server(InstructionsServer).create_mcp_app()
    tool = await mcp.get_tool(INSTRUCTIONS_TOOL_NAME)
    assert tool.annotations is not None
    assert tool.annotations.read_only_hint is True
    assert tool.annotations.idempotent_hint is True


# --------------------------------------------------------------------- search + dispatch


async def test_search_finds_tool_by_exact_name_and_task():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp) as client:
        by_name = await client.call_tool(SEARCH_TOOL_NAME, {"query": "multiply"})
        assert "multiply" in search_names(by_name)
        by_task = await client.call_tool(SEARCH_TOOL_NAME, {"query": "add two numbers"})
        assert "add" in search_names(by_task)
        entry = next(e for e in by_name.data if e["name"] == "multiply")
        assert "inputSchema" in entry


async def test_search_result_is_bounded_by_max_results():
    mcp = make_server(service=ManyService(), tool_search_max_results=2).create_mcp_app()
    async with Client(mcp) as client:
        result = await client.call_tool(SEARCH_TOOL_NAME, {"query": "number"})
        assert len(result.data) <= 2


async def test_search_without_match_returns_empty():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp) as client:
        result = await client.call_tool(
            SEARCH_TOOL_NAME, {"query": "qqzz xyzzy nonexistent frobnicate"}
        )
        assert result.data == []


async def test_proxied_call_matches_eager_call():
    service = ManyService()
    dynamic = make_server(service=service).create_mcp_app()
    eager = make_server(service=ManyService(), tool_discovery="eager").create_mcp_app()
    async with Client(dynamic) as dyn_client, Client(eager) as eager_client:
        proxied = await dyn_client.call_tool(
            CALL_TOOL_NAME, {"name": "multiply", "arguments": {"a": 2.0, "b": 3.0}}
        )
        direct = await eager_client.call_tool("multiply", {"a": 2.0, "b": 3.0})
        assert proxied.data == direct.data == 6.0
        assert proxied.structured_content == direct.structured_content

        proxied_add = await dyn_client.call_tool(
            CALL_TOOL_NAME, {"name": "add", "arguments": {"a": 2, "b": 3}}
        )
        assert proxied_add.data == 5


async def test_proxied_errors_match_eager_errors():
    dynamic = make_server(service=ManyService()).create_mcp_app()
    eager = make_server(service=ManyService(), tool_discovery="eager").create_mcp_app()
    async with Client(dynamic) as dyn_client, Client(eager) as eager_client:
        with pytest.raises(ToolError) as dyn_exc:
            await dyn_client.call_tool(
                CALL_TOOL_NAME, {"name": "divide", "arguments": {"a": 1.0, "b": 0}}
            )
        with pytest.raises(ToolError) as eager_exc:
            await eager_client.call_tool("divide", {"a": 1.0, "b": 0})
        assert type(dyn_exc.value) is type(eager_exc.value)

        with pytest.raises(ToolError) as bad_args:
            await dyn_client.call_tool(
                CALL_TOOL_NAME, {"name": "add", "arguments": {"a": 1}}
            )
        assert "missing" in str(bad_args.value).lower()


async def test_unknown_or_synthetic_name_rejected_through_proxy():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="Unknown tool"):
            await client.call_tool(CALL_TOOL_NAME, {"name": "not_a_tool", "arguments": {}})
        with pytest.raises(ToolError, match="synthetic"):
            await client.call_tool(CALL_TOOL_NAME, {"name": CALL_TOOL_NAME, "arguments": {}})


# --------------------------------------------------------------------- security


async def test_invisible_tools_absent_from_search_and_dispatch():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp) as client:
        for query in ("admin reboot server", "retired tool", "app only tool"):
            names = search_names(await client.call_tool(SEARCH_TOOL_NAME, {"query": query}))
            assert "admin_reboot" not in names
            assert "retired_tool" not in names
            assert "app_only_tool" not in names
        for hidden in ("admin_reboot", "retired_tool", "app_only_tool"):
            with pytest.raises(ToolError, match="Unknown tool"):
                await client.call_tool(
                    CALL_TOOL_NAME, {"name": hidden, "arguments": {"x": 1, "target": "a"}}
                )


async def test_guessed_authorization_bypass_rejected():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp) as client:
        with pytest.raises(ToolError, match="Unknown tool"):
            await client.call_tool(CALL_TOOL_NAME, {"name": "admin_reboot", "arguments": {"target": "db"}})


# --------------------------------------------------------------------- elicitation


async def elicit_yes(message, response_type, params, context):
    return True


async def test_elicitation_works_through_proxy():
    mcp = make_server(service=ManyService()).create_mcp_app()
    async with Client(mcp, elicitation_handler=elicit_yes, mode="legacy") as client:
        result = await client.call_tool(
            CALL_TOOL_NAME, {"name": "need_confirm", "arguments": {}}
        )
        assert result.data == "answer=accept"


# --------------------------------------------------------------------- middleware


async def test_middleware_runs_twice_per_proxied_call():
    server = make_server(MiddlewareServer)
    mcp = server.create_mcp_app()
    async with Client(mcp) as client:
        await client.call_tool(CALL_TOOL_NAME, {"name": "add", "arguments": {"a": 1, "b": 2}})
    # Pinned FastMCP behavior: outer call_tool + inner real tool.
    assert server.middleware.calls == [CALL_TOOL_NAME, "add"]


# --------------------------------------------------------------------- eager mode


async def test_eager_mode_is_unchanged():
    mcp = make_server(InstructionsServer, tool_discovery="eager").create_mcp_app()
    async with Client(mcp) as client:
        names = [t.name for t in await client.list_tools()]
        assert names == ["add"]
        assert client.instructions == DETAILED
        assert mcp.instructions == DETAILED


# --------------------------------------------------------------------- collisions


@pytest.mark.parametrize("reserved_name", ["call_tool", "search_tools", "get_instructions"])
async def test_reserved_collision_fails_startup_in_dynamic_mode(reserved_name):
    server_class = (
        InstructionsServer if reserved_name == "get_instructions" else DummyServer
    )
    mcp = make_server(server_class, service=colliding_service(reserved_name)).create_mcp_app()
    with pytest.raises(RuntimeError) as exc_info:
        async with Client(mcp):
            pass
    assert reserved_name in str(exc_info.value)
    assert "eager" in str(exc_info.value)


@pytest.mark.parametrize("reserved_name", ["call_tool", "search_tools", "get_instructions"])
async def test_colliding_service_runs_fine_in_eager_mode(reserved_name):
    mcp = make_server(
        InstructionsServer if reserved_name == "get_instructions" else DummyServer,
        service=colliding_service(reserved_name),
        tool_discovery="eager",
    ).create_mcp_app()
    async with Client(mcp) as client:
        names = {t.name for t in await client.list_tools()}
        assert "victim" in names
        assert reserved_name in names


async def test_collision_from_mounted_server_blocks_startup():
    sub = FastMCP("sub")

    @sub.tool()
    def call_tool(x: int) -> int:
        return x

    mcp = make_server(service=MountService(sub)).create_mcp_app()
    with pytest.raises(RuntimeError, match="call_tool"):
        async with Client(mcp):
            pass


@pytest.mark.parametrize("kind", ["auth", "disabled"])
async def test_hidden_collision_in_mounted_server_is_a_documented_limit(kind):
    # Limit: FastMCPProvider lists a mounted server through its filtered
    # list_tools(), so a hidden (auth-only or disabled) reserved-name tool
    # inside a mounted server is not reported at startup. Visible mounted
    # collisions are caught; the README, ARCHITECTURE and CHANGELOG say so.
    sub = FastMCP("sub")

    def needs_admin(ctx) -> bool:
        return bool(ctx.token and "admin" in ctx.token.scopes)

    if kind == "auth":
        @sub.tool(auth=needs_admin)
        def call_tool(x: int) -> int:
            return x
    else:
        @sub.tool()
        def call_tool(x: int) -> int:
            return x
        sub.disable(names={"call_tool"})

    mcp = make_server(service=MountService(sub)).create_mcp_app()
    async with Client(mcp) as client:
        names = [t.name for t in await client.list_tools()]
        assert names == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]


async def test_collision_error_message_is_actionable():
    mcp = make_server(service=colliding_service("search_tools")).create_mcp_app()
    with pytest.raises(RuntimeError, match="MCP_TOOL_DISCOVERY=eager"):
        async with Client(mcp):
            pass


class HiddenCollidingService(BaseService):
    """Registers a reserved-name tool that an anonymous caller cannot see."""

    def __init__(self, kind):
        self.kind = kind

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "hidden-collider"

    def register_mcp_tools(self, mcp) -> None:
        def needs_admin(ctx) -> bool:
            return bool(ctx.token and "admin" in ctx.token.scopes)

        if self.kind == "auth":
            @mcp.tool(auth=needs_admin)
            def call_tool(x: int) -> int:  # noqa: F811
                return x
        elif self.kind == "app_only":
            mcp.add_tool(
                Tool.from_function(
                    lambda x: x,
                    name="search_tools",
                    description="An app-only tool hidden from the model",
                    meta={"ui": {"visibility": ["app"]}},
                )
            )
        elif self.kind == "tag_disabled":
            @mcp.tool(tags={"internal"})
            def call_tool(x: int) -> int:  # noqa: F811
                return x
            mcp.disable(tags={"internal"})
        elif self.kind == "instr_auth":
            @mcp.tool(auth=needs_admin)
            def get_instructions() -> str:  # noqa: F811
                """Shadow of the kit tool"""
                return "service wins"
        else:  # instr_disabled
            @mcp.tool()
            def get_instructions() -> str:  # noqa: F811
                """Shadow of the kit tool"""
                return "service wins"
            mcp.disable(names={"get_instructions"})


async def test_auth_restricted_collision_fails_startup():
    mcp = make_server(service=HiddenCollidingService("auth")).create_mcp_app()
    with pytest.raises(RuntimeError, match="call_tool"):
        async with Client(mcp):
            pass


async def test_app_only_collision_fails_startup():
    mcp = make_server(service=HiddenCollidingService("app_only")).create_mcp_app()
    with pytest.raises(RuntimeError, match="search_tools"):
        async with Client(mcp):
            pass


async def test_asgi_startup_fails_on_hidden_collision():
    server = make_server(
        service=HiddenCollidingService("auth"),
        transport="http", auth_enabled=False,
    )
    app = server.create_asgi_app()
    with pytest.raises(ValueError, match="call_tool.*eager"):
        async with app.router.lifespan_context(app):
            pass


async def test_tag_disabled_collision_fails_startup():
    mcp = make_server(service=HiddenCollidingService("tag_disabled")).create_mcp_app()
    with pytest.raises(RuntimeError, match="call_tool"):
        async with Client(mcp):
            pass


@pytest.mark.parametrize("kind", ["instr_auth", "instr_disabled"])
async def test_hidden_get_instructions_overwrite_fails_startup(kind):
    # FastMCP 4.1.3 overwrites the kit's get_instructions silently; the
    # marker check must see hidden overwrites, not just visible ones.
    mcp = make_server(
        InstructionsServer, service=HiddenCollidingService(kind)
    ).create_mcp_app()
    with pytest.raises(RuntimeError, match="get_instructions"):
        async with Client(mcp):
            pass


# --------------------------------------------------------------------- transports


async def test_asgi_initialize_carries_bootstrap_not_detailed():
    server = make_server(InstructionsServer, transport="http", auth_enabled=False)
    app = server.create_asgi_app()
    path = urlsplit(server.http_endpoint_url()).path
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
    headers = {"accept": "application/json, text/event-stream"}
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with httpx2.AsyncClient(transport=transport, base_url="http://test") as client:
            init_response = await client.post(path, json=initialize, headers=headers)
            session = dict(headers)
            session["mcp-session-id"] = init_response.headers["mcp-session-id"]
            await client.post(
                path,
                json={"jsonrpc": "2.0", "method": "notifications/initialized"},
                headers=session,
            )
            tools_response = await client.post(
                path, json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
                headers=session,
            )

    init_payload = next(
        json.loads(line[5:].strip())
        for line in init_response.text.splitlines()
        if line.startswith("data:")
    )
    assert "Secret recipe" not in init_payload["result"]["instructions"]
    tools_payload = next(
        json.loads(line[5:].strip())
        for line in tools_response.text.splitlines()
        if line.startswith("data:")
    )
    assert {t["name"] for t in tools_payload["result"]["tools"]} == {
        INSTRUCTIONS_TOOL_NAME, SEARCH_TOOL_NAME, CALL_TOOL_NAME
    }


async def test_asgi_startup_fails_on_collision():
    server = make_server(
        DummyServer, service=colliding_service("call_tool"),
        transport="http", auth_enabled=False,
    )
    app = server.create_asgi_app()
    with pytest.raises(ValueError, match="call_tool.*eager"):
        async with app.router.lifespan_context(app):
            pass


async def test_stdio_config_builds_discovery_interface():
    # The in-memory client bypasses the transport; this checks the app that
    # run_stdio_transport() serves. The real stdio wire path is covered by
    # test_real_stdio_subprocess_shows_discovery_interface below.
    mcp = make_server(transport="stdio").create_mcp_app()
    async with Client(mcp) as client:
        names = [t.name for t in await client.list_tools()]
        assert names == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]


STDIO_SERVER_SCRIPT = Path(__file__).parent / "discovery_stdio_server.py"


async def test_real_stdio_subprocess_shows_discovery_interface():
    # The script calls BaseMCPServer.run(), so this also covers the kit's
    # stdio path: validate_configuration, service.initialize and
    # run_stdio_transport on the wire.
    transport = StdioTransport(
        sys.executable,
        [str(STDIO_SERVER_SCRIPT)],
        keep_alive=False,
    )
    async with Client(transport) as client:
        names = [t.name for t in await client.list_tools()]
        assert names == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]
        assert "Discovery stdio service" in client.instructions


async def test_real_stdio_subprocess_fails_on_collision():
    process = await asyncio.create_subprocess_exec(
        sys.executable,
        str(STDIO_SERVER_SCRIPT),
        env={**os.environ, "PROBE_KIND": "collision"},
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await asyncio.wait_for(process.communicate(), timeout=60)
    assert process.returncode == 1
    assert b"Configuration error" in stderr
    assert b"call_tool" in stderr
    assert b"MCP_TOOL_DISCOVERY=eager" in stderr


# --------------------------------------------------------------------- transform builder


def test_build_search_transform_type():
    from fastmcp.server.transforms.search import BM25SearchTransform

    transform = build_search_transform(7, ["pinned"])
    assert isinstance(transform, BM25SearchTransform)
    # max_results and always_visible wiring is exercised behaviorally above.
