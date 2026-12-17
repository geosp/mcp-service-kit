"""
Structured error envelopes for framework-level tool failures.

FastMCP reports invalid arguments, unknown tools and uncaught exceptions as
``isError: true`` text results. Deterministic clients need a stable code, so
the kit's outermost ``on_call_tool`` middleware turns raised exceptions into
the same ``{"error": {"code", "message", "details"?}}`` envelope the output
validator uses. Provider-returned ``ToolResult`` objects pass through
unchanged, and protocol-level ``MCPError`` values are re-raised.

Import-light by design: this module must not import ``mcp_service_kit.cache``,
so the package keeps importing without the optional ``[redis]`` extra.
"""

from __future__ import annotations

import contextvars
import logging
from collections.abc import Iterator, Mapping
from typing import Any, get_args

import mcp_types as mt
from fastmcp.exceptions import (
    AuthorizationError,
    DisabledError,
    InsufficientScopeError,
    NotFoundError,
    ToolError,
)
from fastmcp.exceptions import ValidationError as FastMCPValidationError
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext

# FastMCP's own AuthMiddleware resolves the requested tool version this way;
# reusing it keeps the visibility re-check looking up the same tool version.
from fastmcp.server.middleware.authorization import _requested_version
from fastmcp.tools import ToolResult
from fastmcp.utilities.exceptions import get_http_status_code, is_timeout_error
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError as PydanticValidationError
from pydantic_core import ErrorType

from .discovery import RESERVED_TOOL_NAMES

logger = logging.getLogger(__name__)

INVALID_ARGUMENTS = "invalid_arguments"
UNKNOWN_TOOL = "unknown_tool"
INTERNAL_ERROR = "internal_error"
TOOL_ERROR = "tool_error"
AUTHORIZATION_ERROR = "authorization_error"

MAX_MESSAGE_LENGTH = 500
MAX_DETAIL_ERRORS = 20
MAX_FIELD_LENGTH = 64
MAX_ITEM_MESSAGE_LENGTH = 200

_FALLBACK_INTERNAL_MESSAGE = "Tool call failed with an internal error"
_UNKNOWN_TOOL_MESSAGE = "Unknown tool"
_EXTRA_TOP_LEVEL_ERROR_TYPES = frozenset(
    {"unexpected_keyword_argument", "unexpected_positional_argument"}
)
_AUTHORIZATION_MESSAGE = "Authorization failed"
_ERROR_HANDLING_MCP_CODES = frozenset({-32603, -32602, -32001, -32002, -32000})

_call_depth: contextvars.ContextVar[int] = contextvars.ContextVar(
    "mcp_service_kit_error_call_depth", default=0
)
_middleware_mcp_errors: contextvars.ContextVar[list[BaseException] | None] = (
    contextvars.ContextVar("mcp_service_kit_middleware_mcp_errors", default=None)
)
_transformed_mcp_errors: contextvars.ContextVar[
    list[tuple[MCPError, BaseException]] | None
] = contextvars.ContextVar("mcp_service_kit_transformed_mcp_errors", default=None)
_proxy_request_active: contextvars.ContextVar[bool] = contextvars.ContextVar(
    "mcp_service_kit_error_proxy_request", default=False
)

_BUILTIN_ERROR_TYPES = frozenset(get_args(ErrorType))

# Safe, kit-owned labels for common Pydantic error types. Never copy
# Pydantic's ``msg`` for unknown/custom types: a field validator's message can
# include the raw input value.
_SAFE_VALIDATION_MESSAGES = {
    "missing": "Missing required argument",
    "missing_argument": "Missing required argument",
    "missing_required_argument": "Missing required argument",
    "extra_forbidden": "Unexpected argument",
    "unexpected_keyword_argument": "Unexpected argument",
    "unexpected_positional_argument": "Unexpected argument",
    "int_parsing": "Input should be a valid integer",
    "int_type": "Input should be a valid integer",
    "float_parsing": "Input should be a valid number",
    "float_type": "Input should be a valid number",
    "bool_parsing": "Input should be a valid boolean",
    "bool_type": "Input should be a valid boolean",
    "string_type": "Input should be a valid string",
    "string_too_short": "String is too short",
    "string_too_long": "String is too long",
    "greater_than": "Number is too small",
    "greater_than_equal": "Number is too small",
    "less_than": "Number is too large",
    "less_than_equal": "Number is too large",
    "list_type": "Input should be a valid list",
    "dict_type": "Input should be a valid object",
    "json_invalid": "Invalid JSON",
    "literal_error": "Input is not one of the allowed values",
    "enum": "Input is not one of the allowed values",
}


def _truncate(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    return text[: limit - 1] + "…"


def bounded_message(prefix: str, detail: str) -> str:
    """Join a message's prefix and detail, cut to MAX_MESSAGE_LENGTH characters.

    The prefix names the tool and the failing path, so it comes first and
    survives the cut; the detail, which may quote a large value, is cut.
    """
    message = f"{prefix}: {detail}" if detail else prefix
    return _truncate(message, MAX_MESSAGE_LENGTH)


def error_result(
    code: str,
    message: str,
    details: Mapping[str, Any] | None = None,
    meta: Mapping[str, Any] | None = None,
) -> ToolResult:
    """Build the kit's error result envelope, with the message in ``content``."""
    error: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        error["details"] = dict(details)
    return ToolResult(
        content=message,
        structured_content={"error": error},
        meta=dict(meta) if meta is not None else None,
        is_error=True,
    )


def _walk_causes(exc: BaseException) -> Iterator[BaseException]:
    """Yield the exception and its explicit ``__cause__`` chain once each.

    Only explicit ``raise ... from ...`` links are followed. Python's implicit
    ``__context__`` can be set by a provider raising ``ToolError`` inside an
    unrelated ``except`` block; ignoring it keeps that provider message a
    ``tool_error`` instead of reclassifying it from the unrelated exception.
    FastMCP's own wrappers and validation errors use explicit ``from``.
    """
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        current = current.__cause__


def _tool_label(tool_name: Any) -> str:
    label = str(tool_name) if tool_name is not None else ""
    return label[:MAX_FIELD_LENGTH]


def _bounded_text(text: Any) -> str:
    value = str(text) if text is not None else ""
    return _truncate(value, MAX_MESSAGE_LENGTH)


def _safe_error_type(raw_type: Any) -> str:
    if isinstance(raw_type, str) and raw_type in _BUILTIN_ERROR_TYPES:
        return raw_type
    return "custom_error"


def _safe_validation_detail(error_type: str) -> str:
    if error_type in _SAFE_VALIDATION_MESSAGES:
        return _SAFE_VALIDATION_MESSAGES[error_type]
    if error_type == "custom_error":
        return "Invalid value"
    return f"Invalid {error_type.replace('_', ' ')}"


def _pydantic_error(exc: BaseException) -> PydanticValidationError | None:
    for item in _walk_causes(exc):
        if isinstance(item, PydanticValidationError):
            return item
    return None


def _invalid_details(
    tool_name: str, errors: list[dict[str, Any]] | None = None
) -> dict[str, Any]:
    details: dict[str, Any] = {"tool": _tool_label(tool_name)}
    if errors:
        details["errors"] = errors
    return details


def _invalid_arguments_details(
    tool_name: str, exc: BaseException
) -> dict[str, Any]:
    pydantic_error = _pydantic_error(exc)
    if pydantic_error is None:
        return _invalid_details(tool_name)

    errors: list[dict[str, Any]] = []
    for item in pydantic_error.errors(
        include_url=False, include_input=False
    )[:MAX_DETAIL_ERRORS]:
        raw_type = item.get("type")
        error_type = _safe_error_type(raw_type)
        raw_loc = item.get("loc") or ()
        field: str | None = None
        # An unexpected top-level argument key is client input, not a declared
        # parameter: never copy it into details or the message.
        if raw_loc and error_type not in _EXTRA_TOP_LEVEL_ERROR_TYPES:
            first = raw_loc[0]
            if isinstance(first, str):
                field = first[:MAX_FIELD_LENGTH]
            elif isinstance(first, int):
                field = str(first)
        detail = _safe_validation_detail(error_type)[:MAX_ITEM_MESSAGE_LENGTH]
        entry: dict[str, Any] = {"type": error_type, "message": detail}
        if field is not None:
            entry["field"] = field
        errors.append(entry)
    return _invalid_details(tool_name, errors)


def invalid_arguments_message(tool_name: str, details: Mapping[str, Any]) -> str:
    errors = details.get("errors")
    if isinstance(errors, list) and errors:
        summaries = []
        for entry in errors:
            if not isinstance(entry, Mapping):
                continue
            field = entry.get("field")
            text = str(entry.get("message", "Invalid value"))
            summaries.append(f"{field}: {text}" if field else text)
        detail = "; ".join(summaries) or "Invalid value"
    else:
        detail = "the arguments could not be validated"
    return bounded_message(
        f"Invalid arguments for tool {_tool_label(tool_name)!r}", detail
    )


def _invalid_arguments(tool_name: str, exc: BaseException) -> tuple[str, str, dict]:
    details = _invalid_arguments_details(tool_name, exc)
    return INVALID_ARGUMENTS, invalid_arguments_message(tool_name, details), details


def _unknown_tool_message() -> str:
    return _UNKNOWN_TOOL_MESSAGE


def _proxy_target(
    context: MiddlewareContext[mt.CallToolRequestParams],
    proxy_name: str | None,
) -> str | None:
    if not proxy_name or context.message.name != proxy_name:
        return None
    arguments = context.message.arguments or {}
    if not isinstance(arguments, Mapping):
        return None
    target = arguments.get("name")
    return target if isinstance(target, str) else None


def _effective_tool_name(
    context: MiddlewareContext[mt.CallToolRequestParams],
    proxy_name: str | None,
) -> str:
    target = _proxy_target(context, proxy_name)
    if target is not None:
        return target
    return getattr(context.message, "name", "") or ""


def _internal_message(tool_name: Any) -> str:
    return bounded_message(
        f"Tool {_tool_label(tool_name)!r} failed with an internal error", ""
    )


def _synthetic_proxy_target(
    context: MiddlewareContext[mt.CallToolRequestParams],
    proxy_name: str | None,
) -> str | None:
    target = _proxy_target(context, proxy_name)
    return target if target in RESERVED_TOOL_NAMES else None


def _is_safe_fastmcp_wrapped_tool_error(exc: ToolError) -> bool:
    cause = exc.__cause__
    if cause is None:
        return False
    return is_timeout_error(cause) or get_http_status_code(cause) == 429


def _authorization_message(exc: AuthorizationError) -> str:
    if isinstance(exc, InsufficientScopeError):
        scopes = getattr(exc, "required_scopes", None) or []
        if scopes:
            return bounded_message(
                "Insufficient scope",
                "Required: " + ", ".join(str(scope) for scope in scopes),
            )
        return "Insufficient scope"
    return _AUTHORIZATION_MESSAGE


async def _is_missing_or_hidden(
    context: MiddlewareContext[mt.CallToolRequestParams], tool_name: str
) -> bool:
    """Whether the current caller cannot resolve ``tool_name`` at all.

    FastMCP's ``AuthMiddleware`` raises a deliberately ambiguous
    ``AuthorizationError`` when ``get_tool()`` returns ``None`` — the same
    path for a missing, disabled, auth-hidden or discovery-hidden tool. Ask
    the server whether the tool resolves to keep those refusals ``unknown_tool``
    (R2) while an authorization denial for a resolvable tool stays
    ``authorization_error`` (R6). No server context (unit tests, foreign
    callers) falls back to ``authorization_error``.
    """
    if not tool_name:
        return False
    fastmcp_context = getattr(context, "fastmcp_context", None)
    fastmcp = getattr(fastmcp_context, "fastmcp", None)
    if fastmcp is None:
        return False
    try:
        version = _requested_version(getattr(context.message, "meta", None))
        return await fastmcp.get_tool(tool_name, version=version) is None
    except Exception:
        return False


async def _classify(
    exc: BaseException,
    context: MiddlewareContext[mt.CallToolRequestParams],
    proxy_name: str | None,
) -> tuple[str, str, dict[str, Any] | None]:
    tool_name = _effective_tool_name(context, proxy_name)
    cause_chain = list(_walk_causes(exc))

    for item in cause_chain:
        if isinstance(item, FastMCPValidationError):
            return _invalid_arguments(tool_name, exc)
        if isinstance(item, (NotFoundError, DisabledError)):
            return UNKNOWN_TOOL, _unknown_tool_message(), None
        if isinstance(item, AuthorizationError):
            if await _is_missing_or_hidden(context, tool_name):
                return UNKNOWN_TOOL, _unknown_tool_message(), None
            return AUTHORIZATION_ERROR, _authorization_message(item), None

    # The proxy refuses synthetic targets with a ValueError, which FastMCP's
    # core wraps into a ToolError from that ValueError. Check after the known
    # exception types above so malformed proxy arguments, authorization
    # failures and unrelated middleware exceptions keep their own codes.
    target = _synthetic_proxy_target(context, proxy_name)
    if (
        target is not None
        and isinstance(exc, ToolError)
        and any(isinstance(item, ValueError) for item in cause_chain)
    ):
        message = bounded_message(
            f"Tool {target!r} is a synthetic discovery tool and cannot be called "
            f"through {proxy_name!r}",
            "",
        )
        details = _invalid_details(
            tool_name,
            [
                {
                    "field": "name",
                    "type": "custom_error",
                    "message": "Synthetic discovery tool",
                }
            ],
        )
        return INVALID_ARGUMENTS, message, details

    if isinstance(exc, ToolError):
        if exc.__cause__ is None:
            return TOOL_ERROR, _bounded_text(exc) or "Tool call failed", None
        if _is_safe_fastmcp_wrapped_tool_error(exc):
            return TOOL_ERROR, _bounded_text(exc), None

    return INTERNAL_ERROR, _internal_message(tool_name), None


def _exception_names(exc: BaseException) -> str:
    names = [type(item).__name__ for item in _walk_causes(exc)]
    shown = names[:5]
    if len(names) > len(shown):
        shown.append("...")
    return "->".join(shown)


def _log_failure(tool_name: Any, code: str, exc: BaseException) -> None:
    log = logger.error if code == INTERNAL_ERROR else logger.warning
    log(
        "Tool call %r failed: code=%s exceptions=%s",
        _tool_label(tool_name),
        code,
        _exception_names(exc),
    )


def _unwrap_mcp_error(exc: BaseException) -> BaseException:
    """Undo FastMCP ErrorHandlingMiddleware's conversion of tool errors.

    Its plain MCPError wraps the original tool/core exception as an explicit
    cause; re-classifying that cause keeps the kit envelope and redaction
    (missing arguments stay invalid_arguments, unexpected failures stay
    internal_error). Direct protocol MCPErrors, including RateLimitError and
    missing-client-capability, have no such cause and stay protocol errors.
    """
    if (
        type(exc) is MCPError
        and exc.error.code in _ERROR_HANDLING_MCP_CODES
        and exc.__cause__ is not None
        and not isinstance(exc.__cause__, MCPError)
    ):
        return exc.__cause__
    return exc


def _is_request_call(context: MiddlewareContext[mt.CallToolRequestParams]) -> bool:
    """True for a wire/MCP request call, False for direct in-process FastMCP calls.

    In-process ``FastMCP.call_tool()`` keeps its old exception behavior (it
    raises ToolError/ValidationError/NotFoundError) for provider code and
    tests; wire tools/call results are the contract the normalizer owns.
    Unit tests with a bare context (no real FastMCP context) are normalized.
    """
    fastmcp_context = getattr(context, "fastmcp_context", None)
    if fastmcp_context is None:
        return False
    if not hasattr(fastmcp_context, "fastmcp"):
        return True
    return getattr(fastmcp_context, "request_context", None) is not None


def _recorded_transformed_error(exc: BaseException) -> BaseException | None:
    recorded = _transformed_mcp_errors.get()
    if not recorded:
        return None
    chain_ids = {id(item) for item in _walk_causes(exc)}
    for wrapper, cause in reversed(recorded):
        if id(wrapper) in chain_ids:
            return cause
    return None


def _recorded_mcp_error(exc: BaseException) -> BaseException | None:
    recorded = _middleware_mcp_errors.get()
    if not recorded:
        return None
    chain_ids = {id(item) for item in _walk_causes(exc)}
    for error in reversed(recorded):
        if id(error) in chain_ids:
            return error
    return None


class ErrorNormalizationMiddleware(Middleware):
    """
    Turn framework exceptions from a tool call into structured error results.

    Runs outermost so it sees failures from the tool core and from service
    middleware. It only handles raised exceptions; returned values, including
    provider error results, pass through unchanged. Protocol-level ``MCPError``
    values are re-raised. Any failure while classifying, logging or building
    the envelope falls back to a generic ``internal_error`` result instead of
    escaping as a JSON-RPC error.

    Normalization applies to wire ``tools/call`` requests at the request's
    outer pass. Direct in-process ``FastMCP.call_tool()`` calls and nested
    tool/middleware calls keep their FastMCP exception behavior; the dynamic
    proxy's inner call is normalized by the outer request pass with the proxy
    target's name, so direct and proxied wire calls produce the same envelope.
    """

    def __init__(self, proxy_name: str | None = None) -> None:
        self._proxy_name = proxy_name

    async def on_request(
        self,
        context: MiddlewareContext[mt.Request[Any, Any]],
        call_next: CallNext[mt.Request[Any, Any], Any],
    ) -> Any:
        # Service middleware can raise MCPError from on_request, including on
        # the proxy's internal tools/list catalog fetch where on_call_tool is
        # not the active hook. Record protocol errors seen inside a proxy call
        # so the outer pass can re-raise the original MCPError instead of
        # FastMCP's core wrapping it into a ToolError.
        try:
            return await call_next(context)
        except MCPError as exc:
            unwrapped = _unwrap_mcp_error(exc)
            if unwrapped is not exc:
                transformed = _transformed_mcp_errors.get()
                if (
                    transformed is not None
                    and _call_depth.get() > 0
                    and _proxy_request_active.get()
                ):
                    transformed.append((exc, unwrapped))
            else:
                recorded = _middleware_mcp_errors.get()
                if (
                    recorded is not None
                    and _call_depth.get() > 0
                    and _proxy_request_active.get()
                ):
                    recorded.append(exc)
            raise

    async def on_call_tool(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        call_next: CallNext[mt.CallToolRequestParams, ToolResult],
    ) -> ToolResult:
        depth = _call_depth.get()
        depth_token = _call_depth.set(depth + 1)
        errors_token = None
        transformed_token = None
        proxy_token = None
        if depth == 0:
            errors_token = _middleware_mcp_errors.set([])
            transformed_token = _transformed_mcp_errors.set([])
            proxy_token = _proxy_request_active.set(
                _proxy_target(context, self._proxy_name) is not None
            )
        try:
            should_normalize = depth == 0 and _is_request_call(context)
            try:
                return await call_next(context)
            except MCPError as exc:
                unwrapped = _unwrap_mcp_error(exc)
                if unwrapped is not exc:
                    if should_normalize and depth == 0:
                        return await self._normalize(context, unwrapped)
                    transformed = _transformed_mcp_errors.get()
                    if (
                        transformed is not None
                        and depth > 0
                        and _proxy_request_active.get()
                    ):
                        transformed.append((exc, unwrapped))
                    # Preserve ErrorHandlingMiddleware's MCPError type for
                    # in-process and nested callers instead of replacing it
                    # with the underlying FastMCP exception.
                    raise
                recorded = _middleware_mcp_errors.get()
                if (
                    recorded is not None
                    and depth > 0
                    and _proxy_request_active.get()
                ):
                    recorded.append(exc)
                raise
            except Exception as exc:
                if not should_normalize or depth > 0:
                    raise
                recorded_error = _recorded_mcp_error(exc)
                if recorded_error is not None:
                    raise recorded_error
                transformed_error = _recorded_transformed_error(exc)
                if transformed_error is not None:
                    return await self._normalize(context, transformed_error)
                return await self._normalize(context, exc)
        finally:
            if proxy_token is not None:
                _proxy_request_active.reset(proxy_token)
            if errors_token is not None:
                _middleware_mcp_errors.reset(errors_token)
            if transformed_token is not None:
                _transformed_mcp_errors.reset(transformed_token)
            _call_depth.reset(depth_token)

    async def _normalize(
        self,
        context: MiddlewareContext[mt.CallToolRequestParams],
        exc: BaseException,
    ) -> ToolResult:
        tool_name = _effective_tool_name(context, self._proxy_name)
        try:
            code, message, details = await _classify(exc, context, self._proxy_name)
        except Exception:
            code = INTERNAL_ERROR
            message = _FALLBACK_INTERNAL_MESSAGE
            details = None
        try:
            _log_failure(tool_name, code, exc)
        except Exception:
            code = INTERNAL_ERROR
            message = _FALLBACK_INTERNAL_MESSAGE
            details = None
        try:
            return error_result(code, message, details)
        except Exception:
            return ToolResult(
                content=_FALLBACK_INTERNAL_MESSAGE,
                structured_content={
                    "error": {
                        "code": INTERNAL_ERROR,
                        "message": _FALLBACK_INTERNAL_MESSAGE,
                    }
                },
                is_error=True,
            )
