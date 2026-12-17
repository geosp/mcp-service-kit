"""Kit service and server for the tool-contract tests in test_contract.py.

One tool per behavior the contract audit covers (see
docs/plans/2026-12-10-discoverable-tool-contracts/notes.md#audit-method).
This module must stay importable by path from discovery_stdio_server.py, so
it imports only installed packages: no conftest, no relative imports.
"""

import datetime
from typing import Annotated, Any

import httpx2
from fastmcp import Context, FastMCP
from fastmcp.exceptions import InsufficientScopeError, ToolError
from fastmcp.server.auth import AuthProvider, require_scopes
from fastmcp.server.auth.providers.jwt import StaticTokenVerifier
from fastmcp.server.middleware import Middleware
from fastmcp.server.middleware.authorization import AuthMiddleware
from fastmcp.server.middleware.error_handling import ErrorHandlingMiddleware
from fastmcp.server.middleware.rate_limiting import RateLimitingMiddleware
from fastmcp.server.middleware.response_limiting import ResponseLimitingMiddleware
from fastmcp.tools import Tool, ToolResult
from mcp.shared.exceptions import MCPError
from mcp.types import (
    ElicitRequest,
    ElicitRequestFormParams,
    EmbeddedResource,
    InputRequiredResult,
    TextContent,
    TextResourceContents,
)
from mcp_types.jsonrpc import MISSING_REQUIRED_CLIENT_CAPABILITY
from pydantic import AfterValidator, BaseModel

from mcp_service_kit import BaseMCPServer, BaseService
from mcp_service_kit.discovery import CALL_TOOL_NAME

SERVICE_NAME = "contract"
SERVICE_VERSION = "1.4.0"

# Every model-visible tool an anonymous client may see, by contract role.
TYPED_TOOLS = ["get_person", "list_people", "tree", "get_pair", "count_things", "maybe_person"]
LEGACY_TOOLS = ["legacy_text", "legacy_untyped", "with_resource"]
FAILING_TOOLS = [
    "tool_error",
    "crash",
    "validated_tool",
    "rate_limited",
    "upstream_timeout",
]
STRUCTURED_ERROR_TOOL = "structured_error"
MOUNTED_TYPED_TOOL = "sub_mounted_page"

# Tools an anonymous client must not reach through search or call_tool.
RESTRICTED_TOOL = "admin_only"
MOUNTED_RESTRICTED_TOOL = "sub_mounted_admin"
DISABLED_TOOL = "retired_tool"
APP_ONLY_TOOL = "app_only_tool"

ADMIN_SCOPE = "admin"

# ValidationService's probes for the kit's output validation (phase 02).
MALFORMED_TOOL = "malformed_person"  # declares Person, returns {"nickname": 5}
UNSTRUCTURED_TOOL = "unstructured_person"  # declares Person, returns text only
INVALID_SCHEMA_TOOL = "invalid_schema"  # declares a schema that isn't valid JSON Schema
HUGE_VALUE_TOOL = "huge_count"  # declares Counter, returns a 10 kB string as the count
TYPED_ERROR_TOOL = "typed_error"  # declares Person, returns an error result
INPUT_REQUEST_TOOL = "confirm_person"  # declares Person, asks the client first
LIMITED_TOOL = "big_page"  # declares Page; ResponseLimitingMiddleware truncates it
SELF_REF_TOOL = "self_ref_schema"  # declares a schema whose $ref never resolves
DATE_DEFAULT_TOOL = "date_default_schema"  # declares a schema with a Python date default
RESPONSE_LIMIT = 2_000

# SearchService's tools for exact-name search (phase 02).
SHORT_NAME_TOOL = "q"
SEARCH_TOOLS = [SHORT_NAME_TOOL, "get_person", "get_person_history", "person_get_all"]
SEARCH_DISABLED_TOOL = "get_person_retired"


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


class Counter(BaseModel):
    count: int


class Leaf(BaseModel):
    value: int


class Pair(BaseModel):
    """Uses one sub-model twice; FastMCP inlines both (notes.md#a1)."""

    left: Leaf
    right: Leaf


def needs_admin(ctx) -> bool:
    return bool(ctx.token and ADMIN_SCOPE in ctx.token.scopes)


def reject_with_input(value: str) -> str:
    raise ValueError(f"bad value secret-wire-{value}")


VALIDATED_TOOL = "validated_tool"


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
        def validated_tool(value: Annotated[str, AfterValidator(reject_with_input)]) -> str:
            """Reject a value with a custom validator message containing the input"""
            return value

        @mcp.tool()
        def rate_limited() -> str:
            """Fail with an upstream HTTP 429"""
            request = httpx2.Request("GET", "https://example.com")
            response = httpx2.Response(429, request=request)
            raise httpx2.HTTPStatusError(
                "upstream body secret-429", request=request, response=response
            )

        @mcp.tool()
        def upstream_timeout() -> str:
            """Fail with an upstream timeout"""
            raise httpx2.ReadTimeout("upstream body secret-timeout")

        @mcp.tool()
        def structured_error() -> ToolResult:
            """Fail with a structured error result"""
            return ToolResult(
                content="quota exceeded",
                structured_content={
                    "error": {"code": "quota_exceeded", "message": "quota exceeded"}
                },
                meta={"provider": {"trace_id": "abc123"}},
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


class ValidationService(ContractService):
    """ContractService plus tools whose output the kit must check (R4-R6, R12)."""

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        super().register_mcp_tools(mcp)

        @mcp.tool(name=MALFORMED_TOOL)
        def malformed_person() -> Person:
            """Return a person whose fields break the declared schema"""
            return {"nickname": 5}  # type: ignore[return-value]

        @mcp.tool(name=UNSTRUCTURED_TOOL, output_schema=Person.model_json_schema())
        def unstructured_person() -> ToolResult:
            """Return only text, although a Person schema is declared"""
            return ToolResult(content="ann")

        @mcp.tool(
            name=INVALID_SCHEMA_TOOL,
            output_schema={"type": "object", "properties": {"x": {"type": 5}}},
        )
        def invalid_schema() -> dict[str, Any]:
            """Return data for a schema that is not valid JSON Schema"""
            return {"x": 1}

        @mcp.tool(
            name=SELF_REF_TOOL,
            output_schema={"type": "object", "properties": {"a": {"$ref": "#/properties/a"}}},
        )
        def self_ref_schema() -> dict[str, Any]:
            """Return data for a schema whose reference points at itself"""
            return {"a": 1}

        @mcp.tool(
            name=DATE_DEFAULT_TOOL,
            output_schema={
                "type": "object",
                "properties": {"d": {"type": "string", "default": datetime.date(2026, 1, 1)}},
            },
        )
        def date_default_schema() -> dict[str, Any]:
            """Return data for a schema whose default is a Python date"""
            return {"d": "x"}

        @mcp.tool(name=HUGE_VALUE_TOOL)
        def huge_count() -> Counter:
            """Return a count that is a 10 kB string"""
            return {"count": "x" * 10_000}  # type: ignore[return-value]

        @mcp.tool(name=TYPED_ERROR_TOOL)
        def typed_error() -> Person:
            """Fail with an error result that doesn't match the Person schema"""
            return ToolResult(  # type: ignore[return-value]
                content="quota exceeded",
                structured_content={"error": {"code": "quota_exceeded"}},
                is_error=True,
            )

        @mcp.tool(name=INPUT_REQUEST_TOOL)
        def confirm_person(name: str, ctx: Context) -> Person | InputRequiredResult:
            """Ask the client to confirm, then return the person"""
            if ctx.input_responses is None:
                return InputRequiredResult(
                    input_requests={
                        "confirm": ElicitRequest(
                            params=ElicitRequestFormParams(
                                message=f"Look up {name}?",
                                requested_schema={
                                    "type": "object",
                                    "properties": {"ok": {"type": "boolean"}},
                                },
                            )
                        )
                    }
                )
            return Person(name=name)

        @mcp.tool(name=LIMITED_TOOL)
        def big_page() -> Page:
            """Return a page too large for the response limit"""
            return Page(items=[Person(name=f"person {i}") for i in range(200)])


class SearchService(BaseService):
    """Tools whose names exercise exact-name search (R2)."""

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "search"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool(name=SHORT_NAME_TOOL)
        def q(text: str) -> str:
            """Answer a quick question"""
            return text

        @mcp.tool()
        def get_person(name: str) -> str:
            """Look up a person by name"""
            return name

        @mcp.tool()
        def get_person_history(name: str) -> str:
            """Look up a person's history: get person history, person get, get person"""
            return name

        @mcp.tool()
        def person_get_all() -> str:
            """Get every person: person get all, get person, person"""
            return "all"

        @mcp.tool(name=SEARCH_DISABLED_TOOL, tags={"retired"})
        def get_person_retired(name: str) -> str:
            """A retired way to get a person, disabled at startup"""
            return name

        mcp.disable(tags={"retired"})


class ReservedNameService(BaseService):
    """A typed tool named like dynamic discovery's call_tool, for eager mode (R4)."""

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "reserved"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool(name=CALL_TOOL_NAME)
        def call_tool(x: int) -> int:
            """Return a count, but return text instead"""
            return "oops"  # type: ignore[return-value]


class ContractServer(BaseMCPServer):
    service_title = "Contract"
    service_description = "Tool-contract test service"
    service_version = SERVICE_VERSION
    # The service each test server serves; make_server() and the stdio
    # script build it from here.
    service_class: type[BaseService] = ContractService

    # Token string -> StaticTokenVerifier metadata. None means no auth provider.
    tokens: dict[str, dict[str, Any]] | None = None

    def create_auth_provider(self) -> AuthProvider | None:
        if self.tokens is None:
            return None
        return StaticTokenVerifier(tokens=self.tokens)


class ValidationServer(ContractServer):
    service_class = ValidationService

    def create_middleware(self) -> list[Middleware]:
        return [ResponseLimitingMiddleware(max_size=RESPONSE_LIMIT, tools=[LIMITED_TOOL])]


class SearchServer(ContractServer):
    service_class = SearchService


class ReservedNameServer(ContractServer):
    service_class = ReservedNameService


class FrameworkFailingMiddleware(Middleware):
    """Raises on two ordinary tools to exercise service-middleware failures."""

    async def on_call_tool(self, context, call_next):
        name = context.message.name
        if name == "get_pair":
            raise RuntimeError("middleware-secret=abc123")
        if name == "tree":
            raise InsufficientScopeError(["admin"])
        return await call_next(context)


class MiddlewareFailureServer(ContractServer):
    """ContractServer with middleware that limits results and raises on two tools."""

    def create_middleware(self) -> list[Middleware]:
        # The response limiter is outside the failing middleware; the kit's
        # outermost error normalizer still produces untruncated error results.
        return [
            ResponseLimitingMiddleware(max_size=10),
            FrameworkFailingMiddleware(),
        ]


class ProtocolService(BaseService):
    """A tool that raises a protocol-level capability error (R7)."""

    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "protocol"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool()
        def missing_capability() -> str:
            """Require a client capability the caller did not declare"""
            raise MCPError(
                code=MISSING_REQUIRED_CLIENT_CAPABILITY,
                message="client lacks the required capability",
            )


class ProtocolServer(ContractServer):
    service_class = ProtocolService


class TokenServer(ContractServer):
    tokens = {
        "admin-token": {"client_id": "operator", "scopes": ["admin"]},
        "reader-token": {"client_id": "reader", "scopes": []},
    }


class AuthMiddlewareServer(TokenServer):
    def create_middleware(self) -> list[Middleware]:
        return [AuthMiddleware(auth=require_scopes("admin"))]


class ErrorHandlingMiddlewareServer(ContractServer):
    def create_middleware(self) -> list[Middleware]:
        return [ErrorHandlingMiddleware()]


class VersionedService(ContractService):
    def register_mcp_tools(self, mcp: FastMCP) -> None:
        super().register_mcp_tools(mcp)

        @mcp.tool(version="1.0")
        def versioned_add(a: int, b: int) -> int:
            """Add two numbers at version 1.0"""
            return a + b


class VersionedServer(ContractServer):
    service_class = VersionedService


class VersionedAuthMiddlewareServer(VersionedServer):
    def create_middleware(self) -> list[Middleware]:
        return [AuthMiddleware(auth=lambda _context: True)]


class GlobalRaisingMiddleware(Middleware):
    """Raises on every call, including the outer call_tool proxy pass."""

    async def on_call_tool(self, context, call_next):
        raise RuntimeError("global-middleware-secret")


class GlobalMiddlewareFailureServer(ContractServer):
    def create_middleware(self) -> list[Middleware]:
        return [GlobalRaisingMiddleware()]


class RateLimitedServer(ContractServer):
    def create_middleware(self) -> list[Middleware]:
        # Capacity 1 with no refill: a direct call consumes one token, while a
        # proxied call consumes the outer pass's token and trips on the inner
        # target pass (or trips on the outer pass once the bucket is empty).
        return [
            RateLimitingMiddleware(
                max_requests_per_second=0, burst_capacity=1, global_limit=True
            )
        ]


class CompositionService(ContractService):
    def get_service_name(self) -> str:
        return "compose"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        super().register_mcp_tools(mcp)

        @mcp.tool()
        async def compose(ctx: Context) -> str:
            """Call another tool in-process and return its payload"""
            result = await ctx.fastmcp.call_tool("get_person", {"name": "ann"})
            return str(result.structured_content)

        @mcp.tool()
        async def compose_catches_failure(ctx: Context) -> str:
            """Call a failing tool in-process and catch its raw exception"""
            try:
                await ctx.fastmcp.call_tool("crash", {})
            except ToolError as exc:
                return type(exc).__name__
            return "no-failure"


class CompositionServer(ContractServer):
    service_class = CompositionService
