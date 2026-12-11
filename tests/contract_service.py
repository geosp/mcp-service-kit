"""Kit service and server for the tool-contract tests in test_contract.py.

One tool per behavior the contract audit covers (see
docs/plans/2026-12-10-discoverable-tool-contracts/notes.md#audit-method).
This module must stay importable by path from discovery_stdio_server.py, so
it imports only installed packages: no conftest, no relative imports.
"""

from typing import Any

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.auth import AuthProvider
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.tools import Tool, ToolResult
from mcp.types import EmbeddedResource, TextContent, TextResourceContents
from pydantic import BaseModel

from mcp_service_kit import BaseMCPServer, BaseService

SERVICE_NAME = "contract"
SERVICE_VERSION = "1.4.0"

# Every model-visible tool an anonymous client may see, by contract role.
TYPED_TOOLS = ["get_person", "list_people", "tree", "get_pair", "count_things", "maybe_person"]
LEGACY_TOOLS = ["legacy_text", "legacy_untyped", "with_resource"]
FAILING_TOOLS = ["tool_error", "crash"]
STRUCTURED_ERROR_TOOL = "structured_error"
MOUNTED_TYPED_TOOL = "sub_mounted_page"

# Tools an anonymous client must not reach through search or call_tool.
RESTRICTED_TOOL = "admin_only"
MOUNTED_RESTRICTED_TOOL = "sub_mounted_admin"
DISABLED_TOOL = "retired_tool"
APP_ONLY_TOOL = "app_only_tool"

ADMIN_SCOPE = "admin"


class Address(BaseModel):
    street: str
    city: str | None = None


class Person(BaseModel):
    name: str
    nickname: str | None = None
    addresses: list[Address] = []
    tags: dict[str, int] = {}


class Page(BaseModel):
    items: list[Person]
    next_cursor: str | None = None


class Node(BaseModel):
    label: str
    children: list["Node"] = []


class Leaf(BaseModel):
    value: int


class Pair(BaseModel):
    """Uses one sub-model twice; FastMCP inlines both (notes.md#a1)."""

    left: Leaf
    right: Leaf


def needs_admin(ctx) -> bool:
    return bool(ctx.token and ADMIN_SCOPE in ctx.token.scopes)


def build_mounted_server() -> FastMCP:
    sub = FastMCP("mounted")

    @sub.tool()
    def mounted_page(query: str) -> Page:
        """Return one page of people matching a query, from a mounted server"""
        return Page(items=[Person(name=query)])

    @sub.tool(auth=needs_admin)
    def mounted_admin(target: str) -> str:
        """Purge a mounted cache entry, for administrators only"""
        return f"purged {target}"

    return sub


class ContractService(BaseService):
    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return SERVICE_NAME

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool()
        def get_person(name: str, with_addresses: bool = False) -> Person:
            """Look up a person by name, optionally with addresses"""
            addresses = [Address(street="1 Main")] if with_addresses else []
            return Person(name=name, addresses=addresses)

        @mcp.tool()
        def list_people(cursor: str | None = None) -> Page:
            """List people one page at a time"""
            return Page(items=[])

        @mcp.tool()
        def tree(depth: int = 1) -> Node:
            """Build a recursive tree of labelled nodes"""
            return Node(label="root", children=[Node(label="leaf")])

        @mcp.tool()
        def get_pair() -> Pair:
            """Return a pair of leaves"""
            return Pair(left=Leaf(value=1), right=Leaf(value=2))

        @mcp.tool()
        def count_things() -> int:
            """Count the stored things"""
            return 3

        @mcp.tool()
        def maybe_person(name: str) -> Person | None:
            """Find a person who may not exist"""
            return None

        @mcp.tool(output_schema=None)
        def legacy_text(x: int) -> str:
            """Echo a number as plain text, with no output schema"""
            return f"x={x}"

        @mcp.tool()
        def legacy_untyped(x: int):
            """Echo a number in a dict, with no return annotation"""
            return {"x": x}

        @mcp.tool()
        def with_resource() -> list:
            """Return a text block plus an embedded file resource"""
            return [
                TextContent(type="text", text="see the attached resource"),
                EmbeddedResource(
                    type="resource",
                    resource=TextResourceContents(
                        uri="file:///contract/hello.txt",
                        text="hello",
                        mime_type="text/plain",
                    ),
                ),
            ]

        @mcp.tool()
        def tool_error() -> str:
            """Fail with a domain error raised as ToolError"""
            raise ToolError("domain failure: quota exceeded")

        @mcp.tool()
        def crash() -> str:
            """Fail with an unexpected exception"""
            raise RuntimeError("unexpected internal failure")

        @mcp.tool()
        def structured_error() -> ToolResult:
            """Fail with a structured error result"""
            return ToolResult(
                content="quota exceeded",
                structured_content={
                    "error": {"code": "quota_exceeded", "message": "quota exceeded"}
                },
                is_error=True,
            )

        @mcp.tool(auth=needs_admin)
        def admin_only(target: str) -> str:
            """Reboot a server, for administrators only"""
            return f"rebooted {target}"

        @mcp.tool(tags={"retired"})
        def retired_tool(x: int) -> int:
            """A retired tool that is disabled at startup"""
            return x

        def app_only(x: int) -> dict[str, Any]:
            return {"x": x}

        mcp.add_tool(
            Tool.from_function(
                app_only,
                name=APP_ONLY_TOOL,
                description="Render a widget for the host app only",
                meta={"ui": {"visibility": ["app"]}},
            )
        )

        mcp.disable(tags={"retired"})
        mcp.mount(build_mounted_server(), namespace="sub")


class ContractServer(BaseMCPServer):
    service_title = "Contract"
    service_description = "Tool-contract test service"
    service_version = SERVICE_VERSION

    # Token string -> StaticTokenVerifier metadata. None means no auth provider.
    tokens: dict[str, dict[str, Any]] | None = None

    def create_auth_provider(self) -> AuthProvider | None:
        if self.tokens is None:
            return None
        return StaticTokenVerifier(tokens=self.tokens)
