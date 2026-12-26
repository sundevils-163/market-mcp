#!/usr/bin/env python3
"""List the tools a running market-mcp server exposes, or call one of them.

Uses the official MCP Python SDK over streamable HTTP, the same client stack ADK's McpToolset
uses, so a successful run here is a good sign home_agents can connect.

    pip install "mcp>=1.25,<2"
    export MARKET_MCP_USER=... MARKET_MCP_PASSWORD=...      # the server_auth pair
    python scripts/list-tools.py --url http://127.0.0.1:8001/mcp
    python scripts/list-tools.py --json > tools.json           # full input schemas
    python scripts/list-tools.py --call cboe_index_historical --args '{"symbol": "SPX"}'

The credentials are read from the environment only and are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import os
import sys
from typing import Any

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


def _auth_headers() -> dict[str, str]:
    user = os.environ.get("MARKET_MCP_USER", "")
    password = os.environ.get("MARKET_MCP_PASSWORD", "")
    if not user and not password:
        return {}
    if not (user and password):
        sys.exit("Set both MARKET_MCP_USER and MARKET_MCP_PASSWORD, or neither.")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Bearer {token}"}


def _summary(schema: dict[str, Any]) -> str:
    props = schema.get("properties") or {}
    required = set(schema.get("required") or [])
    parts = []
    for name, spec in props.items():
        choices = spec.get("enum")
        if choices is None:
            for alt in spec.get("anyOf") or []:
                if "enum" in alt:
                    choices = alt["enum"]
        mark = "*" if name in required else ""
        text = f"{name}{mark}"
        if name == "provider" and choices:
            text += "=" + "|".join(map(str, choices))
        parts.append(text)
    return ", ".join(parts)


async def _run(args: argparse.Namespace) -> int:
    timeout = httpx.Timeout(args.timeout, read=max(args.timeout, 300.0))
    async with (
        httpx.AsyncClient(headers=_auth_headers(), timeout=timeout) as http,
        streamable_http_client(args.url, http_client=http) as (read, write, _),
        ClientSession(read, write) as session,
    ):
        init = await session.initialize()
        if args.call:
            result = await session.call_tool(args.call, json.loads(args.args))
            payload = result.structuredContent
            if payload is None:
                payload = [c.model_dump() for c in result.content]
            text = json.dumps({"isError": result.isError, "result": payload}, indent=2, default=str)
            limit = args.max_chars
            print(text if limit <= 0 or len(text) <= limit else text[:limit] + "\n...")
            return 1 if result.isError else 0

        tools = []
        cursor = None
        while True:
            page = await session.list_tools(cursor=cursor) if cursor else await session.list_tools()
            tools.extend(page.tools)
            cursor = page.nextCursor
            if not cursor:
                break

        if args.json:
            listing = {
                "server": init.serverInfo.model_dump(),
                "protocolVersion": init.protocolVersion,
                "tools": [t.model_dump(exclude_none=True) for t in tools],
            }
            print(json.dumps(listing, indent=2, default=str))
        else:
            print(
                f"# {init.serverInfo.name} {init.serverInfo.version or ''} "
                f"(protocol {init.protocolVersion}): {len(tools)} tools"
            )
            for tool in sorted(tools, key=lambda t: t.name):
                print(f"{tool.name}({_summary(tool.inputSchema)})")
        return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--url", default=os.environ.get("MARKET_MCP_URL", "http://127.0.0.1:8001/mcp")
    )
    parser.add_argument("--json", action="store_true", help="print full tool definitions as JSON")
    parser.add_argument("--call", metavar="TOOL", help="call this tool instead of listing")
    parser.add_argument("--args", default="{}", help="JSON object of arguments for --call")
    parser.add_argument("--timeout", type=float, default=60.0, help="seconds per request")
    parser.add_argument(
        "--max-chars", type=int, default=4000, help="truncate --call output; 0 = all"
    )
    sys.exit(asyncio.run(_run(parser.parse_args())))


if __name__ == "__main__":
    main()
