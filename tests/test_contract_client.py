"""R9: examples/contract_client.py drives the translation example.

The recipe runs against the real example server over the three transports
and in both discovery modes, purely programmatically: it finds the typed
tool, calls it and validates the result from the advertised outputSchema,
without reading any text content.
"""

import os
import sys
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

import jsonschema
import pytest
from examples import contract_client
from examples.contract_client import (
    CALL_TOOL_NAME,
    SEARCH_TOOL_NAME,
    STDIO_SERVER_ARGS,
    TOOL_ARGUMENTS,
    TOOL_NAME,
    ContractError,
    fetch_contract,
    run_contract,
)
from examples.translation.config import AppConfig
from examples.translation.server import TranslationMCPServer, create_translation_service
from fastmcp import Client
from fastmcp.client.transports import StdioTransport

from mcp_service_kit.errors import (
    INTERNAL_ERROR,
    INVALID_ARGUMENTS,
    TOOL_ERROR,
    UNKNOWN_TOOL,
)

from .contract_service import MALFORMED_TOOL, ValidationServer
from .test_contract import (
    CLIENT_TIMEOUTS,
    asgi_transport,
    is_kit_variable,
    proxied,
)
from .test_contract import (
    connect as connect_contract,
)
from .test_contract import (
    make_server as make_contract_server,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TRANSPORTS = ["memory", "http", "stdio"]
MODES = ["eager", "dynamic"]
TEST_REDIS_DB = "1"  # the example caches in Redis; keep test entries out of db 0


def is_example_variable(name: str) -> bool:
    """Environment the example reads: the kit's MCP_* plus its own prefix."""
    return is_kit_variable(name) or name.startswith("TRANSLATION_")
# The translation service's mock answer for TOOL_ARGUMENTS.
EXPECTED_RESULT = {
    "original_text": "Hello world",
    "translated_text": "[ES] Hello world",
    "source_language": "auto",
    "target_language": "es",
    "detected_language": "en",
    "confidence": 0.95,
    "service": "demo",
}
# TranslateResponse's fields, as the advertised outputSchema must carry them.
EXPECTED_FIELDS = set(EXPECTED_RESULT)


def make_server(
    tool_discovery: str, *, http: bool = False, tool_search_max_results: int | None = None
) -> TranslationMCPServer:
    """The example's own config, from these arguments alone.

    The kit's MCP_* variables are hidden while the config reads the
    environment, as in tests/test_contract.py's make_server.
    """
    with pytest.MonkeyPatch.context() as patch:
        for name in [name for name in os.environ if is_example_variable(name)]:
            patch.delenv(name)
        config = AppConfig()
    config.server.tool_discovery = tool_discovery
    config.redis_cache.db = int(TEST_REDIS_DB)
    if http:
        config.server.transport = "http"
        config.server.auth_enabled = False
    if tool_search_max_results is not None:
        config.server.tool_search_max_results = tool_search_max_results
    return TranslationMCPServer(config.server, create_translation_service(config))


@asynccontextmanager
async def connect(transport: str, tool_discovery: str):
    """A connected Client for the translation example, one transport and mode."""
    async with AsyncExitStack() as stack:
        if transport == "memory":
            target = make_server(tool_discovery).create_mcp_app()
        elif transport == "http":
            server = make_server(tool_discovery, http=True)
            app = server.create_asgi_app()
            await stack.enter_async_context(app.router.lifespan_context(app))
            target = asgi_transport(server, app)
        else:
            env = {k: v for k, v in os.environ.items() if not is_example_variable(k)}
            env["MCP_TOOL_DISCOVERY"] = tool_discovery
            env["MCP_REDIS_DB"] = TEST_REDIS_DB
            target = StdioTransport(
                sys.executable,
                STDIO_SERVER_ARGS,
                env=env,
                cwd=str(REPO_ROOT),
                keep_alive=False,
            )
        client = await stack.enter_async_context(Client(target, **CLIENT_TIMEOUTS))
        yield client


def record_calls(client: Client, monkeypatch) -> list[str]:
    """Names of every `call_tool_mcp` request, in order."""
    recorded: list[str] = []
    original = client.call_tool_mcp

    async def spy(name, arguments, **kwargs):
        recorded.append(name)
        return await original(name, arguments, **kwargs)

    monkeypatch.setattr(client, "call_tool_mcp", spy)
    return recorded


@pytest.mark.parametrize("tool_discovery", MODES)
@pytest.mark.parametrize("transport", TRANSPORTS)
async def test_client_recipe_validates_the_typed_tool(transport, tool_discovery, monkeypatch):
    async with connect(transport, tool_discovery) as client:
        # The example tool is typed (task 1.1): its contract names every
        # TranslateResponse field, whichever interface the mode offers.
        schema, dynamic = await fetch_contract(client, TOOL_NAME)
        assert dynamic is (tool_discovery == "dynamic")
        assert schema is not None, f"{TOOL_NAME} advertises no outputSchema"
        assert set(schema["properties"]) == EXPECTED_FIELDS
        assert schema["properties"]["confidence"]["maximum"] == 1

        calls = record_calls(client, monkeypatch)
        content = await run_contract(client, TOOL_NAME, TOOL_ARGUMENTS)

    assert content == EXPECTED_RESULT
    # The recipe used its mode's interface: exact-name search then the proxy
    # in dynamic mode, the direct call in eager mode — nothing else.
    if tool_discovery == "dynamic":
        assert calls == [SEARCH_TOOL_NAME, CALL_TOOL_NAME]
    else:
        assert calls == [TOOL_NAME]


async def test_recipe_finds_the_tool_with_one_result_per_search():
    # CONTRACT.md: the exact-name rule makes the tool first even when one
    # result slot is all the search has.
    server = make_server("dynamic", tool_search_max_results=1)
    async with Client(server.create_mcp_app(), **CLIENT_TIMEOUTS) as client:
        content = await run_contract(client, TOOL_NAME, TOOL_ARGUMENTS)
    assert content == EXPECTED_RESULT


@pytest.mark.filterwarnings("ignore:Pydantic serializer warnings:UserWarning")
@pytest.mark.parametrize("tool_discovery", MODES)
async def test_client_recipe_reports_the_validation_code(tool_discovery):
    # A tool whose output breaks its schema must reach the recipe as a
    # ContractError carrying output_validation_failed (D4: branch on the
    # code) and the original payload for reconciling (R6).
    server = make_contract_server(tool_discovery, ValidationServer)
    async with Client(server.create_mcp_app(), **CLIENT_TIMEOUTS) as client:
        with pytest.raises(ContractError) as raised:
            await run_contract(client, MALFORMED_TOOL, {})
    assert raised.value.code == "output_validation_failed"
    assert raised.value.details == {"structured_content": {"nickname": 5}}


@pytest.mark.parametrize("tool_discovery", MODES)
async def test_recipe_validates_the_result_the_client_reads(tool_discovery, monkeypatch):
    # A success the server let through — an older server, or a response-cache
    # entry written before 0.4 (CONTRACT.md limits): isError false, but the
    # payload breaks the advertised schema. The recipe must still validate
    # structuredContent itself, not trust the success flag.
    server = make_contract_server(tool_discovery, ValidationServer)
    async with Client(server.create_mcp_app(), **CLIENT_TIMEOUTS) as client:
        original = client.call_tool_mcp

        async def tampered(name, arguments, **kwargs):
            result = await original(name, arguments, **kwargs)
            if name in (CALL_TOOL_NAME, "get_person"):
                result.is_error = False
                result.structured_content = {"name": 5}  # Person.name must be a string
            return result

        monkeypatch.setattr(client, "call_tool_mcp", tampered)
        with pytest.raises(jsonschema.ValidationError):
            await run_contract(client, "get_person", {"name": "ann"})


@pytest.mark.parametrize("tool_discovery", MODES)
async def test_recipe_returns_structured_content_not_parsed_text(tool_discovery):
    # A legacy tool answers with the text "x=1" and no structured content;
    # the recipe returns the wire's structuredContent, not anything parsed
    # from the text block (R9: no prose).
    server = make_contract_server(tool_discovery, ValidationServer)
    async with Client(server.create_mcp_app(), **CLIENT_TIMEOUTS) as client:
        if tool_discovery == "dynamic":
            wire = await proxied(client, "legacy_text", {"x": 1})
        else:
            wire = await client.call_tool_mcp("legacy_text", {"x": 1})
        assert wire.is_error is False
        assert wire.content[0].text == "x=1"
        assert wire.structured_content is None
        content = await run_contract(client, "legacy_text", {"x": 1})
    assert content is None


@pytest.mark.parametrize(
    "search_content",
    [
        {"unexpected": True},  # no result list at all
        {"result": [{}]},  # an entry without a name
        {"result": [{"x": 1}]},  # an entry that names nothing
        {"result": ["x"]},  # an entry that isn't an object
    ],
)
async def test_search_answers_outside_the_contract_are_contract_errors(monkeypatch, search_content):
    server = make_contract_server("dynamic", ValidationServer)
    async with Client(server.create_mcp_app(), **CLIENT_TIMEOUTS) as client:
        original = client.call_tool_mcp

        async def broken_search(name, arguments, **kwargs):
            result = await original(name, arguments, **kwargs)
            if name == SEARCH_TOOL_NAME:
                result.structured_content = search_content
            return result

        monkeypatch.setattr(client, "call_tool_mcp", broken_search)
        with pytest.raises(ContractError):
            await run_contract(client, "get_person", {"name": "ann"})


class _RefusingClient:
    """Stands in for Client so _amain can be run without a transport."""

    def __init__(self, transport):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


@pytest.mark.parametrize(
    "failure, line",
    [
        (LookupError("search found no tool named 'x'"), "no such tool"),
        (ContractError("tool failed", code="boom"), "tool call failed"),
    ],
)
async def test_cli_exits_with_a_line_not_a_traceback(monkeypatch, capsys, failure, line):
    async def failing(client, name, arguments=None):
        raise failure

    monkeypatch.setattr(contract_client, "Client", _RefusingClient)
    monkeypatch.setattr(contract_client, "run_contract", failing)
    assert await contract_client._amain("http://test/mcp") == 1
    assert capsys.readouterr().out.startswith(line)


@pytest.mark.parametrize("tool_discovery", MODES)
@pytest.mark.parametrize("transport", TRANSPORTS)
async def test_recipe_reports_invalid_arguments_code(transport, tool_discovery):
    async with connect(transport, tool_discovery) as client:
        with pytest.raises(ContractError) as raised:
            await run_contract(client, TOOL_NAME, {"text": "Hello world"})
    assert raised.value.code == INVALID_ARGUMENTS
    assert raised.value.details["errors"][0]["field"] == "target_language"


@pytest.mark.parametrize("tool_discovery", MODES)
@pytest.mark.parametrize("transport", TRANSPORTS)
async def test_recipe_reports_framework_error_codes(transport, tool_discovery):
    async with connect_contract(
        transport, tool_discovery, server_class=ValidationServer
    ) as client:
        for tool, code in [("crash", INTERNAL_ERROR), ("tool_error", TOOL_ERROR)]:
            with pytest.raises(ContractError) as raised:
                await run_contract(client, tool, {})
            assert raised.value.code == code, tool


@pytest.mark.parametrize("tool_discovery", MODES)
@pytest.mark.parametrize("transport", TRANSPORTS)
async def test_recipe_reports_unknown_tool_code(transport, tool_discovery, monkeypatch):
    async with connect_contract(
        transport, tool_discovery, server_class=ValidationServer
    ) as client:
        original = client.call_tool_mcp

        async def redirected(name, arguments, **kwargs):
            if name == CALL_TOOL_NAME:
                arguments = {
                    "name": "gone",
                    "arguments": arguments.get("arguments", {})
                    if isinstance(arguments, dict)
                    else {},
                }
            elif name == "get_person":
                name = "gone"
            return await original(name, arguments, **kwargs)

        monkeypatch.setattr(client, "call_tool_mcp", redirected)
        with pytest.raises(ContractError) as raised:
            await run_contract(client, "get_person", {"name": "ann"})
    assert raised.value.code == UNKNOWN_TOOL
    assert raised.value.details is None
