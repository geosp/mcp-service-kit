"""Benchmark eager vs dynamic tool-discovery payloads (development aid, not CI).

Builds a large representative catalog and serializes what an MCP client
receives at initialization in each mode, then runs the full discovery +
execute workflow once in dynamic mode. Reports byte sizes; reports token
counts only when a tokenizer (tiktoken) happens to be installed — bytes and
tokens are not the same thing and are never equated here.

Run from the repository root:

    uv run scripts/benchmark_discovery.py
"""

import asyncio
import json

from fastmcp import Client, FastMCP
from fastmcp.tools import Tool

from mcp_service_kit import BaseMCPServer, BaseServerConfig, BaseService

N_TOOLS = 60

DETAILED_INSTRUCTIONS = (
    "This service exposes operations for searching, indexing and summarizing "
    "documents. Always search before summarizing. Prefer exact identifiers "
    "over free text. When a result is ambiguous, ask the user before saving. "
    "Results must be verified against the source before they are quoted. "
) * 4


def make_tool(index: int) -> Tool:
    def tool_fn(query: str, limit: int = 10, include_details: bool = False) -> str:
        return f"result {index}"

    tool_fn.__name__ = f"operation_{index:03d}"
    tool_fn.__doc__ = (
        f"Performs operation {index} over the document corpus. Accepts a search "
        f"query, an optional result limit and a flag for verbose output. Part of "
        f"the {['search', 'index', 'summary'][index % 3]} tool family."
    )
    return Tool.from_function(tool_fn)


class BigService(BaseService):
    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "benchmark"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        for index in range(N_TOOLS):
            mcp.add_tool(make_tool(index))


class BenchmarkServer(BaseMCPServer):
    service_title = "Benchmark"
    service_description = "A large representative catalog."
    service_version = "0.0.0"
    instructions = DETAILED_INSTRUCTIONS


def build_server(mode: str) -> BenchmarkServer:
    return BenchmarkServer(BaseServerConfig(tool_discovery=mode), BigService())


def wire_size(value) -> int:
    return len(json.dumps(value).encode("utf-8"))


def count_tokens_if_available(text: str) -> int | None:
    try:
        import tiktoken
    except ImportError:
        return None
    return len(tiktoken.get_encoding("cl100k_base").encode(text))


async def measure(mode: str) -> dict:
    mcp = build_server(mode).create_mcp_app()
    async with Client(mcp) as client:
        tools = [t.model_dump(mode="json", by_alias=True, exclude_none=True)
                 for t in await client.list_tools()]
        instructions = client.instructions or ""
        tools_bytes = wire_size(tools)
        instructions_bytes = len(instructions.encode("utf-8"))

        round_trips = 1  # the eager direct call
        search_bytes = 0
        if mode == "dynamic":
            search = await client.call_tool("search_tools", {"query": "operation 042"})
            search_bytes = wire_size(search.data)
            await client.call_tool(
                "call_tool",
                {"name": "operation_042", "arguments": {"query": "demo"}},
            )
            round_trips = 3  # initialize + search + proxied call
        else:
            await client.call_tool("operation_042", {"query": "demo"})

        payload_text = json.dumps(tools) + instructions
        return {
            "mode": mode,
            "advertised tools": len(tools),
            "tool list bytes": tools_bytes,
            "instructions bytes": instructions_bytes,
            "initial payload bytes": tools_bytes + instructions_bytes,
            "search result bytes": search_bytes,
            "round trips to first result": round_trips,
            "tokens (tiktoken)": count_tokens_if_available(payload_text),
        }


async def main() -> None:
    eager = await measure("eager")
    dynamic = await measure("dynamic")
    tokenizer = "tiktoken found" if eager["tokens (tiktoken)"] is not None else \
        "no tokenizer installed (skipping token counts; byte size is not a token count)"

    print(f"Catalog: {N_TOOLS} service tools, detailed instructions "
          f"({len(DETAILED_INSTRUCTIONS)} chars)\n")
    print(f"{'metric':<28}{'eager':>14}{'dynamic':>14}")
    for key in eager:
        if key == "mode":
            continue
        print(f"{key:<28}{str(eager[key]):>14}{str(dynamic[key]):>14}")
    print(f"\nTokenizer: {tokenizer}")
    if eager["initial payload bytes"]:
        saved = eager["initial payload bytes"] - dynamic["initial payload bytes"]
        print(f"Dynamic saves {saved} bytes of initial payload "
              f"(it pays an extra search round trip instead).")


if __name__ == "__main__":
    asyncio.run(main())
