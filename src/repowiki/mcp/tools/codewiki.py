"""CodeWiki tools exposed over MCP."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from repowiki.services.codewiki.client import CodeWikiClient
from repowiki.services.codewiki.wiki import (
    render_markdown,
    render_page,
    render_section,
    render_structure,
)
from repowiki.shared.export import export_pages
from repowiki.shared.github import format_stale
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


async def codewiki_stat(repo: str, stale: bool = False) -> str:
    """Return CodeWiki index metadata (commit) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        stale: Compare the wiki commit against GitHub HEAD and append a
            staleness verdict.

    Returns:
        A ``- commit: <sha>`` line, or ``"No data."`` when the wiki has no
        commit information.
    """
    resolved = normalize_repo(repo)
    wiki = await _read_wiki(resolved)
    text = f"- commit: {wiki.commit_sha}" if wiki.commit_sha else "No data."
    if stale:
        head = await CodeWikiClient(http=runtime.codewiki_http()).github_head(resolved)
        text += "\n\n" + format_stale(
            {
                "wiki_sha": wiki.commit_sha or "",
                "github_sha": head.get("sha") or "",
                "github_when": head.get("when") or "",
            }
        )
    return text


async def codewiki_cp(repo: str, output_dir: str | None = None) -> str:
    """Export a repository's CodeWiki documentation as Markdown files.

    Writes one ``NN-title.md`` per page plus ``llms.txt``, ``README.md``, and
    ``llms-full.txt``. ``output_dir`` may be absolute or relative to the MCP
    server's current working directory; when omitted it defaults to
    ``owner_repo``.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        output_dir: Optional destination directory.

    Returns:
        A confirmation line ``Exported N pages to <dir>``.
    """
    resolved = normalize_repo(repo)
    wiki = await _read_wiki(resolved)
    pages = [(section.title, render_section(section)) for section in wiki.sections]
    full = render_markdown(wiki)
    out = output_dir or resolved.replace("/", "_")
    count = export_pages(out, resolved, pages, full)
    return f"Exported {count} pages to {out}"


def register(mcp: FastMCP) -> None:
    """Attach the CodeWiki tools to a FastMCP server."""
    for fn in (
        codewiki_structure,
        codewiki_contents,
        codewiki_ask,
        codewiki_stat,
        codewiki_cp,
    ):
        mcp.tool()(fn)
