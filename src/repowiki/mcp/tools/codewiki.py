"""CodeWiki tools exposed over MCP."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from repowiki.services.codewiki.client import CodeWikiClient
from repowiki.services.codewiki.wiki import (
    render_markdown,
    render_page,
    render_structure,
)
from repowiki.shared.repo import normalize_repo

from ..common import require_question
from ..runtime import runtime


async def _read_wiki(resolved: str):
    client = CodeWikiClient(http=runtime.codewiki_http())
    return await runtime.cached(
        ("codewiki", "wiki", resolved),
        lambda: client.read_wiki(resolved),
    )


async def codewiki_structure(repo: str) -> str:
    """Return the CodeWiki wiki structure (page outline) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        Markdown outline listing the wiki page titles available for ``repo``.
        Use the listed page titles with ``codewiki_contents(repo, page=...)``.
    """
    resolved = normalize_repo(repo)
    wiki = await _read_wiki(resolved)
    return render_structure(wiki)


async def codewiki_contents(repo: str, page: str | None = None) -> str:
    """Return the full CodeWiki wiki contents for a repository, optionally one page.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        page: Optional exact page title (from ``codewiki_structure``). When
            omitted or blank, the full wiki is returned.

    Returns:
        Markdown wiki contents, or the single requested page.

    Raises:
        ValueError: If ``page`` does not match any wiki page title.
    """
    resolved = normalize_repo(repo)
    wiki = await _read_wiki(resolved)
    if page is not None and page.strip():
        return render_page(wiki, page)
    return render_markdown(wiki)


async def codewiki_ask(repo: str, question: str) -> str:
    """Ask CodeWiki a question about a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        question: Non-empty natural-language question about the repository.

    Returns:
        The answer text.
    """
    require_question(question)
    resolved = normalize_repo(repo)
    return await CodeWikiClient(http=runtime.codewiki_http()).ask(resolved, question)


async def codewiki_stat(repo: str) -> str:
    """Return CodeWiki index metadata (commit) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        A ``- commit: <sha>`` line, or ``"No data."`` when the wiki has no
        commit information.
    """
    resolved = normalize_repo(repo)
    wiki = await _read_wiki(resolved)
    if wiki.commit_sha:
        return f"- commit: {wiki.commit_sha}"
    return "No data."


def register(mcp: FastMCP) -> None:
    """Attach the CodeWiki tools to a FastMCP server."""
    for fn in (
        codewiki_structure,
        codewiki_contents,
        codewiki_ask,
        codewiki_stat,
    ):
        mcp.tool()(fn)
