"""Unit tests for the kit's output validation middleware (R4, R5, R6, R12).

The middleware runs here against a stub server and a stub `call_next`, so
each test controls exactly which tool the lookup finds and what the tool
returned. test_contract.py checks the same behavior on the wire.
"""

import datetime
import socket
import threading
from types import SimpleNamespace

import mcp_types as mt
import pytest
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools import InputRequiredToolResult, Tool, ToolResult

from mcp_service_kit.discovery import CALL_TOOL_NAME, SEARCH_TOOL_NAME
from mcp_service_kit.validation import (
    MAX_MESSAGE_LENGTH,
    OUTPUT_VALIDATION_FAILED,
    OutputValidationMiddleware,
)

from .contract_service import Counter, Node, Page, Person


def typed_tool(name: str, model: type) -> Tool:
    def fn() -> model:  # type: ignore[valid-type]
        ...

    return Tool.from_function(fn, name=name)


def schema_tool(name: str, output_schema: dict | None) -> Tool:
    def fn() -> dict:
        ...

    return Tool.from_function(fn, name=name, output_schema=output_schema)


class StubServer:
    """Stands in for FastMCP: get_tool() answers from a dict and records lookups."""

    def __init__(self, *tools: Tool) -> None:
        self.tools = {tool.name: tool for tool in tools}
        self.lookups: list[tuple[str, object]] = []

    async def get_tool(self, name, version=None):
        self.lookups.append((name, version))
        return self.tools.get(name)


async def run(server: StubServer, name: str, result, *, middleware=None, meta=None):
    """Call the middleware once; return what it returned."""
    middleware = middleware or OutputValidationMiddleware()
    context = MiddlewareContext(
        message=mt.CallToolRequestParams(name=name, arguments={}, meta=meta),
        fastmcp_context=SimpleNamespace(fastmcp=server),
    )

    async def call_next(_context):
        return result

    return await middleware.on_call_tool(context, call_next)


def error_of(result: ToolResult) -> dict:
    assert result.is_error is True
    error = result.structured_content["error"]
    assert error["code"] == OUTPUT_VALIDATION_FAILED
    assert [block.text for block in result.content] == [error["message"]]
    assert len(error["message"]) <= MAX_MESSAGE_LENGTH
    return error


# --------------------------------------------------------------------- what is checked


async def test_a_conforming_result_passes_unchanged():
    result = ToolResult(structured_content={"name": "ann"})
    assert await run(StubServer(typed_tool("get_person", Person)), "get_person", result) is result


async def test_a_nonconforming_result_becomes_an_output_validation_error():
    payload = {"nickname": 5}
    result = ToolResult(structured_content=payload, meta={"trace": "t1"})
    out = await run(StubServer(typed_tool("get_person", Person)), "get_person", result)
    error = error_of(out)
    assert "'get_person'" in error["message"] and "$" in error["message"]
    assert error["details"] == {"structured_content": payload}
    assert out.meta == {"trace": "t1"}


async def test_the_error_result_drops_the_wrap_result_flag():
    # FastMCP flags a wrapped scalar in meta, but the error result isn't
    # wrapped, so a client unwrapping on that flag would misread it.
    tool = typed_tool("count", int)
    assert tool.output_schema["x-fastmcp-wrap-result"] is True
    result = ToolResult(
        structured_content={"result": "oops"},
        meta={"fastmcp": {"wrap_result": True, "keep": 1}, "trace": "t1"},
    )
    out = await run(StubServer(tool), "count", result)
    assert error_of(out)["details"] == {"structured_content": {"result": "oops"}}
    assert out.meta == {"fastmcp": {"keep": 1}, "trace": "t1"}

    result = ToolResult(structured_content={"result": "oops"}, meta={"fastmcp": {"wrap_result": True}})
    out = await run(StubServer(tool), "count", result)
    error_of(out)
    assert out.meta is None


async def test_missing_structured_content_is_a_failure():
    result = ToolResult(content="just text")
    out = await run(StubServer(typed_tool("get_person", Person)), "get_person", result)
    error = error_of(out)
    assert "no structured content" in error["message"]
    assert error["details"] == {"structured_content": None}


async def test_a_defs_and_ref_schema_is_followed():
    server = StubServer(typed_tool("tree", Node))
    assert "$defs" in server.tools["tree"].output_schema
    good = ToolResult(structured_content={"label": "root", "children": [{"label": "leaf"}]})
    assert await run(server, "tree", good) is good

    bad = ToolResult(structured_content={"label": "root", "children": [{"label": 7}]})
    error = error_of(await run(server, "tree", bad))
    assert "$.children[0].label" in error["message"]


async def test_an_invalid_schema_is_an_error_result_not_an_exception():
    tool = schema_tool("broken", {"type": "object", "properties": {"x": {"type": 5}}})
    error = error_of(await run(StubServer(tool), "broken", ToolResult(structured_content={"x": 1})))
    assert "invalid outputSchema" in error["message"]


# Schemas FastMCP accepts and lists but jsonschema can't check: each must
# still give an error result, never an internal error.
UNCHECKABLE_SCHEMAS = {
    # json.dumps can't encode a Python date (Pydantic serializes it on listing).
    "date_default": {
        "type": "object",
        "properties": {"d": {"type": "string", "default": datetime.date(2026, 1, 1)}},
    },
    # validator_for expects a string; FastMCP's own tools/list breaks on this one.
    "numeric_dialect": {"$schema": 5, "type": "object"},
    # Resolving this reference never ends.
    "self_ref": {"type": "object", "properties": {"a": {"$ref": "#/properties/a"}}},
}


@pytest.mark.parametrize("name", sorted(UNCHECKABLE_SCHEMAS))
async def test_a_schema_that_cannot_be_checked_is_an_error_result(name):
    payload = {"a": 1, "d": "x"}
    tool = schema_tool(name, UNCHECKABLE_SCHEMAS[name])
    error = error_of(await run(StubServer(tool), name, ToolResult(structured_content=payload)))
    assert error["message"].startswith(f"Tool {name!r} has an outputSchema that can't be checked")
    assert error["details"] == {"structured_content": payload}


async def test_a_remote_ref_is_never_fetched(monkeypatch):
    # Record attempts rather than relying on a raised error: referencing turns
    # a failed retrieval into Unresolvable, which looks like success here.
    attempts = []

    def no_network(*args, **kwargs):
        attempts.append(args)
        raise OSError("network disabled in this test")

    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    monkeypatch.setattr(socket, "create_connection", no_network)
    monkeypatch.setattr(socket.socket, "connect", no_network)
    tool = schema_tool(
        "remote",
        {"type": "object", "properties": {"x": {"$ref": "https://example.com/x.json"}}},
    )
    error = error_of(await run(StubServer(tool), "remote", ToolResult(structured_content={"x": 1})))
    assert "can't resolve" in error["message"]
    assert attempts == []


async def test_a_large_payload_is_validated_in_a_worker_thread(monkeypatch):
    middleware = OutputValidationMiddleware()
    threads = []
    check = middleware.check

    def recording_check(*args):
        threads.append(threading.get_ident())
        return check(*args)

    monkeypatch.setattr(middleware, "check", recording_check)
    server = StubServer(typed_tool("list_people", Page))
    items = [{"name": f"p{i}"} for i in range(10_000)]

    good = ToolResult(structured_content={"items": items})
    assert await run(server, "list_people", good, middleware=middleware) is good
    assert threads and threads[0] != threading.get_ident()

    items[-1] = {"name": 9999}
    bad = ToolResult(structured_content={"items": items})
    error = error_of(await run(server, "list_people", bad, middleware=middleware))
    assert "$.items[9999].name" in error["message"]


async def test_a_huge_value_at_the_failing_path_keeps_the_message_short():
    huge = "x" * 10_000
    out = await run(
        StubServer(typed_tool("count_things", Counter)),
        "count_things",
        ToolResult(structured_content={"count": huge}),
    )
    error = error_of(out)
    assert error["message"].startswith("Tool 'count_things' ")
    assert "$.count" in error["message"]
    assert error["details"] == {"structured_content": {"count": huge}}


async def test_validators_are_cached_by_schema_not_by_tool_object():
    middleware = OutputValidationMiddleware()
    for _ in range(3):
        # A fresh Tool each time, as get_tool() may build one per call.
        server = StubServer(typed_tool("get_person", Person))
        result = ToolResult(structured_content={"name": "ann"})
        assert await run(server, "get_person", result, middleware=middleware) is result
    info = middleware._compile.cache_info()
    assert (info.misses, info.hits) == (1, 2)


# --------------------------------------------------------------------- what passes through


async def test_a_legacy_tool_passes_unchanged():
    result = ToolResult(structured_content={"anything": "goes"})
    tool = schema_tool("legacy", None)
    assert tool.output_schema is None
    assert await run(StubServer(tool), "legacy", result) is result


async def test_an_error_result_passes_unchanged_even_if_it_breaks_the_schema():
    result = ToolResult(structured_content={"error": {"code": "quota"}}, is_error=True)
    assert await run(StubServer(typed_tool("get_person", Person)), "get_person", result) is result


async def test_an_input_request_passes_unchanged():
    result = InputRequiredToolResult(input_required=mt.InputRequiredResult(request_state="s1"))
    assert await run(StubServer(typed_tool("get_person", Person)), "get_person", result) is result


async def test_a_task_acknowledgement_passes_unchanged():
    result = mt.CreateTaskResult(
        task=mt.Task(
            task_id="t1",
            status="working",
            created_at="2026-12-10T00:00:00Z",
            last_updated_at="2026-12-10T00:00:00Z",
            ttl=None,
        )
    )
    assert await run(StubServer(typed_tool("get_person", Person)), "get_person", result) is result


async def test_a_name_the_server_cannot_resolve_passes_unchanged():
    result = ToolResult(structured_content={"nickname": 5})
    assert await run(StubServer(), "hashed_or_unknown", result) is result


@pytest.mark.parametrize("name", [SEARCH_TOOL_NAME, CALL_TOOL_NAME])
async def test_reserved_tools_are_skipped_before_any_lookup(name):
    server = StubServer(typed_tool(name, Person))
    result = ToolResult(structured_content={"nickname": 5})
    assert await run(server, name, result) is result
    assert server.lookups == []


async def test_the_lookup_asks_for_the_requested_version():
    server = StubServer(typed_tool("get_person", Person))
    await run(
        server,
        "get_person",
        ToolResult(structured_content={"name": "ann"}),
        meta={"fastmcp": {"version": "2.0"}},
    )
    ((name, version),) = server.lookups
    assert name == "get_person" and version.eq == "2.0"
