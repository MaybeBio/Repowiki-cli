"""DeepWiki tools exposed over MCP."""

from __future__ import annotations

from typing import Literal, get_args

from mcp.server.fastmcp import FastMCP

from repowiki.services.deepwiki.client import DeepWikiClient
from repowiki.services.deepwiki.codemap import codemap_to_markdown
from repowiki.services.deepwiki.devin import DevinClient
from repowiki.shared.output import filter_page, format_answer
from repowiki.shared.repo import normalize_repo

from ..common import require_question, resolve_timeout
from ..runtime import runtime

_AskMode = Literal["fast", "deep", "codemap"]
_VALID_MODES = get_args(_AskMode)


async def deepwiki_structure(repo: str) -> str:
    """Return the DeepWiki wiki structure (page outline) for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        Markdown outline listing the wiki sections/pages available for ``repo``.
        Use the listed page titles with ``deepwiki_contents(repo, page=...)``.
    """
    resolved = normalize_repo(repo)
    return await runtime.deepwiki_call(
        DeepWikiClient, lambda client: client.read_wiki_structure(resolved)
    )


async def deepwiki_contents(repo: str, page: str | None = None) -> str:
    """Return the full DeepWiki wiki contents for a repository, optionally one page.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        page: Optional page title (from ``deepwiki_structure`` or a ``# Page:``
            delimiter) to filter to. When omitted, all pages are returned.

    Returns:
        Markdown wiki contents, filtered to ``page`` when given.
    """
    resolved = normalize_repo(repo)
    text = await runtime.deepwiki_call(
        DeepWikiClient, lambda client: client.read_wiki_contents(resolved)
    )
    if page is not None and page.strip():
        return filter_page(text, page)
    return text


async def deepwiki_ask(
    repo: str,
    question: str,
    mode: Literal["fast", "deep", "codemap"] | None = None,
    context: str | None = None,
    extra_repos: list[str] | None = None,
    sources: bool = False,
    timeout: float | None = None,
) -> str:
    """Ask DeepWiki a question about a repository.

    By default this uses the public DeepWiki MCP backend, which needs no
    token. Passing any of ``mode``, ``context``, ``extra_repos``, ``sources``,
    or ``timeout`` routes the question through the reverse engine instead,
    where ``mode`` selects ``"fast"``, ``"deep"``, or ``"codemap"``.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        question: Non-empty natural-language question about the repository.
        mode: Optional answer engine: ``"fast"``, ``"deep"``, or ``"codemap"``.
            Supplying any advanced option switches to the reverse engine.
        context: Extra context to steer the answer (advanced backend).
        extra_repos: Additional repository references to consult.
        sources: Include source file references in the formatted answer.
        timeout: Optional positive timeout in seconds for the advanced backend.

    Returns:
        Markdown answer, optionally with a sources section.
    """
    require_question(question)
    if mode is not None and mode not in _VALID_MODES:
        raise ValueError(
            f"invalid mode {mode!r}; expected one of {', '.join(_VALID_MODES)}"
        )
    if timeout is not None and timeout <= 0:
        raise ValueError("timeout must be positive")

    resolved = normalize_repo(repo)
    use_reverse = (
        mode is not None
        or context is not None
        or bool(extra_repos)
        or sources
        or timeout is not None
    )
    if use_reverse:
        repos = [resolved, *[normalize_repo(r) for r in extra_repos or []]]
        resolved_mode = mode or "fast"
        answer = await DevinClient(**runtime.devin_kwargs()).ask(
            repos,
            question,
            mode=resolved_mode,
            context=context or "",
            timeout=resolve_timeout(resolved_mode, timeout),
        )
        if resolved_mode == "codemap":
            rendered = codemap_to_markdown(answer.body)
            if rendered is not None:
                answer.body = rendered
    else:
        answer = await runtime.deepwiki_call(
            DeepWikiClient, lambda client: client.ask_question(resolved, question)
        )
    return format_answer(answer, show_sources=sources)


async def deepwiki_stat(repo: str) -> str:
    """Return DeepWiki index metadata for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        Markdown bullet list of index fields, or ``"No data."`` when the index
        entry has no reportable fields.
    """
    resolved = normalize_repo(repo)
    client = DevinClient(**runtime.devin_kwargs())
    entry = await runtime.cached(
        ("devin", "index", resolved),
        lambda: client.repo_index(resolved),
    )
    if entry is None:
        raise LookupError(f"No DeepWiki index entry found for {resolved}.")

    lines: list[str] = []
    if entry.get("repo_name"):
        lines.append(f"- repo: {entry['repo_name']}")
    if entry.get("id"):
        short_sha = entry["id"].rsplit("/", 1)[-1].split("::", 1)[0]
        lines.append(f"- commit: {short_sha}")
    last_modified = entry.get("last_modified")
    if last_modified is not None and str(last_modified).strip():
        lines.append(f"- last_indexed: {last_modified}")
    language = entry.get("language")
    if language is not None and str(language).strip():
        lines.append(f"- language: {language}")
    if entry.get("stargazers_count") is not None:
        lines.append(f"- stargazers_count: {entry['stargazers_count']}")
    topics = entry.get("topics")
    if topics:
        if isinstance(topics, (list, tuple)):
            topics = ", ".join(str(t) for t in topics)
        lines.append(f"- topics: {topics}")
    description = entry.get("description")
    if description is not None and str(description).strip():
        lines.append(f"- description: {description}")
    return "\n".join(lines) if lines else "No data."


def register(mcp: FastMCP) -> None:
    """Attach the DeepWiki tools to a FastMCP server."""
    for fn in (deepwiki_structure, deepwiki_contents, deepwiki_ask, deepwiki_stat):
        mcp.tool()(fn)
