"""DeepWiki tools exposed over MCP."""

from __future__ import annotations

import re
from typing import Literal, get_args

from mcp.server.fastmcp import FastMCP

from repowiki.services.deepwiki.client import DeepWikiClient
from repowiki.services.deepwiki.codemap import codemap_to_markdown, codemap_to_mermaid
from repowiki.services.deepwiki.devin import DevinClient
from repowiki.shared.export import export_pages
from repowiki.shared.github import format_stale
from repowiki.shared.output import (
    filter_page,
    format_answer,
    format_list,
    format_status,
    format_warm,
    split_pages,
)
from repowiki.shared.repo import normalize_repo

from ..common import require_nonempty, require_question, resolve_timeout
from ..runtime import runtime

_AskMode = Literal["fast", "deep", "codemap"]
_VALID_MODES = get_args(_AskMode)
_PAGE_NUMBER_RE = re.compile(r"^\s*(?:-\s*)?\d+(?:\.\d+)*\.?\s+")
_SEARCH_ID_RE = re.compile(r"deepwiki\.com/search/([0-9a-fA-F-]{36})")


def _truncate(text: str, max_chars: int | None) -> str:
    if max_chars is None:
        return text
    if max_chars <= 0:
        raise ValueError("max_chars must be positive")
    if len(text) <= max_chars:
        return text
    return f"{text[:max_chars]}\n\n... [truncated: showing {max_chars} of {len(text)} chars]"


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


async def deepwiki_contents(
    repo: str, page: str | None = None, max_chars: int | None = None
) -> str:
    """Return the full DeepWiki wiki contents for a repository, optionally one page.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        page: Optional page title (from ``deepwiki_structure`` or a ``# Page:``
            delimiter) to filter to. Section-number prefixes such as ``1.2``
            are accepted. When omitted, all pages are returned.
        max_chars: Optional cap on returned characters; longer output is
            truncated with a note. Prefer ``page`` to fetch one page instead.

    Returns:
        Markdown wiki contents, filtered to ``page`` when given.
    """
    resolved = normalize_repo(repo)
    text = await runtime.deepwiki_call(
        DeepWikiClient, lambda client: client.read_wiki_contents(resolved)
    )
    if page is not None and page.strip():
        try:
            text = filter_page(text, page)
        except ValueError:
            # ``deepwiki_structure`` titles are prefixed with section numbers
            # (e.g. "1.2 Feature Flags"), while ``# Page:`` titles omit them.
            stripped = _PAGE_NUMBER_RE.sub("", page, count=1).strip()
            if stripped and stripped != page.strip():
                text = filter_page(text, stripped)
            else:
                raise
    return _truncate(text, max_chars)


async def deepwiki_ask(
    repo: str,
    question: str,
    mode: Literal["fast", "deep", "codemap"] | None = None,
    context: str | None = None,
    extra_repos: list[str] | None = None,
    sources: bool = False,
    timeout: float | None = None,
    query_id: str | None = None,
    show_reasoning: bool = False,
    show_tools: bool = False,
    no_summary: bool = False,
    mermaid: bool = False,
    include_query_id: bool = True,
) -> str:
    """Ask DeepWiki a question about a repository.

    By default this uses the public DeepWiki MCP backend, which needs no
    token. Passing any of ``mode``, ``context``, ``extra_repos``, ``sources``,
    ``timeout``, ``query_id``, ``show_reasoning``, ``show_tools``, or
    ``no_summary`` routes the question through the reverse engine instead,
    where ``mode`` selects ``"fast"``, ``"deep"``, or ``"codemap"``. The
    search id in the returned ``deepwiki.com/search/<id>`` link can be passed
    to ``deepwiki_get`` (and as ``query_id`` for follow-up questions).

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        question: Non-empty natural-language question about the repository.
        mode: Optional answer engine: ``"fast"``, ``"deep"``, or ``"codemap"``.
            Supplying any advanced option switches to the reverse engine.
        context: Extra context to steer the answer (advanced backend).
        extra_repos: Additional repository references to consult.
        sources: Include source file references in the formatted answer.
        timeout: Optional positive timeout in seconds for the advanced backend.
        query_id: Optional query id to continue a previous thread (advanced backend).
        show_reasoning: Include the agent's reasoning trace (advanced backend).
        show_tools: Include the agent's tool-call trace (advanced backend).
        no_summary: Skip summary generation (advanced backend).
        mermaid: Render a codemap answer as a Mermaid diagram when available.
        include_query_id: Append the query id (when known) so the answer can be
            retrieved later with ``deepwiki_get`` or continued via ``query_id``.

    Returns:
        Markdown answer, a Mermaid diagram when requested and available, or
        the answer with optional sources, reasoning, and tool sections.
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
        or query_id is not None
        or show_reasoning
        or show_tools
        or no_summary
    )
    if use_reverse:
        repos = [resolved, *[normalize_repo(r) for r in extra_repos or []]]
        resolved_mode = mode or "fast"
        answer = await DevinClient(**runtime.devin_kwargs()).ask(
            repos,
            question,
            mode=resolved_mode,
            query_id=query_id,
            context=context or "",
            generate_summary=not no_summary,
            timeout=resolve_timeout(resolved_mode, timeout),
        )
        if resolved_mode == "codemap":
            if mermaid:
                diagram = codemap_to_mermaid(answer.body)
                if diagram is not None:
                    return diagram
            rendered = codemap_to_markdown(answer.body)
            if rendered is not None:
                answer.body = rendered
    else:
        answer = await runtime.deepwiki_call(
            DeepWikiClient, lambda client: client.ask_question(resolved, question)
        )
        if not answer.query_id:
            match = _SEARCH_ID_RE.search(answer.body)
            if match:
                answer.query_id = match.group(1)
    if mermaid:
        diagram = codemap_to_mermaid(answer.body)
        if diagram is not None:
            return diagram
    text = format_answer(
        answer,
        show_sources=sources,
        show_reasoning=show_reasoning,
        show_tools=show_tools,
    )
    if include_query_id and answer.query_id:
        text += f"\n\n---\nquery_id: {answer.query_id}"
    return text


def _short_sha(entry_id: str) -> str:
    last = entry_id.rsplit("/", 1)[-1] if entry_id else ""
    return last.split("::", 1)[0]


async def deepwiki_stat(repo: str, stale: bool = False) -> str:
    """Return DeepWiki index metadata for a repository.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.
        stale: Compare the indexed commit against GitHub HEAD and append a
            staleness verdict.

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
        short_sha = _short_sha(entry["id"])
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
    text = "\n".join(lines) if lines else "No data."
    if stale:
        text += "\n\n" + await _stale_verdict(client, resolved, _short_sha(entry.get("id") or ""))
    return text


async def _stale_verdict(client, resolved: str, wiki_sha: str) -> str:
    try:
        head = await client.github_head(resolved)
    except Exception as exc:
        return f"{format_stale({'wiki_sha': wiki_sha})} ({exc})"
    return format_stale(
        {
            "wiki_sha": wiki_sha,
            "github_sha": head.get("sha") or "",
            "github_when": head.get("when") or "",
        }
    )


async def deepwiki_list(search: str) -> str:
    """Search DeepWiki's indexed public repositories.

    Args:
        search: Non-empty search term, e.g. a repository name or keyword.

    Returns:
        Markdown list of matching indexed repos, or a no-results message.
    """
    require_nonempty(search, "search")
    client = DevinClient(**runtime.devin_kwargs())
    result = await client.list_public_indexes(search)
    return format_list(result or {})


async def deepwiki_status(repo: str) -> str:
    """Check a repository's indexing status on DeepWiki.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        A line of the form ``owner/repo: <status>``.
    """
    resolved = normalize_repo(repo)
    client = DevinClient(**runtime.devin_kwargs())
    result = await client.public_repo_indexing_status(resolved)
    return format_status(resolved, result or {})


async def deepwiki_get(
    query_id: str,
    sources: bool = False,
    show_reasoning: bool = False,
    show_tools: bool = False,
    mermaid: bool = False,
) -> str:
    """Retrieve the result of a previous DeepWiki query by id.

    Args:
        query_id: Query id returned from an earlier ``deepwiki_ask`` call.
        sources: Include source file references in the answer.
        show_reasoning: Include the agent's reasoning trace.
        show_tools: Include the agent's tool-call trace.
        mermaid: Render the answer as a Mermaid diagram when it is a codemap.

    Returns:
        Markdown answer, the Mermaid diagram when requested and available, or
        the formatted text answer otherwise. A search id from a
        ``deepwiki_ask`` answer's ``deepwiki.com/search/<id>`` link works here.
    """
    require_nonempty(query_id, "query_id")
    client = DevinClient(**runtime.devin_kwargs())
    answer = await client.get_query(query_id)
    if mermaid:
        diagram = codemap_to_mermaid(answer.body)
        if diagram is not None:
            return diagram
    return format_answer(
        answer,
        show_sources=sources,
        show_reasoning=show_reasoning,
        show_tools=show_tools,
    )


async def deepwiki_warm(repo: str) -> str:
    """Pre-warm a repository's documentation cache on DeepWiki.

    Args:
        repo: Repository reference, e.g. ``owner/repo`` or a GitHub URL.

    Returns:
        A short confirmation line such as ``warmed owner/repo (OK)``.
    """
    resolved = normalize_repo(repo)
    client = DevinClient(**runtime.devin_kwargs())
    result = await client.warm_public_repo(resolved)
    return format_warm(resolved, result or {})


async def deepwiki_cp(repo: str, output_dir: str | None = None) -> str:
    """Export a repository's DeepWiki documentation as Markdown files.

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
    out = output_dir or resolved.replace("/", "_")
    text = await runtime.deepwiki_call(
        DeepWikiClient, lambda client: client.read_wiki_contents(resolved)
    )
    pages = split_pages(text)
    count = export_pages(out, resolved, pages, text)
    return f"Exported {count} pages to {out}"


def register(mcp: FastMCP) -> None:
    """Attach the DeepWiki tools to a FastMCP server."""
    for fn in (
        deepwiki_structure,
        deepwiki_contents,
        deepwiki_ask,
        deepwiki_stat,
        deepwiki_list,
        deepwiki_status,
        deepwiki_get,
        deepwiki_warm,
        deepwiki_cp,
    ):
        mcp.tool()(fn)
