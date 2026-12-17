"""Unit tests for framework error normalization (issue #5).

The middleware runs against a stub call_next, so each test controls exactly
which exception or result reaches it. tests/test_contract.py checks the same
behavior on the wire across transports and discovery modes.
"""

import logging
from types import SimpleNamespace

import httpx2
import mcp_types as mt
import pytest
from fastmcp.exceptions import (
    AuthorizationError,
    DisabledError,
    InsufficientScopeError,
    NotFoundError,
    ToolError,
)
from fastmcp.exceptions import ValidationError as FastMCPValidationError
from fastmcp.server.middleware import MiddlewareContext
from fastmcp.tools import InputRequiredToolResult, ToolResult
from mcp.shared.exceptions import MCPError
from pydantic import BaseModel, create_model, field_validator
from pydantic import ValidationError as PydanticValidationError

from mcp_service_kit import errors
from mcp_service_kit.discovery import CALL_TOOL_NAME, SEARCH_TOOL_NAME
from mcp_service_kit.errors import (
    AUTHORIZATION_ERROR,
    INTERNAL_ERROR,
    INVALID_ARGUMENTS,
    MAX_DETAIL_ERRORS,
    MAX_FIELD_LENGTH,
    MAX_ITEM_MESSAGE_LENGTH,
    MAX_MESSAGE_LENGTH,
    TOOL_ERROR,
    UNKNOWN_TOOL,
    ErrorNormalizationMiddleware,
)


class Args(BaseModel):
    a: int
    b: int


def pydantic_error(model=Args, **values) -> PydanticValidationError:
    try:
        model(**values)
    except PydanticValidationError as exc:
        return exc
    raise AssertionError("validation unexpectedly passed")


def chained(exception: BaseException, cause: BaseException) -> BaseException:
    try:
        raise exception from cause
    except BaseException as exc:
        return exc


def fastmcp_validation_error(model=Args, **values) -> FastMCPValidationError:
    pyd = pydantic_error(model, **values)
    return chained(FastMCPValidationError(str(pyd)), pyd)  # type: ignore[return-value]


async def run(
    exception_or_result,
    *,
    tool_name: str = "get_person",
    arguments: dict | None = None,
    proxy_name: str | None = None,
):
    context = MiddlewareContext(
        message=mt.CallToolRequestParams(
            name=tool_name, arguments=arguments or {}
        ),
        fastmcp_context=SimpleNamespace(),
    )

    async def call_next(_context):
        if isinstance(exception_or_result, BaseException):
            raise exception_or_result
        return exception_or_result

    middleware = ErrorNormalizationMiddleware(proxy_name=proxy_name)
    return await middleware.on_call_tool(context, call_next)


def envelope(result: ToolResult) -> dict:
    assert result.is_error is True
    error = result.structured_content["error"]
    assert error["code"] in {
        INVALID_ARGUMENTS,
        UNKNOWN_TOOL,
        INTERNAL_ERROR,
        TOOL_ERROR,
        AUTHORIZATION_ERROR,
    }
    assert [block.text for block in result.content] == [error["message"]]
    assert len(error["message"]) <= MAX_MESSAGE_LENGTH
    return error


# --------------------------------------------------------------------- classification


async def test_missing_argument_is_invalid_arguments_without_input_values():
    error = envelope(await run(fastmcp_validation_error(a=1)))
    assert error["code"] == INVALID_ARGUMENTS
    assert error["details"]["tool"] == "get_person"
    assert error["details"]["errors"] == [
        {
            "field": "b",
            "type": "missing",
            "message": "Missing required argument",
        }
    ]
    assert "missing" in error["message"].lower()
    assert "input_value" not in str(error)
    assert "errors.pydantic.dev" not in str(error)
    assert "input_type" not in str(error)


async def test_wrong_type_is_invalid_arguments_without_raw_input():
    error = envelope(await run(fastmcp_validation_error(a="secret-input", b=2)))
    assert error["code"] == INVALID_ARGUMENTS
    assert "secret-input" not in str(error)
    assert error["details"]["errors"][0]["field"] == "a"
    assert error["details"]["errors"][0]["type"] == "int_parsing"
    assert "valid integer" in error["details"]["errors"][0]["message"]
    assert "errors.pydantic.dev" not in str(error)


async def test_custom_validator_message_does_not_leak_input():
    class Custom(BaseModel):
        value: int

        @field_validator("value")
        @classmethod
        def reject(cls, value):
            raise ValueError(f"bad secret-value-{value}")

    pyd = pydantic_error(Custom, value=123)
    exc = chained(FastMCPValidationError(str(pyd)), pyd)
    error = envelope(await run(exc))
    assert error["code"] == INVALID_ARGUMENTS
    assert "secret-value-123" not in str(error)
    entry = error["details"]["errors"][0]
    assert entry["field"] == "value"
    assert entry["type"] in {"value_error", "custom_error"}
    assert "bad" not in entry["message"] and "Value error" not in entry["message"]


async def test_nested_mapping_keys_are_not_copied():
    class Nested(BaseModel):
        data: dict[str, int]

    pyd = pydantic_error(Nested, data={"secret-key": "not-an-int"})
    exc = chained(FastMCPValidationError(str(pyd)), pyd)
    error = envelope(await run(exc, tool_name="nested_tool"))
    assert error["code"] == INVALID_ARGUMENTS
    assert "secret-key" not in str(error)
    assert error["details"]["errors"][0]["field"] == "data"


async def test_validation_details_and_message_are_capped():
    long_field = "f" * (MAX_FIELD_LENGTH + 20)
    fields = {long_field: (int, ...)}
    fields.update({f"field_{i}": (int, ...) for i in range(MAX_DETAIL_ERRORS + 5)})
    Many = create_model("Many", **fields)
    error = envelope(await run(fastmcp_validation_error(Many)))
    assert len(error["details"]["errors"]) == MAX_DETAIL_ERRORS
    assert all(
        len(entry.get("field", "")) <= MAX_FIELD_LENGTH
        and len(entry["message"]) <= MAX_ITEM_MESSAGE_LENGTH
        for entry in error["details"]["errors"]
    )
    assert len(error["message"]) <= MAX_MESSAGE_LENGTH


async def test_validation_error_without_pydantic_cause_is_safe():
    message = "raw input secret-value should not leak"
    error = envelope(await run(FastMCPValidationError(message)))
    assert error["code"] == INVALID_ARGUMENTS
    assert "secret-value" not in str(error)
    assert error["details"] == {"tool": "get_person"}


async def test_unknown_tool_direct():
    error = envelope(await run(NotFoundError("Unknown tool: 'nope'")))
    assert error["code"] == UNKNOWN_TOOL
    assert error["message"].startswith("Unknown tool")
    assert "details" not in error


async def test_unknown_proxy_target_uses_target_name():
    exc = chained(
        ToolError("Error calling tool 'call_tool': Unknown tool: 'nope'"),
        NotFoundError("Unknown tool: 'nope'"),
    )
    error = envelope(
        await run(
            exc,
            tool_name=CALL_TOOL_NAME,
            arguments={"name": "nope", "arguments": {}},
            proxy_name=CALL_TOOL_NAME,
        )
    )
    assert error["code"] == UNKNOWN_TOOL
    assert error["message"] == "Unknown tool"


async def test_disabled_tool_is_unknown():
    error = envelope(await run(DisabledError("disabled")))
    assert error["code"] == UNKNOWN_TOOL


async def test_synthetic_proxy_target_is_invalid_arguments_only_in_dynamic_mode():
    exc = chained(ValueError("'search_tools' is a synthetic tool"), ToolError("x"))
    # ToolError wrapping ValueError represents FastMCP's core wrapper.
    wrapped = chained(
        ToolError(f"Error calling tool 'call_tool': {exc}"), ValueError("synthetic")
    )
    error = envelope(
        await run(
            wrapped,
            tool_name=CALL_TOOL_NAME,
            arguments={"name": SEARCH_TOOL_NAME, "arguments": {}},
            proxy_name=CALL_TOOL_NAME,
        )
    )
    assert error["code"] == INVALID_ARGUMENTS
    assert "synthetic" in error["message"]
    assert error["details"]["errors"][0]["type"] == "custom_error"

    eager_error = envelope(
        await run(
            wrapped,
            tool_name=CALL_TOOL_NAME,
            arguments={"name": SEARCH_TOOL_NAME, "arguments": {}},
            proxy_name=None,
        )
    )
    assert eager_error["code"] == INTERNAL_ERROR
    assert "synthetic" not in eager_error["message"]


async def test_synthetic_target_does_not_preempt_other_exception_codes():
    arguments = {"name": SEARCH_TOOL_NAME, "arguments": {}}
    auth_error = envelope(
        await run(
            InsufficientScopeError(["admin"]),
            tool_name=CALL_TOOL_NAME,
            arguments=arguments,
            proxy_name=CALL_TOOL_NAME,
        )
    )
    assert auth_error["code"] == AUTHORIZATION_ERROR

    internal_error = envelope(
        await run(
            RuntimeError("secret"),
            tool_name=CALL_TOOL_NAME,
            arguments=arguments,
            proxy_name=CALL_TOOL_NAME,
        )
    )
    assert internal_error["code"] == INTERNAL_ERROR
    assert "secret" not in str(internal_error)

    validation_error = envelope(
        await run(
            fastmcp_validation_error(a=1),
            tool_name=CALL_TOOL_NAME,
            arguments=arguments,
            proxy_name=CALL_TOOL_NAME,
        )
    )
    assert validation_error["code"] == INVALID_ARGUMENTS
    assert validation_error["details"]["errors"][0]["field"] == "b"
    assert "synthetic" not in validation_error["message"]


async def test_unchained_tool_error_preserves_message():
    error = envelope(await run(ToolError("domain failure: quota exceeded")))
    assert error["code"] == TOOL_ERROR
    assert error["message"] == "domain failure: quota exceeded"
    assert "details" not in error


async def test_tool_and_authorization_messages_are_bounded():
    long_tool = "x" * 10_000
    error = envelope(await run(ToolError(long_tool)))
    assert error["code"] == TOOL_ERROR
    assert len(error["message"]) == MAX_MESSAGE_LENGTH
    assert error["message"].endswith("…")

    error = envelope(await run(InsufficientScopeError(["s" * 10_000])))
    assert error["code"] == AUTHORIZATION_ERROR
    assert len(error["message"]) == MAX_MESSAGE_LENGTH
    assert error["message"].endswith("…")


async def test_validation_item_message_is_bounded(monkeypatch):
    monkeypatch.setattr(
        errors, "_safe_validation_detail", lambda error_type: "x" * 1_000
    )
    error = envelope(await run(fastmcp_validation_error(a=1)))
    assert all(
        len(entry["message"]) <= MAX_ITEM_MESSAGE_LENGTH
        for entry in error["details"]["errors"]
    )


async def test_implicit_exception_context_does_not_reclassify_tool_error():
    try:
        raise NotFoundError("unrelated context")
    except NotFoundError:
        try:
            raise ToolError("domain failure")
        except ToolError as exc:
            tool_error = exc
    error = envelope(await run(tool_error))
    assert error["code"] == TOOL_ERROR
    assert error["message"] == "domain failure"


async def test_safe_fastmcp_wrapped_tool_errors_keep_retry_messages():
    request = httpx2.Request("GET", "https://example.com")
    response = httpx2.Response(429, request=request)
    http_error = httpx2.HTTPStatusError("too many", request=request, response=response)
    error = envelope(
        await run(
            chained(
                ToolError("Rate limited by upstream API, please retry later"),
                http_error,
            )
        )
    )
    assert error["code"] == TOOL_ERROR
    assert error["message"] == "Rate limited by upstream API, please retry later"

    error = envelope(
        await run(
            chained(
                ToolError("Upstream request timed out, please retry"),
                httpx2.ReadTimeout("timed out"),
            )
        )
    )
    assert error["code"] == TOOL_ERROR
    assert error["message"] == "Upstream request timed out, please retry"


async def test_unexpected_exception_is_internal_error_and_redacts_secret():
    exc = chained(
        ToolError("Error calling tool 'crash': secret-token=abc123"),
        RuntimeError("secret-token=abc123 upstream body raw"),
    )
    error = envelope(await run(exc, tool_name="crash"))
    assert error["code"] == INTERNAL_ERROR
    assert error["message"] == "Tool 'crash' failed with an internal error"
    assert "secret-token" not in str(error)
    assert "RuntimeError" not in str(error)


async def test_chained_tool_error_from_validation_maps_to_invalid_arguments():
    wrapped = chained(ToolError("wrapped"), fastmcp_validation_error(a=1))
    error = envelope(await run(wrapped))
    assert error["code"] == INVALID_ARGUMENTS


async def test_authorization_errors_map_to_authorization_error():
    error = envelope(await run(AuthorizationError("Authorization failed")))
    assert error["code"] == AUTHORIZATION_ERROR
    assert error["message"] == "Authorization failed"
    assert "details" not in error

    error = envelope(await run(InsufficientScopeError(["admin"])))
    assert error["code"] == AUTHORIZATION_ERROR
    assert "admin" in error["message"]

    wrapped = chained(ToolError("wrapped"), AuthorizationError("denied"))
    assert envelope(await run(wrapped))["code"] == AUTHORIZATION_ERROR


async def test_mcp_error_is_re_raised_unchanged():
    exc = MCPError(code=-32021, message="missing capability")
    with pytest.raises(MCPError) as raised:
        await run(exc)
    assert raised.value is exc


async def test_fail_safe_classification_and_logging_failures(monkeypatch):
    async def broken_classify(*args, **kwargs):
        raise RuntimeError("secret")

    def broken(*args, **kwargs):
        raise RuntimeError("secret")

    monkeypatch.setattr(errors, "_classify", broken_classify)
    error = envelope(await run(RuntimeError("secret"), tool_name="crash"))
    assert error["code"] == INTERNAL_ERROR
    assert "secret" not in str(error)

    monkeypatch.undo()
    monkeypatch.setattr(errors, "_log_failure", broken)
    error = envelope(await run(ToolError("domain failure"), tool_name="crash"))
    assert error["code"] == INTERNAL_ERROR
    assert error["message"] == "Tool call failed with an internal error"
    assert "domain failure" not in str(error)

    monkeypatch.undo()
    monkeypatch.setattr(errors, "bounded_message", broken)
    error = envelope(await run(fastmcp_validation_error(a=1), tool_name="crash"))
    assert error["code"] == INTERNAL_ERROR
    assert error["message"] == "Tool call failed with an internal error"
    assert "secret" not in str(error)

    monkeypatch.undo()
    monkeypatch.setattr(errors, "error_result", broken)
    result = await run(ToolError("domain failure"), tool_name="crash")
    assert result.is_error is True
    assert result.structured_content["error"]["code"] == INTERNAL_ERROR
    assert "domain failure" not in str(result.model_dump())


async def test_proxy_outer_failure_uses_target_name_in_message_and_log(caplog):
    with caplog.at_level(logging.WARNING, logger="mcp_service_kit.errors"):
        error = envelope(
            await run(
                RuntimeError("secret"),
                tool_name=CALL_TOOL_NAME,
                arguments={"name": "get_person", "arguments": {}},
                proxy_name=CALL_TOOL_NAME,
            )
        )
    assert error["code"] == INTERNAL_ERROR
    assert error["message"] == "Tool 'get_person' failed with an internal error"
    message = caplog.records[-1].getMessage()
    assert "'get_person'" in message
    assert "'call_tool'" not in message


async def test_kit_log_line_is_redacted(caplog):
    exc = chained(
        ToolError("Error calling tool 'crash': secret-token=abc123"),
        RuntimeError("secret-token=abc123"),
    )
    with caplog.at_level(logging.WARNING, logger="mcp_service_kit.errors"):
        await run(exc, tool_name="crash")
    message = caplog.records[-1].getMessage()
    assert "crash" in message
    assert "internal_error" in message
    assert "ToolError->RuntimeError" in message
    assert "secret-token" not in message
    assert "Traceback" not in message


async def test_cancellation_propagates():
    context = MiddlewareContext(
        message=mt.CallToolRequestParams(name="get_person", arguments={})
    )

    async def cancel(_context):
        raise __import__("asyncio").CancelledError()

    middleware = ErrorNormalizationMiddleware()
    with pytest.raises(__import__("asyncio").CancelledError):
        await middleware.on_call_tool(context, cancel)


# --------------------------------------------------------------------- pass-through


async def test_provider_structured_error_passes_unchanged():
    result = ToolResult(
        content="quota exceeded",
        structured_content={"error": {"code": "quota_exceeded"}},
        is_error=True,
    )
    assert await run(result) is result


async def test_provider_text_only_error_passes_unchanged():
    result = ToolResult(content="legacy provider failure", is_error=True)
    assert await run(result) is result


async def test_success_object_structured_content_is_not_wrapped_or_validated():
    result = ToolResult(content="ok", structured_content={"nested": {"x": 1}})
    assert await run(result) is result


async def test_input_required_and_non_tool_result_pass_unchanged():
    input_required = InputRequiredToolResult(
        input_required=mt.InputRequiredResult(request_state="s1")
    )
    assert await run(input_required) is input_required

    task = mt.CreateTaskResult(
        task=mt.Task(
            task_id="t1",
            status="working",
            created_at="2026-12-17T00:00:00Z",
            last_updated_at="2026-12-17T00:00:00Z",
            ttl=None,
        )
    )
    assert await run(task) is task
