"""Kit server used by the real stdio subprocess tests.

PROBE_KIND=collision registers a tool named call_tool, so the kit's run()
error handling (ValueError -> exit 1) can be checked over a real subprocess
(test_discovery.py). PROBE_KIND=contract serves a server from
contract_service.py instead (test_contract.py): CONTRACT_SERVER names the
class (ContractServer by default), and MCP_TOOL_DISCOVERY picks the mode.
"""

import os

from fastmcp import FastMCP

from mcp_service_kit import BaseMCPServer, BaseServerConfig, BaseService


class ProbeService(BaseService):
    def initialize(self) -> None:
        pass

    def get_service_name(self) -> str:
        return "probe"

    def register_mcp_tools(self, mcp: FastMCP) -> None:
        @mcp.tool()
        def add(a: int, b: int) -> int:
            """Add two numbers"""
            return a + b

        if os.environ.get("PROBE_KIND") == "collision":
            @mcp.tool()
            def call_tool(x: int) -> int:
                return x


class ProbeServer(BaseMCPServer):
    service_title = "Probe"
    service_description = "Discovery stdio service"
    service_version = "0.0.0"


if __name__ == "__main__":
    if os.environ.get("PROBE_KIND") == "contract":
        # This script runs by path, so its own directory (tests/) is on sys.path.
        import contract_service

        server_class = getattr(contract_service, os.environ.get("CONTRACT_SERVER", "ContractServer"))
        server_class(BaseServerConfig(), server_class.service_class()).run()
    else:
        ProbeServer(BaseServerConfig(), ProbeService()).run()
