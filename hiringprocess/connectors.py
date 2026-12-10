"""Integration boundary for MCP or ordinary HTTP tools."""
import json
from contextlib import asynccontextmanager
from typing import Any
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from .config import settings


class ConnectorRegistry:
    def __init__(self) -> None:
        try:
            self.servers = json.loads(settings.mcp_servers)
        except json.JSONDecodeError:
            self.servers = []

    @asynccontextmanager
    async def client_for(self, server: dict[str, Any]):
        headers = server.get("headers") or {}
        if headers:
            import httpx2
            async with httpx2.AsyncClient(headers=headers, timeout=300.0) as http_client:
                async with streamable_http_client(server["url"], http_client=http_client) as transport:
                    async with Client(transport) as client:
                        yield client
        else:
            async with Client(server["url"]) as client:
                yield client

    async def discover(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        for server in self.servers:
            try:
                async with self.client_for(server) as client:
                    result = await client.list_tools()
                    tools.extend({"server": server.get("name", "MCP"), "name": tool.name,
                                  "description": tool.description or "",
                                  "input_schema": tool.input_schema}
                                 for tool in result.tools)
            except Exception:
                continue
        return tools

    async def call(self, server_name: str, tool_name: str, arguments: dict[str, Any]) -> Any:
        server = next((item for item in self.servers if item.get("name") == server_name), None)
        if not server:
            raise ValueError("Unknown integration server")
        async with self.client_for(server) as client:
            result = await client.call_tool(tool_name, arguments)
            if result.is_error:
                raise ValueError(str(result.content))
            if result.structured_content is not None:
                return result.structured_content
            return [{"type": item.type, "text": getattr(item, "text", "")}
                    for item in result.content]


connectors = ConnectorRegistry()
