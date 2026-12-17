"""
Programmatic client recipe: discover, call and validate a typed tool

This is the client half of docs/CONTRACT.md. It reads only the JSON fields
of the contract — name, inputSchema, outputSchema, structuredContent and
isError — and never a text block, so it works without an LLM reading prose.

Run it against the translation example:

    # stdio: starts `python -m examples.translation.server --mode stdio`
    python examples/contract_client.py

    # Streamable HTTP, from a server started with:
    #   python -m examples.translation.server --mode http --port 3000 --no-auth
    python examples/contract_client.py --url http://localhost:3000/mcp

To embed the recipe, pass your own connected Client to run_contract().
"""

import argparse
import asyncio
import sys
from pathlib import Path
from typing import Any

import jsonschema
from fastmcp import Client
from fastmcp.client.transports import StdioTransport, StreamableHttpTransport

# The sample typed tool (examples/translation).
TOOL_NAME = "translate_text"
TOOL_ARGUMENTS: dict[str, Any] = {"text": "Hello world", "target_language": "es"}

SEARCH_TOOL_NAME = "search_tools"
CALL_TOOL_NAME = "call_tool"

# The stdio launch of the example server, shared with tests/test_contract_client.py.
STDIO_SERVER_ARGS = ["-m", "examples.translation.server", "--mode", "stdio"]

REPO_ROOT = Path(__file__).resolve().parents[1]


class ContractError(RuntimeError):
    """A tool call came back as an error result.

    `code` holds `structuredContent.error.code` when the server sent one:
    `invalid_arguments`, `unknown_tool`, `internal_error`, `tool_error`,
    `authorization_error` from a kit 0.4.1+ server, `output_validation_failed`
    from a typed tool's output check, or a provider's own code. It is None only
    for a foreign or older server that sent no structured error envelope.
    `details` holds `structuredContent.error.details` when present: for
    `output_validation_failed` it carries the original payload, which the
    client reconciles instead of retrying (the tool already ran); for
    `invalid_arguments` it lists sanitized declared field names and messages
    (unexpected top-level argument keys are omitted). `unknown_tool` uses a
    fixed tool-independent message and authorization messages do not name the
    tool, so direct and proxied results match. Branch on the code, never on the
    text: framework error text is bounded/safe and not part of the contract.
    """

    def __init__(
        self, message: str, code: str | None = None, details: dict[str, Any] | None = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.details = details


async def fetch_contract(client: Client, name: str) -> tuple[dict[str, Any] | None, bool]:
    """The tool's advertised `outputSchema`, and whether the server is dynamic.

    Eager mode reads the entry from `tools/list`; dynamic mode from
    `search_tools`, found by exact name (the kit returns an exactly named
    tool first). Mode detection keys on the reserved `search_tools` name,
    which the kit's startup check keeps free in dynamic mode; an eager-mode
    service that registers its own tool under that reserved name is misread
    as dynamic — rename it, or take the eager path by hand.
    """
    listed = {tool.name: tool for tool in await client.list_tools()}
    if SEARCH_TOOL_NAME not in listed:  # eager: the full catalog is advertised
        tool = listed.get(name)
        if tool is None:
            raise LookupError(f"tools/list has no tool named {name!r}")
        return tool.output_schema, False

    search = await client.call_tool_mcp(SEARCH_TOOL_NAME, {"query": name})
    if search.is_error:
        _raise_call_error(f"search_tools failed for {name!r}", search)
    entries = (search.structured_content or {}).get("result")
    if not isinstance(entries, list):
        raise ContractError(f"search_tools for {name!r} returned no result list")
    for found in entries:
        if not isinstance(found, dict) or "name" not in found:
            raise ContractError(f"search_tools for {name!r} returned a malformed entry")
    entry = next((found for found in entries if found["name"] == name), None)
    if entry is None:
        raise LookupError(f"search found no tool named {name!r}")
    return entry.get("outputSchema"), True


async def run_contract(
    client: Client,
    name: str = TOOL_NAME,
    arguments: dict[str, Any] | None = None,
) -> Any:
    """Find a tool by exact name, call it, and validate its structured content.

    Reads the tool's contract from wherever the server advertises it and
    calls it through the matching path: proxied through `call_tool` in
    dynamic mode, direct in eager mode. The advertised `outputSchema` is
    checked with `jsonschema`, and a failure is raised as `ContractError` or
    `jsonschema.ValidationError` — the client branches on `isError` and the
    error code, never on text. Framework errors from a kit 0.4.1+ server are
    returned with stable codes; `unknown_tool` and authorization messages are
    tool-independent, while `invalid_arguments` lists only declared field names.

    Returns the validated `structuredContent`.

    Raises:
        LookupError: The server does not offer a tool under that name.
        ContractError: The call returned an error result, or the search
            interface answered in an unexpected shape; branch on `.code`.
        jsonschema.ValidationError: The result breaks the advertised schema.
    """
    arguments = arguments if arguments is not None else {}
    schema, dynamic = await fetch_contract(client, name)
    if dynamic:
        call_name, call_arguments = CALL_TOOL_NAME, {"name": name, "arguments": arguments}
    else:
        call_name, call_arguments = name, arguments

    result = await client.call_tool_mcp(call_name, call_arguments)
    if result.is_error:
        _raise_call_error(f"tool {name!r} failed", result)

    if schema is not None:
        jsonschema.validate(result.structured_content, schema)
    return result.structured_content


def _raise_call_error(prefix: str, result: Any) -> None:
    """Raise the error result as a ContractError carrying its error code and details."""
    # Only isError and structuredContent.error are the contract; the text
    # block is not part of the contract and must not be parsed.
    error = (result.structured_content or {}).get("error")
    code = error.get("code") if isinstance(error, dict) else None
    details = error.get("details") if isinstance(error, dict) else None
    raise ContractError(f"{prefix}: code={code}", code, details)


def _transport(url: str | None):
    """The transport for a URL, or a stdio subprocess of the example server."""
    if url is not None:
        return StreamableHttpTransport(url)
    return StdioTransport(
        sys.executable,
        STDIO_SERVER_ARGS,
        cwd=str(REPO_ROOT),
        keep_alive=False,
    )


async def _amain(url: str | None) -> int:
    async with Client(_transport(url)) as client:
        try:
            content = await run_contract(client, TOOL_NAME, TOOL_ARGUMENTS)
        except ContractError as e:
            print(f"tool call failed: {e} (code={e.code})")
            return 1
        except LookupError as e:
            print(f"no such tool: {e}")
            return 1
        except jsonschema.ValidationError as e:
            print(f"the result breaks the advertised schema: {e.message}")
            return 1
    print(f"validated {TOOL_NAME}: {content['translated_text']!r}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Discover, call and validate translate_text without an LLM."
    )
    parser.add_argument(
        "--url",
        default=None,
        help="Streamable HTTP endpoint, e.g. http://localhost:3000/mcp "
        "(default: a stdio subprocess of the example server)",
    )
    args = parser.parse_args()
    sys.exit(asyncio.run(_amain(args.url)))


if __name__ == "__main__":
    main()
