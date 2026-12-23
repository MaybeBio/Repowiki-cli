"""Entrypoint for the repowiki MCP server."""

from __future__ import annotations

import logging
import sys
from typing import TYPE_CHECKING

from repowiki.mcp.tools import register_all

if TYPE_CHECKING:
    from mcp.server.fastmcp import FastMCP

SERVER_NAME = "repowiki"
INSTRUCTIONS = (
    "Read AI-generated documentation and ask questions about public GitHub "
    "repositories via DeepWiki, Zread, and Google Code Wiki."
)

_QUIET_LOGGERS = (
    "mcp",
    "fastmcp",
    "uvicorn",
    "anyio",
    "httpx",
    "httpcore",
    "httpx_sse",
)


def create_server() -> "FastMCP":
    """Create the FastMCP server with all repowiki tools registered."""
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP(SERVER_NAME, instructions=INSTRUCTIONS)
    register_all(mcp)
    return mcp


def _configure_logging() -> None:
    """Send logs to stderr only so stdout stays clean for the stdio protocol."""
    handler = logging.StreamHandler(sys.stderr)
    handler.setLevel(logging.ERROR)
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )

    root = logging.getLogger()
    root.setLevel(logging.ERROR)
    root.handlers[:] = [handler]

    for name in _QUIET_LOGGERS:
        logger = logging.getLogger(name)
        logger.setLevel(logging.ERROR)
        logger.propagate = False
        logger.handlers[:] = [handler]


def main() -> None:
    """Configure logging and serve the MCP protocol over stdio."""
    _configure_logging()
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
