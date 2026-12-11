"""
Progressive tool discovery for kit-built servers

When ``tool_discovery`` is ``"dynamic"`` (the default), the server hides its
full tool catalog behind FastMCP's native search transform: clients see only
``search_tools`` and ``call_tool`` (plus ``get_instructions`` when the service
provides detailed instructions) and discover tools on demand.

This module holds the pieces the server factory wires together in
``create_mcp_app()``: the transform, the bootstrap instructions text, the
pure collision helpers and the startup collision check that runs in a
FastMCP lifespan.

Import-light by design: this module must not import ``mcp_service_kit.cache``,
so the package keeps importing without the optional ``[redis]`` extra.
"""

from collections.abc import AsyncIterator, Iterable, Sequence

from fastmcp import FastMCP
from fastmcp.server.context import Context
from fastmcp.server.lifespan import Lifespan
from fastmcp.server.transforms.search import BM25SearchTransform
from fastmcp.tools import Tool
from mcp.types import ToolAnnotations

SEARCH_TOOL_NAME = "search_tools"
CALL_TOOL_NAME = "call_tool"
INSTRUCTIONS_TOOL_NAME = "get_instructions"

RESERVED_TOOL_NAMES = frozenset({SEARCH_TOOL_NAME, CALL_TOOL_NAME})

# Marker the kit puts in its own get_instructions tool's meta so the startup
# collision check can tell it apart from a service tool that shadowed it.
KIT_INSTRUCTIONS_MARKER = {"mcp-service-kit": "instructions"}


class ExactNameSearchTransform(BM25SearchTransform):
    """
    BM25 tool search that returns an exactly named tool first

    BM25 ranks by relevance and drops every token shorter than two characters,
    so a client that knows a tool's name could still miss it: a tool named
    ``q`` is never found, and a related tool whose description repeats the
    query's words can outrank the named one. When the query, trimmed of
    surrounding whitespace, equals a searchable tool's name (case-sensitive),
    that tool comes first and the BM25 results follow without it, still capped
    at ``max_results``. Any other query gets the BM25 results unchanged.

    ``_search`` receives only the tools the caller may see, so this can't make
    a hidden tool findable.
    """

    async def _search(self, tools: Sequence[Tool], query: str) -> Sequence[Tool]:
        ranked = await super()._search(tools, query)
        # Like BM25's own lookup, the last tool with a name is the current one.
        exact = {tool.name: tool for tool in tools}.get(query.strip())
        if exact is None:
            return ranked
        rest = [tool for tool in ranked if tool.name != exact.name]
        return [exact, *rest][: self._max_results]


def build_search_transform(
    max_results: int,
    always_visible: list[str],
) -> BM25SearchTransform:
    """Create the exact-name-first search transform with the default JSON result serializer."""
    return ExactNameSearchTransform(
        max_results=max_results, always_visible=list(always_visible)
    )


def find_reserved_collisions(
    tool_names: Iterable[str],
    reserved: Iterable[str],
) -> list[str]:
    """Return the sorted tool names that collide with the reserved ones."""
    reserved_set = set(reserved)
    return sorted({name for name in tool_names if name in reserved_set})


def collision_message(collisions: Iterable[str]) -> str:
    """Actionable startup error for tools that collide with the discovery interface."""
    listed = ", ".join(sorted(collisions))
    return (
        f"Progressive tool discovery reserves the tool name(s) {listed}, and a "
        f"service tool shadows one of them. Rename the tool(s), or set "
        f"tool_discovery='eager' (MCP_TOOL_DISCOVERY=eager, or --tool-discovery "
        f"eager) to advertise the full catalog without the discovery interface."
    )


def bootstrap_instructions(description: str, has_detailed: bool) -> str:
    """
    Build concise initialize-time guidance from the service description

    Only advertises operations that exist: ``search_tools`` and ``call_tool``
    always, ``get_instructions`` only when the service has detailed
    instructions. Never contains the detailed instructions themselves.

    Args:
        description: The service description
        has_detailed: Whether a get_instructions tool will be available

    Returns:
        Bootstrap instructions text for the FastMCP constructor
    """
    parts = [description.strip()] if description and description.strip() else []
    parts.append(
        "This server's tools are not listed in full. To use them:"
    )
    steps: list[str] = []
    if has_detailed:
        steps.append(
            "Call get_instructions before your first tool call to receive the "
            "detailed usage guidance for this service."
        )
    steps.append(
        f"Call {SEARCH_TOOL_NAME} with a description of the task to find the tools you need."
    )
    steps.append(
        f"Call {CALL_TOOL_NAME} with the tool's name and arguments to run a discovered tool."
    )
    parts.extend(f"{index}. {step}" for index, step in enumerate(steps, start=1))
    return "\n\n".join(parts)


def discovery_lifespan(
    transform: BM25SearchTransform,
    reserved: Iterable[str] = RESERVED_TOOL_NAMES,
    instructions_tool_registered: bool = False,
) -> Lifespan:
    """
    Build a FastMCP lifespan that fails startup on reserved-name collisions

    On startup the lifespan collects registered tools from two sources and
    raises ``ValueError`` naming any collision before any request is served:
    the real catalog with the search transform bypassed, and the server's
    providers listed directly. The provider listing applies neither per-tool
    auth, nor the enabled filter, nor model visibility, so an
    ``auth=``-restricted, app-only or tag-disabled tool on the server itself
    is caught even though the anonymous catalog check cannot see it. Known
    limit: a mounted server is listed through its own filtered ``list_tools``
    (``FastMCPProvider``), so a *hidden* reserved-name tool inside a mounted
    server is only caught if an anonymous caller could see it. The same two
    sources back the check that the kit's own ``get_instructions`` tool is
    still registered, since FastMCP lets a later registration silently
    overwrite it.

    Args:
        transform: The discovery transform to bypass while reading the catalog
        reserved: Reserved tool names to check against
        instructions_tool_registered: Whether the kit registered its own
            get_instructions tool (whose meta marker is then verified)

    Returns:
        A composable FastMCP lifespan to pass to the FastMCP constructor
    """
    reserved_set = frozenset(reserved)

    async def check(server: FastMCP) -> AsyncIterator[None]:
        async with Context(fastmcp=server) as ctx:
            tools = list(await transform.get_tool_catalog(ctx, run_middleware=False))
        for provider in server.providers:
            try:
                tools.extend(await provider.list_tools())
            except Exception:
                # Mirrors AggregateProvider's default strategy: a failing
                # provider is skipped, not fatal, and the catalog above is
                # the second source of tools.
                continue
        collisions = find_reserved_collisions(
            (tool.name for tool in tools), reserved_set
        )
        if collisions:
            raise ValueError(collision_message(collisions))
        if instructions_tool_registered:
            shadowed = any(
                tool.name == INSTRUCTIONS_TOOL_NAME
                and (tool.meta or {}).get("mcp-service-kit") != "instructions"
                for tool in tools
            )
            if shadowed:
                raise ValueError(collision_message([INSTRUCTIONS_TOOL_NAME]))
        yield

    return Lifespan(check)


def make_instructions_tool(detailed: str) -> Tool:
    """
    Build the kit's pinned get_instructions tool

    A plain FastMCP tool that returns the detailed instructions, tagged with
    the kit meta marker so the lifespan collision check recognizes it after
    service registration. Marked read-only and idempotent so clients that
    auto-approve safe tools do not prompt for the first call the bootstrap
    text tells the model to make.
    """
    def get_instructions() -> str:
        """Get the detailed instructions for using this service's tools."""
        return detailed

    return Tool.from_function(
        get_instructions,
        name=INSTRUCTIONS_TOOL_NAME,
        meta=dict(KIT_INSTRUCTIONS_MARKER),
        annotations=ToolAnnotations(read_only_hint=True, idempotent_hint=True),
    )
