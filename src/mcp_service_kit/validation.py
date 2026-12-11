"""
Server-side output validation for kit-built servers

FastMCP sends a typed tool's ``structuredContent`` without checking it
against the tool's ``outputSchema``, and in dynamic discovery the MCP SDK
client can't check a proxied result either. So the kit checks every plain
successful result of a typed tool on the server, in both discovery modes,
and turns a result that breaks its schema into an error result:

    {"error": {"code": "output_validation_failed",
               "message": "...",
               "details": {"structured_content": <what the tool returned>}}}

The tool already ran, so the original payload is kept for the client to
reconcile, and a client must not retry blindly.

The server factory adds the middleware last, so it is innermost: it checks
what the tool returned against the schema the tool declared, before any
service middleware reshapes the result. Middleware that reshapes results
must also reshape the advertised schema, as FastMCP's
``ResponseLimitingMiddleware`` does.

The schema checks follow the MCP SDK client's (``validate_tool_result``):
the schema itself is checked first, ``$ref`` resolves only within the schema
document (no remote retrieval), and the most relevant error is reported.

Import-light by design: this module must not import ``mcp_service_kit.cache``,
so the package keeps importing without the optional ``[redis]`` extra.
"""

import functools
import json
from collections.abc import Iterable, Mapping
from typing import Any

import anyio.to_thread
import mcp_types as mt
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

# FastMCP's own AuthMiddleware resolves the requested tool version this way;
# reusing it keeps the validator looking up the same tool the call runs.
from fastmcp.server.middleware.authorization import _requested_version
from fastmcp.tools import InputRequiredToolResult, ToolResult
from jsonschema import exceptions as jsonschema_exceptions
from jsonschema.protocols import Validator
from jsonschema.validators import validator_for
from referencing import Registry
from referencing.exceptions import Unresolvable

from .discovery import RESERVED_TOOL_NAMES

OUTPUT_VALIDATION_FAILED = "output_validation_failed"
MAX_MESSAGE_LENGTH = 500
DEFAULT_VALIDATOR_CACHE_SIZE = 256


def _compile_validator(schema_json: str) -> Validator:
    """Check a schema and compile its validator. Raises SchemaError."""
    schema = json.loads(schema_json)
    validator_cls = validator_for(schema)
    validator_cls.check_schema(schema)
    # An explicit empty registry: `$ref`s resolve within the schema document
    # and the bundled metaschemas, and nothing is ever fetched.
    return validator_cls(schema, registry=Registry())


def bounded_message(prefix: str, detail: str) -> str:
    """Join a message's prefix and detail, cut to MAX_MESSAGE_LENGTH characters.

    The prefix names the tool and the failing path, so it comes first and
    survives the cut; the detail, which may quote a large value, is cut.
    """
    message = f"{prefix}: {detail}" if detail else prefix
    if len(message) <= MAX_MESSAGE_LENGTH:
        return message
    return message[: MAX_MESSAGE_LENGTH - 1] + "…"


def _error_meta(meta: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The failed result's meta, minus FastMCP's ``wrap_result`` flag.

    FastMCP sets the flag on a scalar result it wrapped as ``{"result": ...}``.
    The error result isn't wrapped, so a client that unwraps on the flag
    would misread it.
    """
    if not meta:
        return None
    kept = dict(meta)
    fastmcp_meta = kept.get("fastmcp")
    if isinstance(fastmcp_meta, Mapping) and "wrap_result" in fastmcp_meta:
        rest = {key: value for key, value in fastmcp_meta.items() if key != "wrap_result"}
        if rest:
            kept["fastmcp"] = rest
        else:
            del kept["fastmcp"]
    return kept or None


def output_validation_error(
    message: str, structured_content: Any, meta: Mapping[str, Any] | None = None
) -> ToolResult:
    """The error result that replaces a result breaking its tool's schema."""
    return ToolResult(
        content=message,
        structured_content={
            "error": {
                "code": OUTPUT_VALIDATION_FAILED,
                "message": message,
                "details": {"structured_content": structured_content},
            }
        },
        meta=_error_meta(meta),
        is_error=True,
    )


class OutputValidationMiddleware(Middleware):
    """
    Turn a typed tool's malformed structured output into an error result

    Validates only plain successful results of tools that declare an
    ``outputSchema``. Passes through unchanged: the reserved discovery tools
    (skipped before any lookup), names the server can't resolve, input
    requests, anything that isn't a ``ToolResult`` (such as a task
    acknowledgement), error results, and tools without an ``outputSchema``.

    Every failure, an invalid schema included, is returned as an error
    result, never raised. Validation runs in a worker thread, with compiled
    validators cached by canonical schema JSON.
    """

    def __init__(
        self,
        skip_tools: Iterable[str] = RESERVED_TOOL_NAMES,
        cache_size: int = DEFAULT_VALIDATOR_CACHE_SIZE,
    ) -> None:
        self._skip_tools = frozenset(skip_tools)
        self._compile = functools.lru_cache(maxsize=cache_size)(_compile_validator)

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        name = context.message.name
        if name in self._skip_tools or context.fastmcp_context is None:
            return await call_next(context)

        version = _requested_version(context.message.meta)
        tool = await context.fastmcp_context.fastmcp.get_tool(name, version=version)
        result = await call_next(context)

        if tool is None or tool.output_schema is None:
            return result
        # An input request (SEP-2322) carries no tool output yet, and a task
        # acknowledgement isn't a ToolResult; both must reach the client as is.
        if isinstance(result, InputRequiredToolResult) or not isinstance(result, ToolResult):
            return result
        if result.is_error:
            return result

        failure = await anyio.to_thread.run_sync(
            self.check, name, tool.output_schema, result.structured_content
        )
        if failure is None:
            return result
        return output_validation_error(failure, result.structured_content, result.meta)

    def check(
        self, tool_name: str, schema: Mapping[str, Any], structured_content: Any
    ) -> str | None:
        """Return None if the content conforms to the schema, else the failure message."""
        if structured_content is None:
            return bounded_message(
                f"Tool {tool_name!r} has an outputSchema but returned no structured content",
                "",
            )
        try:
            validator = self._compile(json.dumps(schema, sort_keys=True))
            error = jsonschema_exceptions.best_match(validator.iter_errors(structured_content))
        except jsonschema_exceptions.SchemaError as e:
            return bounded_message(f"Tool {tool_name!r} declares an invalid outputSchema", e.message)
        except (Unresolvable, jsonschema_exceptions.UnknownType) as e:
            return bounded_message(f"Tool {tool_name!r} has an outputSchema it can't resolve", str(e))
        except Exception as e:
            # FastMCP accepts and lists schemas that jsonschema can't check: a
            # default JSON can't encode, a non-string $schema, a $ref that never
            # ends. The client must still get an error result, never an
            # internal error.
            return bounded_message(
                f"Tool {tool_name!r} has an outputSchema that can't be checked",
                f"{type(e).__name__}: {e}",
            )
        if error is None:
            return None
        return bounded_message(
            f"Tool {tool_name!r} returned structured content that breaks its outputSchema "
            f"at {error.json_path}",
            error.message,
        )
