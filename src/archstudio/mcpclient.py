"""A small synchronous MCP client, for talking to other tools' MCP servers.

Used for two things:
  * `studio tools verify` — start an integration's server, list its tools and
    report what came back, so "it is wired in" is checked rather than assumed;
  * adapters that drive a headless MCP server directly (Pascal, ArchLang).

Servers are started over stdio only. Each one receives the normal environment
plus ONLY the credentials its registry entry declares; the studio's own
secrets (operator PIN, audit key) are never passed to a third-party process.
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
from typing import Any

from .common import StudioError


def _flatten(exc: BaseException) -> list[BaseException]:
    subs = getattr(exc, "exceptions", None)
    if not subs:
        return [exc]
    return [leaf for sub in subs for leaf in _flatten(sub)]


def _text(result: Any) -> str:
    return " ".join(getattr(part, "text", "") or "" for part in getattr(result, "content", []))


async def _run(command: str, args: list[str], calls: list[tuple[str, dict]], env: dict[str, str],
               call_timeout: float) -> dict[str, Any]:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=command, args=args, env=env)
    with open(os.devnull, "w") as quiet:          # servers chat on stderr; keep the terminal clean
        async with stdio_client(params, errlog=quiet) as (read, write):
            async with ClientSession(read, write) as client:
                init = await client.initialize()
                info = getattr(init, "server_info", None)
                tools = (await client.list_tools()).tools
                results = []
                for name, arguments in calls:
                    res = await asyncio.wait_for(client.call_tool(name, arguments), call_timeout)
                    text = _text(res)
                    try:
                        data = json.loads(text)
                    except (json.JSONDecodeError, TypeError):
                        data = None
                    results.append({"tool": name, "is_error": bool(getattr(res, "is_error", False)),
                                    "text": text, "data": data})
                return {"server": getattr(info, "name", ""), "version": getattr(info, "version", ""),
                        "tools": [t.name for t in tools], "results": results}


def _clean_env() -> dict[str, str]:
    from . import secrets
    return secrets.child_env([])


def session(command: str, args: list[str], calls: list[tuple[str, dict]] | None = None, *,
            env: dict[str, str] | None = None, timeout: float = 300, call_timeout: float = 120) -> dict[str, Any]:
    """Start a server, list its tools, make the calls in order, shut it down."""
    if not shutil.which(command):
        raise StudioError(f"`{command}` is not installed or not on PATH.")
    try:
        return asyncio.run(asyncio.wait_for(
            _run(command, args, calls or [], env or _clean_env(), call_timeout), timeout))
    except asyncio.TimeoutError as exc:
        raise StudioError(f"The MCP server `{command} {' '.join(args)}` did not answer within {timeout:.0f} s.") from exc
    except StudioError:
        raise
    except BaseException as exc:                   # the SDK wraps failures in exception groups
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        reasons = "; ".join(f"{type(e).__name__}: {str(e)[:200]}" for e in _flatten(exc))
        raise StudioError(f"The MCP server `{command} {' '.join(args)}` failed: {reasons}") from exc
