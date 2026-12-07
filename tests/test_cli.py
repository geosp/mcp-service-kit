import os

import pytest

from mcp_service_kit import (
    BaseServerConfig,
    apply_cli_args_to_environment,
    create_standard_cli_parser,
)


def apply(*argv):
    args = create_standard_cli_parser("test").parse_args(list(argv))
    apply_cli_args_to_environment(args)


def test_default_is_stdio():
    apply()
    assert BaseServerConfig().transport == "stdio"
    assert os.environ["LOG_LEVEL"] == "INFO"
    assert "MCP_TRANSPORT" not in os.environ
    assert "MCP_HOST" not in os.environ
    assert "MCP_PORT" not in os.environ
    assert "MCP_AUTH_ENABLED" not in os.environ
    assert "MCP_TOOL_DISCOVERY" not in os.environ
    assert "MCP_TOOL_SEARCH_MAX_RESULTS" not in os.environ


def test_http_mode_sets_host_port_and_auth():
    apply("--mode", "http", "--host", "127.0.0.1", "--port", "4000", "--no-auth",
          "--log-level", "DEBUG")
    assert os.environ["MCP_TRANSPORT"] == "http"
    assert os.environ["MCP_HOST"] == "127.0.0.1"
    assert os.environ["MCP_PORT"] == "4000"
    assert os.environ["MCP_AUTH_ENABLED"] == "false"
    assert os.environ["LOG_LEVEL"] == "DEBUG"


def test_unset_host_keeps_environment(monkeypatch):
    monkeypatch.setenv("MCP_HOST", "10.0.0.1")
    apply("--mode", "http")
    assert os.environ["MCP_HOST"] == "10.0.0.1"


def test_transport_from_environment(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "http")
    apply()
    assert BaseServerConfig().transport == "http"


def test_mode_flag_overrides_environment(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "http")
    apply("--mode", "stdio")
    assert BaseServerConfig().transport == "stdio"


def test_no_mcp_only_variable():
    apply("--mode", "http")
    assert "MCP_ONLY" not in os.environ


@pytest.mark.parametrize("mode", ["rest", "mcp"])
def test_removed_modes_are_rejected(mode):
    with pytest.raises(SystemExit):
        create_standard_cli_parser("test").parse_args(["--mode", mode])


def test_tool_discovery_flags_set_environment():
    apply("--tool-discovery", "eager", "--tool-search-max-results", "8")
    assert os.environ["MCP_TOOL_DISCOVERY"] == "eager"
    assert os.environ["MCP_TOOL_SEARCH_MAX_RESULTS"] == "8"
    config = BaseServerConfig()
    assert config.tool_discovery == "eager"
    assert config.tool_search_max_results == 8


def test_tool_discovery_from_environment(monkeypatch):
    monkeypatch.setenv("MCP_TOOL_DISCOVERY", "eager")
    monkeypatch.setenv("MCP_TOOL_SEARCH_MAX_RESULTS", "3")
    apply()
    config = BaseServerConfig()
    assert config.tool_discovery == "eager"
    assert config.tool_search_max_results == 3


def test_tool_discovery_flag_overrides_environment(monkeypatch):
    monkeypatch.setenv("MCP_TOOL_DISCOVERY", "eager")
    apply("--tool-discovery", "dynamic")
    assert BaseServerConfig().tool_discovery == "dynamic"


def test_invalid_tool_discovery_choice_rejected():
    with pytest.raises(SystemExit):
        create_standard_cli_parser("test").parse_args(["--tool-discovery", "lazy"])
