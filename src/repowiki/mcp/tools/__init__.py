"""MCP tool registration for the repowiki server."""

from __future__ import annotations

from typing import TYPE_CHECKING

from repowiki.mcp.tools import codewiki, deepwiki, zread

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP


def register_all(mcp: "FastMCP") -> None:
    """Register all DeepWiki, Zread, and CodeWiki tools on ``mcp``."""
    deepwiki.register(mcp)
    zread.register(mcp)
    codewiki.register(mcp)
